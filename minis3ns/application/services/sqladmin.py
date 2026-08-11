"""Cloud SQL Admin v1beta4 — control plane only.

An instance gets a connection name, an IP, a `RUNNABLE` state and a server CA certificate, but
**no MySQL or PostgreSQL process listens behind it**. This is the same trade-off Compute Engine
and GKE make here: what a local dev loop needs from Cloud SQL is the control plane — Terraform
plans, ``gcloud sql`` calls, IAM wiring — and a real database is one ``docker run`` away.

The S3NS restrictions are unusually sharp for this product, and all four are the kind that only
surface at ``terraform apply`` against the real thing:
SQL Server does not exist, Enterprise edition does not exist, the only machine shapes are the
performance-optimized C3 tiers, and storage is Hyperdisk.
https://documentation.s3ns.fr/sql/docs/tpc-differences
"""

from __future__ import annotations

from typing import Any

from ...domain import machines
from ...domain.errors import AlreadyExists, InvalidArgument, NotFound
from ...domain.names import validate_gce_name
from ...domain.universe import strip_project_prefix
from ..payload import as_bool, as_dict, as_int, as_str
from .base import ServiceDeps

INSTANCES = "sql_instances"
DATABASES = "sql_databases"
USERS = "sql_users"
BACKUP_RUNS = "sql_backup_runs"
OPERATIONS = "sql_operations"

DEFAULT_DATABASE_VERSION = "POSTGRES_16"
DEFAULT_TIER = machines.SQL_TIERS[0]
DEFAULT_EDITION = "ENTERPRISE_PLUS"
DEFAULT_DISK_TYPE = machines.SQL_STORAGE_TYPES[0]
DEFAULT_DISK_SIZE_GB = 100

DEFAULT_CHARSET = {"MYSQL": "utf8", "POSTGRES": "UTF8"}
DEFAULT_COLLATION = {"MYSQL": "utf8_general_ci", "POSTGRES": "en_US.UTF8"}

DATABASE_FLAGS: tuple[dict[str, Any], ...] = (
    {
        "kind": "sql#flag",
        "name": "max_connections",
        "type": "INTEGER",
        "appliesTo": ["POSTGRES_16", "POSTGRES_17", "MYSQL_8_0"],
        "minValue": "14",
        "maxValue": "262143",
        "requiresRestart": True,
    },
    {
        "kind": "sql#flag",
        "name": "log_min_duration_statement",
        "type": "INTEGER",
        "appliesTo": ["POSTGRES_16", "POSTGRES_17"],
        "minValue": "-1",
        "maxValue": "2147483647",
        "requiresRestart": False,
    },
    {
        "kind": "sql#flag",
        "name": "cloudsql.iam_authentication",
        "type": "BOOLEAN",
        "appliesTo": ["POSTGRES_16", "POSTGRES_17", "MYSQL_8_0"],
        "requiresRestart": True,
    },
)
"""A handful of real flags. ``gcloud sql flags list`` and the provider both read this."""


class CloudSqlService:
    """Use cases for sqladmin.s3nsapis.fr."""

    def __init__(self, deps: ServiceDeps):
        self.deps = deps

    # --- instances ----------------------------------------------------------------------

    def insert_instance(self, project_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        name = as_str(payload, "name")
        if not name:
            raise InvalidArgument("Field 'name' is required.")
        validate_gce_name("Cloud SQL instance", name)
        key = self._key(project_id, name)
        if self.deps.store.get(INSTANCES, key) is not None:
            raise AlreadyExists(f"The Cloud SQL instance {name!r} already exists.")

        region = as_str(payload, "region", self.deps.universe.region)
        self.deps.parity.check_location(region)
        database_version = as_str(payload, "databaseVersion", DEFAULT_DATABASE_VERSION)
        self.deps.parity.check_database_version(database_version)
        settings = self._build_settings(as_dict(payload, "settings"))
        master = as_str(payload, "masterInstanceName")

        instance = {
            "kind": "sql#instance",
            "name": name,
            "project": project_id,
            "region": region,
            "databaseVersion": database_version,
            "databaseInstalledVersion": database_version,
            "state": "RUNNABLE",
            "instanceType": as_str(
                payload,
                "instanceType",
                "READ_REPLICA_INSTANCE" if master else "CLOUD_SQL_INSTANCE",
            ),
            "backendType": "SECOND_GEN",
            "connectionName": (f"{strip_project_prefix(project_id)}:{region}:{name}"),
            "gceZone": self.deps.universe.zone_names[0],
            "settings": settings,
            "ipAddresses": self._ip_addresses(settings, f"{project_id}/{name}"),
            "serviceAccountEmailAddress": self.deps.universe.service_account_email(
                f"p-{_numeric_suffix(name)}", project_id
            ),
            "serverCaCert": self._server_ca_cert(name),
            "maintenanceVersion": f"{database_version}.R20260701.00_00",
            "createTime": self.deps.clock.now_rfc3339(),
            "selfLink": self._link(project_id, f"instances/{name}"),
        }
        if settings["ipConfiguration"].get("pscConfig", {}).get("pscEnabled"):
            instance["pscServiceAttachmentLink"] = (
                f"projects/{strip_project_prefix(project_id)}/regions/{region}"
                f"/serviceAttachments/{name}-psc"
            )
        if master:
            self._attach_replica(project_id, master, name)
            # Echoed exactly as it arrived. Both `instance` and `project:instance` name the
            # same primary, and the Terraform provider compares the answer against the string
            # it sent — normalising one into the other forces a replacement on every plan.
            instance["masterInstanceName"] = master
            instance["replicaConfiguration"] = {
                "kind": "sql#replicaConfiguration",
                "failoverTarget": as_bool(
                    as_dict(payload, "replicaConfiguration"), "failoverTarget"
                ),
            }
        self.deps.store.put(INSTANCES, key, instance)
        return self._operation(project_id, "CREATE", name, instance["selfLink"])

    def _attach_replica(self, project_id: str, master: str, replica: str) -> None:
        """Record the replica on its primary. Both ``instance`` and ``project:instance`` name
        the same one."""
        master_name = master.rsplit(":", 1)[-1]
        primary = self.get_instance(project_id, master_name)
        primary["replicaNames"] = sorted({*primary.get("replicaNames", []), replica})
        self.deps.store.put(INSTANCES, self._key(project_id, master_name), primary)

    def _detach_replica(self, project_id: str, master: str | None, replica: str) -> None:
        """Forget a deleted replica, so a re-apply does not read a phantom on the primary."""
        if not master:
            return
        master_name = master.rsplit(":", 1)[-1]
        primary = self.deps.store.get(INSTANCES, self._key(project_id, master_name))
        if primary is None:
            return
        primary["replicaNames"] = [
            name for name in primary.get("replicaNames", []) if name != replica
        ]
        self.deps.store.put(INSTANCES, self._key(project_id, master_name), primary)

    def get_instance(self, project_id: str, name: str) -> dict[str, Any]:
        instance = self.deps.store.get(INSTANCES, self._key(project_id, name))
        if instance is None:
            raise NotFound(f"The Cloud SQL instance {name!r} does not exist.")
        return instance

    def list_instances(self, project_id: str) -> dict[str, Any]:
        items = [instance for _, instance in self.deps.store.scan(INSTANCES, f"{project_id}/")]
        return {"kind": "sql#instancesList", "items": items}

    def patch_instance(self, project_id: str, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        instance = self.get_instance(project_id, name)
        if "databaseVersion" in payload:
            version = as_str(payload, "databaseVersion")
            self.deps.parity.check_database_version(version)
            instance["databaseVersion"] = version
        if "settings" in payload:
            merged = {**instance["settings"], **as_dict(payload, "settings")}
            instance["settings"] = self._build_settings(merged)
            instance["settings"]["settingsVersion"] = str(
                int(instance["settings"]["settingsVersion"]) + 1
            )
            instance["ipAddresses"] = self._ip_addresses(
                instance["settings"], f"{project_id}/{name}"
            )
        self.deps.store.put(INSTANCES, self._key(project_id, name), instance)
        return self._operation(project_id, "UPDATE", name, instance["selfLink"])

    def delete_instance(self, project_id: str, name: str) -> dict[str, Any]:
        instance = self.get_instance(project_id, name)
        if instance["settings"].get("deletionProtectionEnabled"):
            raise InvalidArgument(
                f"The Cloud SQL instance {name!r} has deletion protection enabled. Disable "
                "'settings.deletionProtectionEnabled' before deleting it."
            )
        self.deps.store.delete(INSTANCES, self._key(project_id, name))
        self._detach_replica(project_id, instance.get("masterInstanceName"), name)
        for collection in (DATABASES, USERS, BACKUP_RUNS):
            for key, _ in list(self.deps.store.scan(collection, f"{project_id}/{name}/")):
                self.deps.store.delete(collection, key)
        return self._operation(project_id, "DELETE", name, instance["selfLink"])

    def set_instance_state(self, project_id: str, name: str, state: str) -> dict[str, Any]:
        """``restart`` and ``stop`` land here; the emulator has nothing to actually restart."""
        instance = self.get_instance(project_id, name)
        instance["state"] = state
        self.deps.store.put(INSTANCES, self._key(project_id, name), instance)
        return self._operation(project_id, "RESTART", name, instance["selfLink"])

    # --- databases ----------------------------------------------------------------------

    def insert_database(
        self, project_id: str, instance_name: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        instance = self.get_instance(project_id, instance_name)
        name = as_str(payload, "name")
        if not name:
            raise InvalidArgument("Field 'name' is required.")
        key = self._child_key(project_id, instance_name, name)
        if self.deps.store.get(DATABASES, key) is not None:
            raise AlreadyExists(f"The database {name!r} already exists on {instance_name!r}.")

        engine = instance["databaseVersion"].split("_", 1)[0]
        database = {
            "kind": "sql#database",
            "name": name,
            "project": project_id,
            "instance": instance_name,
            "charset": as_str(payload, "charset", DEFAULT_CHARSET.get(engine, "UTF8")),
            "collation": as_str(payload, "collation", DEFAULT_COLLATION.get(engine, "en_US.UTF8")),
            "etag": self.deps.ids.next_id()[:16],
            "selfLink": self._link(project_id, f"instances/{instance_name}/databases/{name}"),
        }
        self.deps.store.put(DATABASES, key, database)
        return self._operation(project_id, "CREATE_DATABASE", instance_name, database["selfLink"])

    def get_database(self, project_id: str, instance_name: str, name: str) -> dict[str, Any]:
        database = self.deps.store.get(DATABASES, self._child_key(project_id, instance_name, name))
        if database is None:
            raise NotFound(f"The database {name!r} does not exist on {instance_name!r}.")
        return database

    def list_databases(self, project_id: str, instance_name: str) -> dict[str, Any]:
        self.get_instance(project_id, instance_name)
        prefix = f"{project_id}/{instance_name}/"
        return {
            "kind": "sql#databasesList",
            "items": [database for _, database in self.deps.store.scan(DATABASES, prefix)],
        }

    def patch_database(
        self, project_id: str, instance_name: str, name: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        database = self.get_database(project_id, instance_name, name)
        for field in ("charset", "collation"):
            if field in payload:
                database[field] = as_str(payload, field)
        self.deps.store.put(DATABASES, self._child_key(project_id, instance_name, name), database)
        return self._operation(project_id, "UPDATE_DATABASE", instance_name, database["selfLink"])

    def delete_database(self, project_id: str, instance_name: str, name: str) -> dict[str, Any]:
        database = self.get_database(project_id, instance_name, name)
        self.deps.store.delete(DATABASES, self._child_key(project_id, instance_name, name))
        return self._operation(project_id, "DELETE_DATABASE", instance_name, database["selfLink"])

    # --- users --------------------------------------------------------------------------

    def insert_user(
        self, project_id: str, instance_name: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        instance = self.get_instance(project_id, instance_name)
        name = as_str(payload, "name")
        if not name:
            raise InvalidArgument("Field 'name' is required.")
        user_type = as_str(payload, "type", "BUILT_IN")
        self.deps.parity.check_sql_iam_user_type(user_type)
        user = {
            "kind": "sql#user",
            "name": name,
            "project": project_id,
            "instance": instance_name,
            "host": as_str(payload, "host"),
            "type": user_type,
            "etag": self.deps.ids.next_id()[:16],
        }
        self.deps.store.put(USERS, self._child_key(project_id, instance_name, name), user)
        return self._operation(project_id, "CREATE_USER", instance_name, instance["selfLink"])

    def list_users(self, project_id: str, instance_name: str) -> dict[str, Any]:
        self.get_instance(project_id, instance_name)
        prefix = f"{project_id}/{instance_name}/"
        return {
            "kind": "sql#usersList",
            "items": [user for _, user in self.deps.store.scan(USERS, prefix)],
        }

    def update_user(
        self, project_id: str, instance_name: str, name: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        instance = self.get_instance(project_id, instance_name)
        key = self._child_key(project_id, instance_name, name)
        user = self.deps.store.get(USERS, key)
        if user is None:
            raise NotFound(f"The user {name!r} does not exist on {instance_name!r}.")
        if "type" in payload:
            self.deps.parity.check_sql_iam_user_type(as_str(payload, "type"))
            user["type"] = as_str(payload, "type")
        if "host" in payload:
            user["host"] = as_str(payload, "host")
        self.deps.store.put(USERS, key, user)
        return self._operation(project_id, "UPDATE_USER", instance_name, instance["selfLink"])

    def delete_user(self, project_id: str, instance_name: str, name: str) -> dict[str, Any]:
        instance = self.get_instance(project_id, instance_name)
        key = self._child_key(project_id, instance_name, name)
        if not self.deps.store.delete(USERS, key):
            raise NotFound(f"The user {name!r} does not exist on {instance_name!r}.")
        return self._operation(project_id, "DELETE_USER", instance_name, instance["selfLink"])

    # --- backup runs --------------------------------------------------------------------

    def insert_backup_run(
        self, project_id: str, instance_name: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        instance = self.get_instance(project_id, instance_name)
        backup_id = self.deps.ids.next_id()[:16]
        now = self.deps.clock.now_rfc3339()
        run = {
            "kind": "sql#backupRun",
            "id": backup_id,
            "project": project_id,
            "instance": instance_name,
            "status": "SUCCESSFUL",
            "type": "ON_DEMAND",
            "description": as_str(payload, "description"),
            "location": self.deps.universe.region,
            "enqueuedTime": now,
            "startTime": now,
            "endTime": now,
            "windowStartTime": now,
            "backupKind": "SNAPSHOT",
            "selfLink": self._link(project_id, f"instances/{instance_name}/backupRuns/{backup_id}"),
        }
        self.deps.store.put(BACKUP_RUNS, self._child_key(project_id, instance_name, backup_id), run)
        return self._operation(project_id, "BACKUP_VOLUME", instance_name, instance["selfLink"])

    def get_backup_run(self, project_id: str, instance_name: str, run_id: str) -> dict[str, Any]:
        run = self.deps.store.get(BACKUP_RUNS, self._child_key(project_id, instance_name, run_id))
        if run is None:
            raise NotFound(f"The backup run {run_id!r} does not exist on {instance_name!r}.")
        return run

    def list_backup_runs(self, project_id: str, instance_name: str) -> dict[str, Any]:
        self.get_instance(project_id, instance_name)
        prefix = f"{project_id}/{instance_name}/"
        return {
            "kind": "sql#backupRunsList",
            "items": [run for _, run in self.deps.store.scan(BACKUP_RUNS, prefix)],
        }

    def delete_backup_run(self, project_id: str, instance_name: str, run_id: str) -> dict[str, Any]:
        run = self.get_backup_run(project_id, instance_name, run_id)
        self.deps.store.delete(BACKUP_RUNS, self._child_key(project_id, instance_name, run_id))
        return self._operation(project_id, "DELETE_BACKUP", instance_name, run["selfLink"])

    # --- operations, tiers and flags ----------------------------------------------------

    def get_operation(self, project_id: str, name: str) -> dict[str, Any]:
        operation = self.deps.store.get(OPERATIONS, self._key(project_id, name))
        if operation is None:
            raise NotFound(f"The operation {name!r} does not exist.")
        return operation

    def list_operations(self, project_id: str) -> dict[str, Any]:
        return {
            "kind": "sql#operationsList",
            "items": [op for _, op in self.deps.store.scan(OPERATIONS, f"{project_id}/")],
        }

    def list_tiers(self, project_id: str) -> dict[str, Any]:
        """Only the performance-optimized C3 tiers exist, so this is the whole catalogue."""
        del project_id
        region = self.deps.universe.region
        return {
            "kind": "sql#tiersList",
            "items": [
                {
                    "kind": "sql#tier",
                    "tier": tier,
                    "RAM": str(_cpus(tier) * 8 * 1024**3),
                    "Disk": str(DEFAULT_DISK_SIZE_GB * 1024**3),
                    "region": [region],
                }
                for tier in machines.SQL_TIERS
            ],
        }

    def list_flags(self) -> dict[str, Any]:
        return {"kind": "sql#flagsList", "items": list(DATABASE_FLAGS)}

    # --- helpers ------------------------------------------------------------------------

    def _build_settings(self, requested: dict[str, Any]) -> dict[str, Any]:
        """Validate the S3NS-restricted fields, then fill in everything the provider reads.

        Omitting a field the Terraform provider defaults turns into permanent plan drift, so
        the response is deliberately fuller than the request.
        """
        tier = as_str(requested, "tier", DEFAULT_TIER)
        self.deps.parity.check_sql_tier(tier)
        edition = as_str(requested, "edition", DEFAULT_EDITION)
        self.deps.parity.check_sql_edition(edition)
        disk_type = as_str(requested, "dataDiskType", DEFAULT_DISK_TYPE)
        self.deps.parity.check_sql_storage(disk_type)
        self.deps.parity.check_sql_data_cache(
            as_bool(as_dict(requested, "dataCacheConfig"), "dataCacheEnabled")
        )
        self._check_availability(as_str(requested, "availabilityType", "ZONAL"))

        ip_config = as_dict(requested, "ipConfiguration")
        psc_config = as_dict(ip_config, "pscConfig")
        ipv4_enabled = as_bool(ip_config, "ipv4Enabled", True)
        psc_enabled = as_bool(psc_config, "pscEnabled")
        self.deps.parity.check_sql_private_network(as_str(ip_config, "privateNetwork"))
        self.deps.parity.check_sql_allocated_ip_range(as_str(ip_config, "allocatedIpRange"))
        self.deps.parity.check_sql_private_path(
            as_bool(ip_config, "enablePrivatePathForGoogleCloudServices")
        )
        self.deps.parity.check_psc_automation(psc_config.get("pscAutoConnections"))
        self.deps.parity.check_psc_public_ip(psc_enabled, ipv4_enabled)

        backup = as_dict(requested, "backupConfiguration")
        settings = {
            "kind": "sql#settings",
            "tier": tier,
            "edition": edition,
            "dataDiskType": disk_type,
            "dataDiskSizeGb": str(as_int(requested, "dataDiskSizeGb", DEFAULT_DISK_SIZE_GB)),
            "storageAutoResize": as_bool(requested, "storageAutoResize", True),
            "storageAutoResizeLimit": str(as_int(requested, "storageAutoResizeLimit", 0)),
            "availabilityType": as_str(requested, "availabilityType", "ZONAL"),
            "activationPolicy": as_str(requested, "activationPolicy", "ALWAYS"),
            "pricingPlan": as_str(requested, "pricingPlan", "PER_USE"),
            "deletionProtectionEnabled": as_bool(requested, "deletionProtectionEnabled"),
            "connectorEnforcement": as_str(requested, "connectorEnforcement", "NOT_REQUIRED"),
            "userLabels": as_dict(requested, "userLabels"),
            "databaseFlags": requested.get("databaseFlags", []),
            "settingsVersion": str(as_int(requested, "settingsVersion", 1)),
            "replicationType": "SYNCHRONOUS",
            "backupConfiguration": {
                "kind": "sql#backupConfiguration",
                "enabled": as_bool(backup, "enabled", True),
                "startTime": as_str(backup, "startTime", "03:00"),
                "location": self.deps.universe.region,
                "pointInTimeRecoveryEnabled": as_bool(backup, "pointInTimeRecoveryEnabled"),
                "transactionLogRetentionDays": as_int(backup, "transactionLogRetentionDays", 7),
                "backupRetentionSettings": {
                    "retentionUnit": "COUNT",
                    "retainedBackups": as_int(
                        as_dict(backup, "backupRetentionSettings"), "retainedBackups", 7
                    ),
                },
            },
            "ipConfiguration": {
                "ipv4Enabled": ipv4_enabled,
                # Echoed as sent. The `sql-networking` rule refuses it in strict mode; in warn
                # and off mode the caller has asked for Google Cloud behaviour, and a field
                # blanked behind their back would be a second surprise on top of the first.
                "privateNetwork": as_str(ip_config, "privateNetwork"),
                "requireSsl": as_bool(ip_config, "requireSsl"),
                "sslMode": as_str(ip_config, "sslMode", "ALLOW_UNENCRYPTED_AND_ENCRYPTED"),
                "authorizedNetworks": ip_config.get("authorizedNetworks", []),
                "enablePrivatePathForGoogleCloudServices": as_bool(
                    ip_config, "enablePrivatePathForGoogleCloudServices"
                ),
                **_psc_config(psc_config),
            },
            "locationPreference": {
                "kind": "sql#locationPreference",
                "zone": self.deps.universe.zone_names[0],
            },
        }
        # Only when asked for: S3NS applies maintenance automatically when no window is
        # configured, and echoing an empty one back is permanent `tofu plan` drift.
        if requested.get("maintenanceWindow"):
            settings["maintenanceWindow"] = {
                "kind": "sql#maintenanceWindow",
                **as_dict(requested, "maintenanceWindow"),
            }
        return settings

    def _check_availability(self, availability: str) -> None:
        """Regional (multi-zone) HA is fine; anything implying a second region is not."""
        if availability.upper() in ("ZONAL", "REGIONAL"):
            return
        raise InvalidArgument(
            f"Availability type {availability!r} is not valid. Cloud de Confiance offers ZONAL "
            "and REGIONAL (multi-zone) availability within u-france-east1."
        )

    def _ip_addresses(self, settings: dict[str, Any], seed: str) -> list[dict[str, Any]]:
        addresses = []
        if settings["ipConfiguration"].get("ipv4Enabled"):
            addresses.append({"type": "PRIMARY", "ipAddress": _deterministic_ip("34.76", seed)})
        if settings["ipConfiguration"].get("privateNetwork"):
            addresses.append({"type": "PRIVATE", "ipAddress": _deterministic_ip("10.20", seed)})
        return addresses

    def _server_ca_cert(self, instance_name: str) -> dict[str, Any]:
        now = self.deps.clock.now_rfc3339()
        return {
            "kind": "sql#sslCert",
            "instance": instance_name,
            "sha1Fingerprint": self.deps.ids.next_id()[:40],
            "commonName": f"C=FR,O=minis3ns,CN=emulated-ca-{instance_name}",
            "certSerialNumber": "0",
            "cert": f"-----BEGIN CERTIFICATE-----\nminis3ns-emulated-{instance_name}\n"
            "-----END CERTIFICATE-----\n",
            "createTime": now,
            "expirationTime": self.deps.clock.rfc3339_in(3650 * 24 * 3600),
        }

    def _operation(
        self, project_id: str, operation_type: str, target: str, target_link: str
    ) -> dict[str, Any]:
        """Cloud SQL operations are born DONE — see ``domain.operation`` for why."""
        name = self.deps.ids.next_id()
        now = self.deps.clock.now_rfc3339()
        operation = {
            "kind": "sql#operation",
            "name": name,
            "operationType": operation_type,
            "status": "DONE",
            "user": "minis3ns@localhost",
            "insertTime": now,
            "startTime": now,
            "endTime": now,
            "targetId": target,
            "targetLink": target_link,
            "targetProject": project_id,
            "selfLink": self._link(project_id, f"operations/{name}"),
        }
        self.deps.store.put(OPERATIONS, self._key(project_id, name), operation)
        return operation

    def _key(self, project_id: str, name: str) -> str:
        return f"{project_id}/{name}"

    def _child_key(self, project_id: str, instance_name: str, name: str) -> str:
        return f"{project_id}/{instance_name}/{name}"

    def _link(self, project_id: str, path: str) -> str:
        return self.deps.link_for("sqladmin", f"/sql/v1beta4/projects/{project_id}/{path}")


def _cpus(tier: str) -> int:
    return int(tier.rsplit("-", 1)[-1])


def _psc_config(requested: dict[str, Any]) -> dict[str, Any]:
    """Private Service Connect — the only private connectivity Cloud de Confiance offers.

    Private services access, the VPC-peering model Google Cloud uses for a private IP, is not
    available here, so a private Cloud SQL instance is reached through a service attachment.
    Omitted entirely unless asked for: an empty block reads back as drift.
    """
    if not requested:
        return {}
    return {
        "pscConfig": {
            "pscEnabled": as_bool(requested, "pscEnabled"),
            "allowedConsumerProjects": requested.get("allowedConsumerProjects", []),
        }
    }


def _numeric_suffix(seed: str) -> str:
    return str(sum(ord(character) for character in seed) * 7919)[:12]


def _deterministic_ip(prefix: str, seed: str) -> str:
    """Stable across calls so a re-read of the instance does not look like drift."""
    total = sum(ord(character) * (index + 1) for index, character in enumerate(seed))
    return f"{prefix}.{total % 254}.{total // 254 % 254}"
