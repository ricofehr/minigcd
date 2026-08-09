"""Cloud Logging v2 and Cloud Monitoring v3 — the ingest side, plus enough read to assert on.

Both are write-heavy in practice: what a developer needs locally is for ``entries.write``
and ``timeSeries.create`` to succeed and for a test to be able to read back what was sent.
"""

from __future__ import annotations

from typing import Any

from ...domain.errors import InvalidArgument, NotFound
from .base import ServiceDeps

LOG_ENTRIES = "log_entries"
LOG_SINKS = "log_sinks"
TIME_SERIES = "time_series"
METRIC_DESCRIPTORS = "metric_descriptors"


class LoggingService:
    def __init__(self, deps: ServiceDeps):
        self.deps = deps

    def write_entries(self, payload: dict[str, Any]) -> dict[str, Any]:
        entries = payload.get("entries", [])
        if not entries:
            raise InvalidArgument("Field 'entries' must not be empty.")

        defaults = {
            "logName": payload.get("logName", ""),
            "resource": payload.get("resource", {}),
            "labels": payload.get("labels", {}),
        }
        for entry in entries:
            merged = {**defaults, **{k: v for k, v in entry.items() if v is not None}}
            merged.setdefault("severity", "DEFAULT")
            merged["insertId"] = entry.get("insertId") or self.deps.ids.next_id()
            merged["timestamp"] = entry.get("timestamp") or self.deps.clock.now_rfc3339()
            merged["receiveTimestamp"] = self.deps.clock.now_rfc3339()
            if not merged["logName"]:
                raise InvalidArgument("Each entry needs a 'logName', or set one on the request.")
            key = f"{merged['logName']}/{self.deps.clock.now_epoch_millis()}-{merged['insertId']}"
            self.deps.store.put(LOG_ENTRIES, key, merged)
        return {}

    def list_entries(
        self, resource_names: list[str], page_size: int | None = None
    ) -> list[dict[str, Any]]:
        wanted = set(resource_names)
        entries = [
            entry
            for _, entry in self.deps.store.scan(LOG_ENTRIES)
            if not wanted or any(entry["logName"].startswith(name) for name in wanted)
        ]
        entries.sort(key=lambda entry: entry["timestamp"], reverse=True)
        return entries[:page_size] if page_size else entries

    def delete_log(self, log_name: str) -> None:
        for key, _ in list(self.deps.store.scan(LOG_ENTRIES, f"{log_name}/")):
            self.deps.store.delete(LOG_ENTRIES, key)

    def list_logs(self, parent: str) -> list[str]:
        names = {
            entry["logName"]
            for _, entry in self.deps.store.scan(LOG_ENTRIES)
            if entry["logName"].startswith(parent)
        }
        return sorted(names)

    def create_sink(self, parent: str, payload: dict[str, Any]) -> dict[str, Any]:
        sink_name = payload.get("name")
        if not sink_name:
            raise InvalidArgument("Field 'name' is required.")
        sink = {
            "name": sink_name,
            "destination": payload.get("destination", ""),
            "filter": payload.get("filter", ""),
            "description": payload.get("description", ""),
            "writerIdentity": f"serviceAccount:logging@{self.deps.universe.service_account_domain}",
            "createTime": self.deps.clock.now_rfc3339(),
        }
        self.deps.store.put(LOG_SINKS, f"{parent}/sinks/{sink_name}", sink)
        return sink

    def get_sink(self, name: str) -> dict[str, Any]:
        sink = self.deps.store.get(LOG_SINKS, name)
        if sink is None:
            raise NotFound(f"Sink not found: {name}")
        return sink

    def list_sinks(self, parent: str) -> list[dict[str, Any]]:
        return [sink for _, sink in self.deps.store.scan(LOG_SINKS, f"{parent}/sinks/")]

    def delete_sink(self, name: str) -> None:
        if not self.deps.store.delete(LOG_SINKS, name):
            raise NotFound(f"Sink not found: {name}")


class MonitoringService:
    def __init__(self, deps: ServiceDeps):
        self.deps = deps

    def create_time_series(self, project: str, payload: dict[str, Any]) -> dict[str, Any]:
        series = payload.get("timeSeries", [])
        if not series:
            raise InvalidArgument("Field 'timeSeries' must not be empty.")
        for entry in series:
            metric_type = entry.get("metric", {}).get("type", "unknown")
            stamp = self.deps.clock.now_epoch_millis()
            key = f"{project}/{metric_type}/{stamp}-{self.deps.ids.next_id()[:8]}"
            self.deps.store.put(TIME_SERIES, key, {**entry, "project": project})
        return {}

    def list_time_series(self, project: str, metric_filter: str = "") -> list[dict[str, Any]]:
        series = [entry for _, entry in self.deps.store.scan(TIME_SERIES, f"{project}/")]
        if metric_filter:
            wanted = _filter_metric_type(metric_filter)
            if wanted:
                series = [s for s in series if s.get("metric", {}).get("type") == wanted]
        return series

    def create_metric_descriptor(self, project: str, payload: dict[str, Any]) -> dict[str, Any]:
        metric_type = payload.get("type")
        if not metric_type:
            raise InvalidArgument("Field 'type' is required.")
        descriptor = {
            **payload,
            "name": f"projects/{project}/metricDescriptors/{metric_type}",
        }
        self.deps.store.put(METRIC_DESCRIPTORS, descriptor["name"], descriptor)
        return descriptor

    def get_metric_descriptor(self, name: str) -> dict[str, Any]:
        descriptor = self.deps.store.get(METRIC_DESCRIPTORS, name)
        if descriptor is None:
            raise NotFound(f"Metric descriptor not found: {name}")
        return descriptor

    def list_metric_descriptors(self, project: str) -> list[dict[str, Any]]:
        return [
            descriptor
            for _, descriptor in self.deps.store.scan(
                METRIC_DESCRIPTORS, f"projects/{project}/metricDescriptors/"
            )
        ]

    def delete_metric_descriptor(self, name: str) -> None:
        if not self.deps.store.delete(METRIC_DESCRIPTORS, name):
            raise NotFound(f"Metric descriptor not found: {name}")

    def list_monitored_resource_descriptors(self, project: str) -> list[dict[str, Any]]:
        """S3NS runs one region, so the interesting resource types are the local ones."""
        return [
            {
                "name": f"projects/{project}/monitoredResourceDescriptors/{resource_type}",
                "type": resource_type,
                "displayName": display,
                "labels": [
                    {"key": "project_id", "valueType": "STRING"},
                    {"key": "location", "valueType": "STRING"},
                ],
            }
            for resource_type, display in (
                ("gce_instance", "VM Instance"),
                ("gcs_bucket", "Cloud Storage bucket"),
                ("pubsub_topic", "Pub/Sub topic"),
                ("k8s_container", "Kubernetes container"),
                ("global", "Global"),
            )
        ]


def _filter_metric_type(expression: str) -> str | None:
    """Extract ``metric.type = "x"`` from a Monitoring filter; ignore anything richer."""
    for clause in expression.split(" AND "):
        left, separator, right = clause.partition("=")
        if separator and left.strip() in {"metric.type", "metric.type "}:
            return right.strip().strip('"')
    return None
