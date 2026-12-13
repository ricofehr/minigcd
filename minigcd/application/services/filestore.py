"""Filestore v1: managed NFS instances.

Cloud de Confiance offers the regional tier only, from 1 TiB to 9.75 TiB, reached by direct
peering. Instances are born ``READY`` and their mutations return finished operations; no NFS
server exists behind them.
"""

from __future__ import annotations

import ipaddress
from typing import Any

from ...domain.errors import InvalidArgument
from ...domain.names import validate_gce_name
from ...domain.operation import done_operation
from ..payload import apply_update_mask, as_dict_list, as_str
from .base import Collection, ServiceDeps

INSTANCE_TYPE = "type.googleapis.com/google.cloud.filestore.v1.Instance"
EMPTY_TYPE = "type.googleapis.com/google.protobuf.Empty"
DIRECT_PEERING = "DIRECT_PEERING"
RESERVED_RANGE = "10.200.0.0/29"
"""What Filestore allocates from the peered range; the instance answers on its first host."""

_OUTPUT_ONLY = ("name", "state", "createTime", "etag", "satisfiesPzs", "satisfiesPzi")


class FilestoreService:
    """Use cases for file.s3nsapis.fr."""

    def __init__(self, deps: ServiceDeps):
        self.deps = deps
        self.instances = Collection(deps.store, "filestore_instances", "Instance")

    def create_instance(
        self, parent: str, instance_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        validate_gce_name("instance", instance_id)
        self.deps.parity.check_regional_location(parent.rsplit("/", 1)[1])
        if not as_dict_list(payload, "fileShares"):
            raise InvalidArgument("An instance requires 'fileShares'.")
        if not as_dict_list(payload, "networks"):
            raise InvalidArgument("An instance requires 'networks'.")
        self.deps.parity.check_filestore_instance(payload)
        name = f"{parent}/instances/{instance_id}"
        instance = {key: value for key, value in payload.items() if key not in _OUTPUT_ONLY}
        instance.update(
            name=name,
            state="READY",
            createTime=self.deps.clock.now_rfc3339(),
            networks=[_network(network) for network in as_dict_list(payload, "networks")],
            etag=self._etag(),
            satisfiesPzs=False,
        )
        self.instances.create(name, instance)
        return self._operation(parent, "create", instance)

    def get_instance(self, name: str) -> dict[str, Any]:
        return self.instances.get(name)

    def list_instances(self, parent: str) -> dict[str, Any]:
        return {"instances": self.instances.list(f"{parent}/instances/")}

    def patch_instance(
        self, name: str, payload: dict[str, Any], update_mask: str
    ) -> dict[str, Any]:
        body = {key: value for key, value in payload.items() if key not in _OUTPUT_ONLY}
        patched = apply_update_mask(self.get_instance(name), body, update_mask, _OUTPUT_ONLY)
        self.deps.parity.check_filestore_instance(patched)
        patched["networks"] = [_network(network) for network in as_dict_list(patched, "networks")]
        patched["etag"] = self._etag()
        self.instances.put(name, patched)
        return self._operation(_parent_of(name), "update", patched)

    def delete_instance(self, name: str) -> dict[str, Any]:
        self.instances.delete(name)
        return self._operation(_parent_of(name), "delete", {}, EMPTY_TYPE)

    def get_operation(self, name: str) -> dict[str, Any]:
        return done_operation(name, {}, EMPTY_TYPE)

    def _operation(
        self, parent: str, verb: str, response: dict[str, Any], type_url: str = INSTANCE_TYPE
    ) -> dict[str, Any]:
        now = self.deps.clock.now_rfc3339()
        metadata = {
            "@type": "type.googleapis.com/google.cloud.common.OperationMetadata",
            "createTime": now,
            "endTime": now,
            "target": response.get("name", ""),
            "verb": verb,
            "apiVersion": "v1",
        }
        name = f"{parent}/operations/operation-{self.deps.ids.next_id()[:16]}"
        return done_operation(name, response, type_url, metadata)

    def _etag(self) -> str:
        return self.deps.ids.next_id()[:12]


def _network(network: dict[str, Any]) -> dict[str, Any]:
    """Fill what Filestore allocates: the connect mode, the reserved range and the address.

    The address is the second host of the reserved range, whether Filestore picked the range
    or the client did, so it always falls inside the range the instance reports.
    """
    filled = {
        "modes": ["MODE_IPV4"],
        "connectMode": DIRECT_PEERING,
        "reservedIpRange": RESERVED_RANGE,
        **network,
    }
    try:
        address = ipaddress.ip_network(as_str(filled, "reservedIpRange"), strict=False)[2]
    except (ValueError, IndexError) as error:
        raise InvalidArgument(
            f"Field 'reservedIpRange' must be a CIDR block of at least /29: {error}"
        ) from error
    return {**filled, "ipAddresses": [str(address)]}


def _parent_of(name: str) -> str:
    return name.rsplit("/instances/", 1)[0]
