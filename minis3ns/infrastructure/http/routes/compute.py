"""Compute Engine v1 routes.

Custom methods (``/instances/{name}/start``) are registered before the plain resource paths,
because ``{instance}`` would otherwise swallow the trailing segment.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from starlette.requests import Request
from starlette.responses import Response

from ..envelope import json_response
from ..router import Router, read_json
from . import compute_hybrid, compute_lb

if TYPE_CHECKING:
    from ....context import Context

BASE = "/compute/v1/projects/{project}"


def build(context: "Context") -> list[Router]:
    router = Router("compute")
    service = context.compute

    # --- instance custom methods --------------------------------------------------------
    @router.post(f"{BASE}/zones/{{zone}}/instances/{{instance}}/start")
    async def start_instance(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.set_instance_status(
                params["project"], params["zone"], params["instance"], "start", "RUNNING"
            )
        )

    @router.post(f"{BASE}/zones/{{zone}}/instances/{{instance}}/stop")
    async def stop_instance(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.set_instance_status(
                params["project"], params["zone"], params["instance"], "stop", "TERMINATED"
            )
        )

    @router.post(f"{BASE}/zones/{{zone}}/instances/{{instance}}/reset")
    async def reset_instance(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.set_instance_status(
                params["project"], params["zone"], params["instance"], "reset", "RUNNING"
            )
        )

    @router.post(f"{BASE}/zones/{{zone}}/instances/{{instance}}/setMachineType")
    async def set_machine_type(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(
            service.set_machine_type(params["project"], params["zone"], params["instance"], body)
        )

    @router.post(f"{BASE}/zones/{{zone}}/instances/{{instance}}/setMetadata")
    async def set_metadata(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(
            service.set_instance_field(
                params["project"],
                params["zone"],
                params["instance"],
                "metadata",
                body,
                "setMetadata",
            )
        )

    @router.post(f"{BASE}/zones/{{zone}}/instances/{{instance}}/setLabels")
    async def set_labels(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(
            service.set_instance_field(
                params["project"],
                params["zone"],
                params["instance"],
                "labels",
                body.get("labels", {}),
                "setLabels",
            )
        )

    @router.post(f"{BASE}/zones/{{zone}}/instances/{{instance}}/attachDisk")
    async def attach_disk(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(
            service.attach_disk(params["project"], params["zone"], params["instance"], body)
        )

    @router.post(f"{BASE}/zones/{{zone}}/instances/{{instance}}/detachDisk")
    async def detach_disk(request: Request, params: dict[str, str]) -> Response:
        device = request.query_params.get("deviceName", "")
        return json_response(
            service.detach_disk(params["project"], params["zone"], params["instance"], device)
        )

    # --- instances ----------------------------------------------------------------------
    @router.post(f"{BASE}/zones/{{zone}}/instances")
    async def insert_instance(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        context.ensure_project(params["project"])
        return json_response(service.insert_instance(params["project"], params["zone"], body))

    @router.get(f"{BASE}/zones/{{zone}}/instances")
    async def list_instances(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            _list("compute#instanceList", service.list_instances(params["project"], params["zone"]))
        )

    @router.get(f"{BASE}/aggregated/instances")
    async def aggregated_instances(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            {
                "kind": "compute#instanceAggregatedList",
                "items": service.aggregated_instances(params["project"]),
            }
        )

    @router.get(f"{BASE}/zones/{{zone}}/instances/{{instance}}")
    async def get_instance(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.get_instance(params["project"], params["zone"], params["instance"])
        )

    @router.delete(f"{BASE}/zones/{{zone}}/instances/{{instance}}")
    async def delete_instance(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.delete_instance(params["project"], params["zone"], params["instance"])
        )

    # --- disks --------------------------------------------------------------------------
    @router.post(f"{BASE}/zones/{{zone}}/disks/{{disk}}/resize")
    async def resize_disk(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(
            service.resize_disk(params["project"], params["zone"], params["disk"], body)
        )

    @router.post(f"{BASE}/zones/{{zone}}/disks/{{disk}}/createSnapshot")
    async def create_snapshot(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(
            service.create_snapshot(params["project"], params["zone"], params["disk"], body)
        )

    @router.post(f"{BASE}/zones/{{zone}}/disks")
    async def insert_disk(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        context.ensure_project(params["project"])
        return json_response(service.insert_disk(params["project"], params["zone"], body))

    @router.get(f"{BASE}/zones/{{zone}}/disks")
    async def list_disks(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            _list("compute#diskList", service.list_disks(params["project"], params["zone"]))
        )

    @router.get(f"{BASE}/zones/{{zone}}/disks/{{disk}}")
    async def get_disk(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_disk(params["project"], params["zone"], params["disk"]))

    @router.delete(f"{BASE}/zones/{{zone}}/disks/{{disk}}")
    async def delete_disk(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.delete_disk(params["project"], params["zone"], params["disk"]))

    # --- hardware catalogue -------------------------------------------------------------
    @router.get(f"{BASE}/zones/{{zone}}/machineTypes")
    async def list_machine_types(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            _list(
                "compute#machineTypeList",
                service.list_machine_types(params["project"], params["zone"]),
            )
        )

    @router.get(f"{BASE}/zones/{{zone}}/machineTypes/{{machine_type}}")
    async def get_machine_type(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.get_machine_type(params["project"], params["zone"], params["machine_type"])
        )

    @router.get(f"{BASE}/zones/{{zone}}/diskTypes")
    async def list_disk_types(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            _list(
                "compute#diskTypeList", service.list_disk_types(params["project"], params["zone"])
            )
        )

    @router.get(f"{BASE}/zones/{{zone}}/diskTypes/{{disk_type}}")
    async def get_disk_type(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.get_disk_type(params["project"], params["zone"], params["disk_type"])
        )

    @router.get(f"{BASE}/zones/{{zone}}/acceleratorTypes")
    async def list_accelerator_types(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            _list(
                "compute#acceleratorTypeList",
                service.list_accelerator_types(params["project"], params["zone"]),
            )
        )

    # --- instance groups ----------------------------------------------------------------
    @router.post(f"{BASE}/zones/{{zone}}/instanceGroups/{{group}}/addInstances")
    async def add_instances(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(
            service.set_instance_group_members(
                params["project"], params["zone"], params["group"], body, attach=True
            )
        )

    @router.post(f"{BASE}/zones/{{zone}}/instanceGroups/{{group}}/removeInstances")
    async def remove_instances(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(
            service.set_instance_group_members(
                params["project"], params["zone"], params["group"], body, attach=False
            )
        )

    @router.post(f"{BASE}/zones/{{zone}}/instanceGroups/{{group}}/setNamedPorts")
    async def set_named_ports(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(
            service.set_instance_group_named_ports(
                params["project"], params["zone"], params["group"], body
            )
        )

    @router.post(f"{BASE}/zones/{{zone}}/instanceGroups/{{group}}/listInstances")
    async def list_group_instances(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            _list(
                "compute#instanceGroupsListInstances",
                service.list_instance_group_instances(
                    params["project"], params["zone"], params["group"]
                ),
            )
        )

    @router.post(f"{BASE}/zones/{{zone}}/instanceGroups")
    async def insert_instance_group(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.insert_instance_group(params["project"], params["zone"], body))

    @router.get(f"{BASE}/zones/{{zone}}/instanceGroups")
    async def list_instance_groups(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            _list(
                "compute#instanceGroupList",
                service.list_instance_groups(params["project"], params["zone"]),
            )
        )

    @router.get(f"{BASE}/zones/{{zone}}/instanceGroups/{{group}}")
    async def get_instance_group(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.get_instance_group(params["project"], params["zone"], params["group"])
        )

    @router.delete(f"{BASE}/zones/{{zone}}/instanceGroups/{{group}}")
    async def delete_instance_group(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.delete_instance_group(params["project"], params["zone"], params["group"])
        )

    # --- instance group managers --------------------------------------------------------
    @router.post(f"{BASE}/zones/{{zone}}/instanceGroupManagers/{{manager}}/resize")
    async def resize_manager(request: Request, params: dict[str, str]) -> Response:
        size = int(request.query_params.get("size", 0))
        return json_response(
            service.resize_instance_group_manager(
                params["project"], params["zone"], params["manager"], size
            )
        )

    @router.post(f"{BASE}/zones/{{zone}}/instanceGroupManagers")
    async def insert_manager(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(
            service.insert_instance_group_manager(params["project"], params["zone"], body)
        )

    @router.get(f"{BASE}/zones/{{zone}}/instanceGroupManagers")
    async def list_managers(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            _list(
                "compute#instanceGroupManagerList",
                service.list_instance_group_managers(params["project"], params["zone"]),
            )
        )

    @router.get(f"{BASE}/zones/{{zone}}/instanceGroupManagers/{{manager}}")
    async def get_manager(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.get_instance_group_manager(params["project"], params["zone"], params["manager"])
        )

    @router.delete(f"{BASE}/zones/{{zone}}/instanceGroupManagers/{{manager}}")
    async def delete_manager(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.delete_instance_group_manager(
                params["project"], params["zone"], params["manager"]
            )
        )

    # --- operations ---------------------------------------------------------------------
    @router.post(f"{BASE}/zones/{{zone}}/operations/{{operation}}/wait")
    async def wait_zonal_operation(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.get_operation(params["project"], f"zones/{params['zone']}", params["operation"])
        )

    @router.get(f"{BASE}/zones/{{zone}}/operations/{{operation}}")
    async def get_zonal_operation(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.get_operation(params["project"], f"zones/{params['zone']}", params["operation"])
        )

    @router.delete(f"{BASE}/zones/{{zone}}/operations/{{operation}}")
    async def delete_zonal_operation(request: Request, params: dict[str, str]) -> Response:
        del request
        service.delete_operation(params["project"], f"zones/{params['zone']}", params["operation"])
        return Response(status_code=204)

    @router.get(f"{BASE}/zones/{{zone}}/operations")
    async def list_zonal_operations(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            _list(
                "compute#operationList",
                service.list_operations(params["project"], f"zones/{params['zone']}"),
            )
        )

    @router.post(f"{BASE}/regions/{{region}}/operations/{{operation}}/wait")
    async def wait_regional_operation(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.get_operation(
                params["project"], f"regions/{params['region']}", params["operation"]
            )
        )

    @router.get(f"{BASE}/regions/{{region}}/operations/{{operation}}")
    async def get_regional_operation(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.get_operation(
                params["project"], f"regions/{params['region']}", params["operation"]
            )
        )

    @router.delete(f"{BASE}/regions/{{region}}/operations/{{operation}}")
    async def delete_regional_operation(request: Request, params: dict[str, str]) -> Response:
        del request
        service.delete_operation(
            params["project"], f"regions/{params['region']}", params["operation"]
        )
        return json_response({})

    @router.get(f"{BASE}/regions/{{region}}/operations")
    async def list_regional_operations(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            _list(
                "compute#operationList",
                service.list_operations(params["project"], f"regions/{params['region']}"),
            )
        )

    @router.post(f"{BASE}/global/operations/{{operation}}/wait")
    async def wait_global_operation(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.get_operation(params["project"], "global", params["operation"])
        )

    @router.get(f"{BASE}/global/operations/{{operation}}")
    async def get_global_operation(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.get_operation(params["project"], "global", params["operation"])
        )

    @router.get(f"{BASE}/global/operations")
    async def list_global_operations(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            _list("compute#operationList", service.list_operations(params["project"], "global"))
        )

    # --- networks -----------------------------------------------------------------------
    @router.post(f"{BASE}/global/networks")
    async def insert_network(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        context.ensure_project(params["project"])
        return json_response(service.insert_network(params["project"], body))

    @router.get(f"{BASE}/global/networks")
    async def list_networks(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(_list("compute#networkList", service.list_networks(params["project"])))

    @router.get(f"{BASE}/global/networks/{{network}}")
    async def get_network(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_network(params["project"], params["network"]))

    @router.delete(f"{BASE}/global/networks/{{network}}")
    async def delete_network(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.delete_network(params["project"], params["network"]))

    # --- subnetworks --------------------------------------------------------------------
    @router.post(f"{BASE}/regions/{{region}}/subnetworks/{{subnetwork}}/expandIpCidrRange")
    async def expand_subnetwork(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(
            service.expand_subnetwork(
                params["project"], params["region"], params["subnetwork"], body
            )
        )

    @router.post(f"{BASE}/regions/{{region}}/subnetworks")
    async def insert_subnetwork(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.insert_subnetwork(params["project"], params["region"], body))

    @router.get(f"{BASE}/regions/{{region}}/subnetworks")
    async def list_subnetworks(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            _list(
                "compute#subnetworkList",
                service.list_subnetworks(params["project"], params["region"]),
            )
        )

    @router.get(f"{BASE}/regions/{{region}}/subnetworks/{{subnetwork}}")
    async def get_subnetwork(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.get_subnetwork(params["project"], params["region"], params["subnetwork"])
        )

    @router.delete(f"{BASE}/regions/{{region}}/subnetworks/{{subnetwork}}")
    async def delete_subnetwork(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.delete_subnetwork(params["project"], params["region"], params["subnetwork"])
        )

    # --- firewalls and routes -----------------------------------------------------------
    @router.post(f"{BASE}/global/firewalls")
    async def insert_firewall(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.insert_firewall(params["project"], body))

    @router.get(f"{BASE}/global/firewalls")
    async def list_firewalls(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            _list("compute#firewallList", service.list_firewalls(params["project"]))
        )

    @router.get(f"{BASE}/global/firewalls/{{firewall}}")
    async def get_firewall(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_firewall(params["project"], params["firewall"]))

    @router.patch(f"{BASE}/global/firewalls/{{firewall}}")
    async def patch_firewall(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.patch_firewall(params["project"], params["firewall"], body))

    @router.delete(f"{BASE}/global/firewalls/{{firewall}}")
    async def delete_firewall(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.delete_firewall(params["project"], params["firewall"]))

    @router.post(f"{BASE}/global/routes")
    async def insert_route(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.insert_route(params["project"], body))

    @router.get(f"{BASE}/global/routes")
    async def list_routes(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(_list("compute#routeList", service.list_routes(params["project"])))

    @router.get(f"{BASE}/global/routes/{{route}}")
    async def get_route(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_route(params["project"], params["route"]))

    @router.delete(f"{BASE}/global/routes/{{route}}")
    async def delete_route(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.delete_route(params["project"], params["route"]))

    # --- addresses ----------------------------------------------------------------------
    @router.post(f"{BASE}/regions/{{region}}/addresses")
    async def insert_address(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.insert_address(params["project"], params["region"], body))

    @router.get(f"{BASE}/regions/{{region}}/addresses")
    async def list_addresses(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            _list(
                "compute#addressList",
                service.list_addresses(params["project"], params["region"]),
            )
        )

    @router.get(f"{BASE}/regions/{{region}}/addresses/{{address}}")
    async def get_address(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.get_address(params["project"], params["region"], params["address"])
        )

    @router.post(f"{BASE}/regions/{{region}}/addresses/{{address}}/setLabels")
    async def set_address_labels(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(
            service.set_address_labels(params["project"], params["region"], params["address"], body)
        )

    @router.delete(f"{BASE}/regions/{{region}}/addresses/{{address}}")
    async def delete_address(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            service.delete_address(params["project"], params["region"], params["address"])
        )

    # --- images, snapshots and templates ------------------------------------------------
    @router.get(f"{BASE}/global/images/family/{{family}}")
    async def get_image_from_family(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_image_from_family(params["project"], params["family"]))

    @router.post(f"{BASE}/global/images")
    async def insert_image(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.insert_image(params["project"], body))

    @router.get(f"{BASE}/global/images")
    async def list_images(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(_list("compute#imageList", service.list_images(params["project"])))

    @router.get(f"{BASE}/global/images/{{image}}")
    async def get_image(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_image(params["project"], params["image"]))

    @router.delete(f"{BASE}/global/images/{{image}}")
    async def delete_image(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.delete_image(params["project"], params["image"]))

    @router.get(f"{BASE}/global/snapshots")
    async def list_snapshots(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            _list("compute#snapshotList", service.list_snapshots(params["project"]))
        )

    @router.get(f"{BASE}/global/snapshots/{{snapshot}}")
    async def get_snapshot(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_snapshot(params["project"], params["snapshot"]))

    @router.delete(f"{BASE}/global/snapshots/{{snapshot}}")
    async def delete_snapshot(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.delete_snapshot(params["project"], params["snapshot"]))

    @router.post(f"{BASE}/global/instanceTemplates")
    async def insert_template(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.insert_template(params["project"], body))

    @router.get(f"{BASE}/global/instanceTemplates")
    async def list_templates(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            _list("compute#instanceTemplateList", service.list_templates(params["project"]))
        )

    @router.get(f"{BASE}/global/instanceTemplates/{{template}}")
    async def get_template(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_template(params["project"], params["template"]))

    @router.delete(f"{BASE}/global/instanceTemplates/{{template}}")
    async def delete_template(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.delete_template(params["project"], params["template"]))

    # --- zones, regions and the project resource ----------------------------------------
    @router.get(f"{BASE}/zones")
    async def list_zones(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(_list("compute#zoneList", service.list_zones(params["project"])))

    @router.get(f"{BASE}/zones/{{zone}}")
    async def get_zone(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_zone(params["project"], params["zone"]))

    @router.get(f"{BASE}/regions")
    async def list_regions(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(_list("compute#regionList", service.list_regions(params["project"])))

    @router.get(f"{BASE}/regions/{{region}}")
    async def get_region(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_region(params["project"], params["region"]))

    @router.post(f"{BASE}/setCommonInstanceMetadata")
    async def set_common_metadata(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.set_common_instance_metadata(params["project"], body))

    @router.get(BASE)
    async def get_project(request: Request, params: dict[str, str]) -> Response:
        del request
        context.ensure_project(params["project"])
        return json_response(service.get_project(params["project"]))

    # Load balancing, Cloud Armor, Cloud NGFW and hybrid connectivity are all Compute Engine
    # resources; they register onto this same router from their own modules.
    compute_lb.register(router, context)
    compute_hybrid.register(router, context)

    return [router]


def _list(kind: str, items: list) -> dict:
    return {"kind": kind, "id": "projects/minis3ns", "items": items}
