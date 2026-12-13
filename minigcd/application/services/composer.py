"""Managed Service for Apache Airflow (Composer) v1: environments.

Cloud de Confiance offers Gen 3 only — ``composer-3-*`` images — in the Large size and with
high resilience. Environments are born ``RUNNING`` with the URIs and bucket prefix a real one
reports, but no Airflow runs and no GKE cluster or bucket is created behind them.
"""

from __future__ import annotations

from typing import Any

from ...domain.errors import InvalidArgument
from ...domain.names import validate_gce_name
from ...domain.operation import done_operation
from ...domain.universe import strip_project_prefix
from ..parity import COMPOSER_ENVIRONMENT_SIZE, COMPOSER_RESILIENCE_MODE
from ..payload import apply_update_mask, as_dict, as_str
from .base import Collection, ServiceDeps

ENVIRONMENT_TYPE = "type.googleapis.com/google.cloud.orchestration.airflow.service.v1.Environment"
METADATA_TYPE = (
    "type.googleapis.com/google.cloud.orchestration.airflow.service.v1.OperationMetadata"
)
EMPTY_TYPE = "type.googleapis.com/google.protobuf.Empty"

_OUTPUT_ONLY = ("uuid", "state", "createTime", "updateTime", "satisfiesPzs", "satisfiesPzi")
_CONFIG_OUTPUT_ONLY = ("airflowUri", "airflowByoidUri", "dagGcsPrefix", "gkeCluster")


class ComposerService:
    """Use cases for composer.s3nsapis.fr."""

    def __init__(self, deps: ServiceDeps):
        self.deps = deps
        self.environments = Collection(deps.store, "composer_environments", "Environment")

    def create_environment(self, parent: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.deps.parity.check_regional_location(parent.rsplit("/", 1)[1])
        name = as_str(payload, "name")
        environment_id = name.removeprefix(f"{parent}/environments/")
        if environment_id == name:
            raise InvalidArgument(f"Field 'name' must be {parent}/environments/<id>.")
        validate_gce_name("environment", environment_id)
        config = self._config(as_dict(payload, "config"))
        uuid = self.deps.ids.next_id()
        now = self.deps.clock.now_rfc3339()
        environment = {key: value for key, value in payload.items() if key not in _OUTPUT_ONLY}
        environment.update(
            name=name,
            config=self._computed(name, uuid, config),
            uuid=uuid,
            state="RUNNING",
            createTime=now,
            updateTime=now,
            satisfiesPzs=False,
        )
        self.environments.create(name, environment)
        return self._operation(parent, "CREATE", name, environment)

    def get_environment(self, name: str) -> dict[str, Any]:
        return self.environments.get(name)

    def list_environments(self, parent: str) -> dict[str, Any]:
        return {"environments": self.environments.list(f"{parent}/environments/")}

    def patch_environment(
        self, name: str, payload: dict[str, Any], update_mask: str
    ) -> dict[str, Any]:
        if not update_mask:
            raise InvalidArgument("Query parameter 'updateMask' is required.")
        body = {key: value for key, value in payload.items() if key not in _OUTPUT_ONLY}
        patched = apply_update_mask(
            self.get_environment(name), body, update_mask, ("name", *_OUTPUT_ONLY)
        )
        config = self._config(as_dict(patched, "config"))
        patched["config"] = self._computed(name, patched["uuid"], config)
        patched["updateTime"] = self.deps.clock.now_rfc3339()
        self.environments.put(name, patched)
        return self._operation(_parent_of(name), "UPDATE", name, patched)

    def delete_environment(self, name: str) -> dict[str, Any]:
        self.environments.delete(name)
        return self._operation(_parent_of(name), "DELETE", name, {}, EMPTY_TYPE)

    def get_operation(self, name: str) -> dict[str, Any]:
        return done_operation(name, {}, EMPTY_TYPE)

    def _config(self, config: dict[str, Any]) -> dict[str, Any]:
        """Check the S3NS rules, then default what Cloud de Confiance allows only one of."""
        self.deps.parity.check_composer_config(config)
        config = {key: value for key, value in config.items() if key not in _CONFIG_OUTPUT_ONLY}
        config.setdefault("environmentSize", COMPOSER_ENVIRONMENT_SIZE)
        config.setdefault("resilienceMode", COMPOSER_RESILIENCE_MODE)
        return config

    def _computed(self, name: str, uuid: str, config: dict[str, Any]) -> dict[str, Any]:
        """The fields a real environment reports about the resources it created."""
        _, project, _, location, _, environment_id = name.split("/")
        slug = f"{environment_id}-{uuid[:8]}"
        host = f"{slug}-dot-{location}.composer.{self.deps.universe.api_domain}"
        return {
            **config,
            "airflowUri": f"https://{host}",
            "airflowByoidUri": f"https://{slug}.composer.byoid.{self.deps.universe.api_domain}",
            "dagGcsPrefix": f"gs://{location}-{environment_id}-bucket/dags",
            "gkeCluster": (
                f"projects/{strip_project_prefix(project)}/locations/{location}"
                f"/clusters/{location}-{environment_id}-gke"
            ),
        }

    def _operation(
        self,
        parent: str,
        operation_type: str,
        resource: str,
        response: dict[str, Any],
        type_url: str = ENVIRONMENT_TYPE,
    ) -> dict[str, Any]:
        now = self.deps.clock.now_rfc3339()
        metadata = {
            "@type": METADATA_TYPE,
            "state": "SUCCEEDED",
            "operationType": operation_type,
            "resource": resource,
            "resourceUuid": response.get("uuid", ""),
            "createTime": now,
            "endTime": now,
        }
        name = f"{parent}/operations/{self.deps.ids.next_id()}"
        return done_operation(name, response, type_url, metadata)


def _parent_of(name: str) -> str:
    return name.rsplit("/environments/", 1)[0]
