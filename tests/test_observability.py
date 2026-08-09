"""Cloud Logging and Cloud Monitoring."""

from __future__ import annotations

from .conftest import PROJECT

LOG_NAME = f"projects/{PROJECT}/logs/app"
MONITORING = f"/monitoring/v3/projects/{PROJECT}"


class TestLogging:
    def test_write_then_read_back(self, client):
        written = client.post(
            "/logging/v2/entries:write",
            json={
                "logName": LOG_NAME,
                "resource": {"type": "global"},
                "entries": [{"textPayload": "hello"}, {"textPayload": "world"}],
            },
        )
        assert written.status_code == 200

        entries = client.post(
            "/logging/v2/entries:list", json={"resourceNames": [LOG_NAME]}
        ).json()["entries"]
        assert {entry["textPayload"] for entry in entries} == {"hello", "world"}
        assert all(entry["logName"] == LOG_NAME for entry in entries)
        assert all(entry["severity"] == "DEFAULT" for entry in entries)
        assert all(entry["insertId"] for entry in entries)

    def test_entry_level_fields_override_the_request_defaults(self, client):
        client.post(
            "/logging/v2/entries:write",
            json={
                "logName": LOG_NAME,
                "resource": {"type": "global"},
                "entries": [{"textPayload": "boom", "severity": "ERROR"}],
            },
        )
        entry = client.post("/logging/v2/entries:list", json={"resourceNames": []}).json()[
            "entries"
        ][0]
        assert entry["severity"] == "ERROR"

    def test_entries_are_required(self, client):
        response = client.post("/logging/v2/entries:write", json={"logName": LOG_NAME})
        assert response.status_code == 400

    def test_a_log_name_is_required_somewhere(self, client):
        response = client.post(
            "/logging/v2/entries:write", json={"entries": [{"textPayload": "orphan"}]}
        )
        assert response.status_code == 400

    def test_page_size_limits_the_read(self, client):
        client.post(
            "/logging/v2/entries:write",
            json={
                "logName": LOG_NAME,
                "entries": [{"textPayload": str(index)} for index in range(5)],
            },
        )
        entries = client.post(
            "/logging/v2/entries:list", json={"resourceNames": [LOG_NAME], "pageSize": 2}
        ).json()["entries"]
        assert len(entries) == 2

    def test_list_and_delete_logs(self, client):
        client.post(
            "/logging/v2/entries:write",
            json={"logName": LOG_NAME, "entries": [{"textPayload": "x"}]},
        )
        assert client.get(f"/logging/v2/projects/{PROJECT}/logs").json()["logNames"] == [LOG_NAME]

        assert client.delete(f"/logging/v2/projects/{PROJECT}/logs/app").status_code == 200
        assert client.get(f"/logging/v2/projects/{PROJECT}/logs").json()["logNames"] == []

    def test_sinks(self, client):
        created = client.post(
            f"/logging/v2/projects/{PROJECT}/sinks",
            json={"name": "to-bucket", "destination": "storage.s3nsapis.fr/buckets/logs"},
        ).json()
        assert created["writerIdentity"].endswith("s3ns.iam.gserviceaccount.com")

        assert len(client.get(f"/logging/v2/projects/{PROJECT}/sinks").json()["sinks"]) == 1
        assert (
            client.get(f"/logging/v2/projects/{PROJECT}/sinks/to-bucket").json()["name"]
            == "to-bucket"
        )
        assert client.delete(f"/logging/v2/projects/{PROJECT}/sinks/to-bucket").status_code == 200
        assert client.get(f"/logging/v2/projects/{PROJECT}/sinks/to-bucket").status_code == 404

    def test_sink_name_is_required(self, client):
        assert client.post(f"/logging/v2/projects/{PROJECT}/sinks", json={}).status_code == 400


class TestMonitoring:
    def test_write_then_read_time_series(self, client):
        written = client.post(
            f"{MONITORING}/timeSeries",
            json={
                "timeSeries": [
                    {
                        "metric": {"type": "custom.googleapis.com/orders"},
                        "resource": {"type": "global"},
                        "points": [{"value": {"int64Value": "3"}}],
                    }
                ]
            },
        )
        assert written.status_code == 200
        series = client.get(f"{MONITORING}/timeSeries").json()["timeSeries"]
        assert len(series) == 1
        assert series[0]["metric"]["type"] == "custom.googleapis.com/orders"

    def test_filter_by_metric_type(self, client):
        for metric_type in ("custom.googleapis.com/a", "custom.googleapis.com/b"):
            client.post(
                f"{MONITORING}/timeSeries",
                json={"timeSeries": [{"metric": {"type": metric_type}, "points": []}]},
            )
        filtered = client.get(
            f'{MONITORING}/timeSeries?filter=metric.type = "custom.googleapis.com/a"'
        ).json()["timeSeries"]
        assert [item["metric"]["type"] for item in filtered] == ["custom.googleapis.com/a"]

    def test_time_series_are_required(self, client):
        assert client.post(f"{MONITORING}/timeSeries", json={"timeSeries": []}).status_code == 400

    def test_metric_descriptors(self, client):
        created = client.post(
            f"{MONITORING}/metricDescriptors",
            json={
                "type": "custom.googleapis.com/orders",
                "metricKind": "GAUGE",
                "valueType": "INT64",
            },
        ).json()
        assert (
            created["name"] == f"projects/{PROJECT}/metricDescriptors/custom.googleapis.com/orders"
        )

        assert len(client.get(f"{MONITORING}/metricDescriptors").json()["metricDescriptors"]) == 1
        assert (
            client.get(f"{MONITORING}/metricDescriptors/custom.googleapis.com/orders").json()[
                "metricKind"
            ]
            == "GAUGE"
        )
        assert (
            client.delete(
                f"{MONITORING}/metricDescriptors/custom.googleapis.com/orders"
            ).status_code
            == 200
        )
        assert (
            client.get(f"{MONITORING}/metricDescriptors/custom.googleapis.com/orders").status_code
            == 404
        )

    def test_descriptor_type_is_required(self, client):
        assert client.post(f"{MONITORING}/metricDescriptors", json={}).status_code == 400

    def test_monitored_resource_descriptors(self, client):
        descriptors = client.get(f"{MONITORING}/monitoredResourceDescriptors").json()[
            "resourceDescriptors"
        ]
        assert {item["type"] for item in descriptors} >= {"gce_instance", "gcs_bucket", "global"}
