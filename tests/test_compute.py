"""Compute Engine v1."""

from __future__ import annotations

import pytest

from minis3ns.domain import machines

from .conftest import PROJECT

ZONE = "u-france-east1-a"
REGION = "u-france-east1"
BASE = f"/compute/v1/projects/{PROJECT}"


@pytest.fixture
def network(client) -> str:
    assert client.post(f"{BASE}/global/networks", json={"name": "vpc-main"}).status_code == 200
    return "vpc-main"


@pytest.fixture
def subnetwork(client, network) -> str:
    response = client.post(
        f"{BASE}/regions/{REGION}/subnetworks",
        json={"name": "sub-main", "network": network, "ipCidrRange": "10.10.0.0/24"},
    )
    assert response.status_code == 200
    return "sub-main"


def _instance_body(name: str = "vm-1", **overrides) -> dict:
    body = {
        "name": name,
        "machineType": f"zones/{ZONE}/machineTypes/c3-standard-4",
        "disks": [
            {
                "boot": True,
                "autoDelete": True,
                "initializeParams": {
                    "sourceImage": "projects/debian-cloud/global/images/family/debian-12",
                    "diskSizeGb": 50,
                },
            }
        ],
        "networkInterfaces": [{"network": "vpc-main", "subnetwork": "sub-main"}],
    }
    body.update(overrides)
    return body


@pytest.fixture
def instance(client, subnetwork) -> str:
    del subnetwork
    assert client.post(f"{BASE}/zones/{ZONE}/instances", json=_instance_body()).status_code == 200
    return "vm-1"


class TestHardwareCatalogue:
    def test_machine_types_are_the_s3ns_ones(self, client):
        items = client.get(f"{BASE}/zones/{ZONE}/machineTypes").json()["items"]
        names = {item["name"] for item in items}
        assert "c3-standard-4" in names
        assert "m3-ultramem-32" in names
        assert "a3-edgegpu-8g-nolssd" in names
        assert {"c4-standard-8", "c4-highmem-288", "a3-highgpu-1g-nolssd"} <= names
        assert not any(name.startswith(("e2-", "n1-", "n2-", "t2a-")) for name in names)

    def test_machine_type_reports_real_cpu_and_memory(self, client):
        body = client.get(f"{BASE}/zones/{ZONE}/machineTypes/c3-standard-4").json()
        assert body["guestCpus"] == 4
        assert body["memoryMb"] == 16384

    def test_the_edge_a3_advertises_its_h100s(self, client):
        body = client.get(f"{BASE}/zones/{ZONE}/machineTypes/a3-edgegpu-8g-nolssd").json()
        assert body["accelerators"] == [
            {"guestAcceleratorType": "nvidia-h100-80gb", "guestAcceleratorCount": 8}
        ]

    def test_hyperdisk_balanced_is_the_only_disk_type(self, client):
        items = client.get(f"{BASE}/zones/{ZONE}/diskTypes").json()["items"]
        assert [item["name"] for item in items] == ["hyperdisk-balanced"]

    def test_h100_is_the_only_accelerator(self, client):
        items = client.get(f"{BASE}/zones/{ZONE}/acceleratorTypes").json()["items"]
        assert [item["name"] for item in items] == ["nvidia-h100-80gb"]

    def test_only_the_three_s3ns_zones_exist(self, client):
        items = client.get(f"{BASE}/zones").json()["items"]
        assert [item["name"] for item in items] == [
            "u-france-east1-a",
            "u-france-east1-b",
            "u-france-east1-c",
        ]

    def test_a_single_region(self, client):
        items = client.get(f"{BASE}/regions").json()["items"]
        assert [item["name"] for item in items] == [REGION]

    def test_public_image_families_are_x86_linux(self, client):
        items = client.get(f"{BASE}/global/images").json()["items"]
        families = {item["family"] for item in items if item.get("family")}
        assert {"debian-12", "ubuntu-2204-lts", "rocky-linux-9", "cos-117-lts"} <= families
        assert all(item["architecture"] == machines.ARCHITECTURE_X86 for item in items)

    def test_get_image_from_family(self, client):
        body = client.get(f"{BASE}/global/images/family/debian-12").json()
        assert body["name"].startswith("debian-12-")

    def test_unknown_image_family(self, client):
        assert client.get(f"{BASE}/global/images/family/nope-42").status_code == 404

    @pytest.mark.parametrize("project", ["s3ns-system:debian-cloud", "debian-cloud"])
    def test_public_family_reads_back_under_the_project_it_was_asked_for(self, client, project):
        body = client.get(f"/compute/v1/projects/{project}/global/images/family/debian-12").json()
        assert body["name"].startswith("debian-12-")
        assert f"/projects/{project}/global/images/" in body["selfLink"]

    def test_public_images_default_to_the_documented_project(self, client):
        body = client.get(f"{BASE}/global/images/family/debian-12").json()
        assert "/projects/s3ns-system:debian-cloud/global/images/" in body["selfLink"]

    @pytest.mark.parametrize("project", ["s3ns-system:debian-cloud", "debian-cloud"])
    def test_disk_from_a_family_keeps_the_image_project_form(self, client, project):
        client.post(
            f"{BASE}/zones/{ZONE}/disks",
            json={
                "name": "boot-1",
                "sourceImage": f"projects/{project}/global/images/family/debian-12",
            },
        )
        disk = client.get(f"{BASE}/zones/{ZONE}/disks/boot-1").json()
        assert f"/projects/{project}/global/images/debian-12-" in disk["sourceImage"]


class TestNetworks:
    def test_create_and_get(self, client, network):
        body = client.get(f"{BASE}/global/networks/{network}").json()
        assert body["autoCreateSubnetworks"] is False
        assert body["selfLink"].endswith(f"/global/networks/{network}")

    def test_insert_returns_a_completed_global_operation(self, client):
        body = client.post(f"{BASE}/global/networks", json={"name": "vpc-op"}).json()
        assert body["status"] == "DONE"
        assert body["progress"] == 100
        assert body["operationType"] == "insert"
        assert "zone" not in body and "region" not in body

    def test_duplicate_conflicts(self, client, network):
        assert client.post(f"{BASE}/global/networks", json={"name": network}).status_code == 409

    def test_name_is_required(self, client):
        assert client.post(f"{BASE}/global/networks", json={}).status_code == 400

    def test_invalid_name(self, client):
        assert client.post(f"{BASE}/global/networks", json={"name": "Bad_Name"}).status_code == 400

    def test_single_character_names_are_legal(self, client):
        assert client.post(f"{BASE}/global/networks", json={"name": "a"}).status_code == 200

    def test_network_lists_its_subnetworks(self, client, subnetwork):
        body = client.get(f"{BASE}/global/networks/vpc-main").json()
        assert len(body["subnetworks"]) == 1
        assert body["subnetworks"][0].endswith(f"/subnetworks/{subnetwork}")

    def test_subnetwork_keeps_its_flow_logs(self, client, network):
        client.post(
            f"{BASE}/regions/{REGION}/subnetworks",
            json={
                "name": "sub-logged",
                "network": network,
                "ipCidrRange": "10.11.0.0/24",
                "logConfig": {"aggregationInterval": "INTERVAL_10_MIN", "flowSampling": 1.0},
            },
        )
        body = client.get(f"{BASE}/regions/{REGION}/subnetworks/sub-logged").json()
        assert body["logConfig"]["aggregationInterval"] == "INTERVAL_10_MIN"
        assert body["logConfig"]["flowSampling"] == 1.0
        # Defaulted rather than omitted: an omission reads back as a change to apply.
        assert body["logConfig"]["metadata"] == "INCLUDE_ALL_METADATA"
        assert body["logConfig"]["filterExpr"] == "true"

    def test_subnetwork_without_flow_logs_omits_the_block(self, client, subnetwork):
        body = client.get(f"{BASE}/regions/{REGION}/subnetworks/{subnetwork}").json()
        assert "logConfig" not in body

    def test_proxy_only_subnetwork_keeps_its_role(self, client, network):
        """A regional load balancer needs one of these, and the role says which is live."""
        client.post(
            f"{BASE}/regions/{REGION}/subnetworks",
            json={
                "name": "sub-proxy",
                "network": network,
                "ipCidrRange": "10.12.0.0/24",
                "purpose": "REGIONAL_MANAGED_PROXY",
                "role": "ACTIVE",
            },
        )
        body = client.get(f"{BASE}/regions/{REGION}/subnetworks/sub-proxy").json()
        assert body["purpose"] == "REGIONAL_MANAGED_PROXY"
        assert body["role"] == "ACTIVE"

    def test_delete_refuses_while_a_subnetwork_exists(self, client, subnetwork):
        del subnetwork
        response = client.delete(f"{BASE}/global/networks/vpc-main")
        assert response.status_code == 400
        assert "already being used by a subnetwork" in response.json()["error"]["message"]

    def test_delete_empty_network(self, client, network):
        assert client.delete(f"{BASE}/global/networks/{network}").status_code == 200
        assert client.get(f"{BASE}/global/networks/{network}").status_code == 404


class TestSubnetworks:
    def test_create_computes_a_gateway_address(self, client, subnetwork):
        body = client.get(f"{BASE}/regions/{REGION}/subnetworks/{subnetwork}").json()
        assert body["ipCidrRange"] == "10.10.0.0/24"
        assert body["gatewayAddress"] == "10.10.0.1"

    def test_insert_returns_a_regional_operation(self, client, network):
        body = client.post(
            f"{BASE}/regions/{REGION}/subnetworks",
            json={"name": "sub-op", "network": network, "ipCidrRange": "10.11.0.0/24"},
        ).json()
        assert body["status"] == "DONE"
        assert body["region"].endswith(f"/regions/{REGION}")

    def test_expand_ip_range(self, client, subnetwork):
        client.post(
            f"{BASE}/regions/{REGION}/subnetworks/{subnetwork}/expandIpCidrRange",
            json={"ipCidrRange": "10.10.0.0/20"},
        )
        body = client.get(f"{BASE}/regions/{REGION}/subnetworks/{subnetwork}").json()
        assert body["ipCidrRange"] == "10.10.0.0/20"

    def test_delete(self, client, subnetwork):
        assert client.delete(f"{BASE}/regions/{REGION}/subnetworks/{subnetwork}").status_code == 200
        assert client.get(f"{BASE}/regions/{REGION}/subnetworks/{subnetwork}").status_code == 404


class TestInstances:
    def test_create_allocates_an_ip_inside_the_subnet(self, client, instance):
        import ipaddress

        body = client.get(f"{BASE}/zones/{ZONE}/instances/{instance}").json()
        address = ipaddress.ip_address(body["networkInterfaces"][0]["networkIP"])
        assert address in ipaddress.ip_network("10.10.0.0/24")
        assert body["status"] == "RUNNING"

    def test_external_ip_only_when_an_access_config_is_requested(self, client, subnetwork):
        del subnetwork
        client.post(f"{BASE}/zones/{ZONE}/instances", json=_instance_body("vm-private"))
        private = client.get(f"{BASE}/zones/{ZONE}/instances/vm-private").json()
        assert "accessConfigs" not in private["networkInterfaces"][0]

        client.post(
            f"{BASE}/zones/{ZONE}/instances",
            json=_instance_body(
                "vm-public",
                networkInterfaces=[
                    {
                        "network": "vpc-main",
                        "subnetwork": "sub-main",
                        "accessConfigs": [{"type": "ONE_TO_ONE_NAT"}],
                    }
                ],
            ),
        )
        public = client.get(f"{BASE}/zones/{ZONE}/instances/vm-public").json()
        assert public["networkInterfaces"][0]["accessConfigs"][0]["natIP"]

    def test_boot_disk_becomes_a_real_disk_resource(self, client, instance):
        """Terraform reads disks.list after creating a VM; the two views must agree."""
        disk = client.get(f"{BASE}/zones/{ZONE}/disks/{instance}").json()
        assert disk["sizeGb"] == "50"
        assert disk["type"].endswith("/diskTypes/hyperdisk-balanced")
        assert any(user.endswith(f"/instances/{instance}") for user in disk["users"])

    def test_shielded_vm_defaults_are_present(self, client, instance):
        body = client.get(f"{BASE}/zones/{ZONE}/instances/{instance}").json()
        assert body["shieldedInstanceConfig"]["enableVtpm"] is True
        assert body["shieldedInstanceConfig"]["enableIntegrityMonitoring"] is True

    def test_machine_type_is_required(self, client, subnetwork):
        del subnetwork
        body = _instance_body("vm-no-type")
        del body["machineType"]
        assert client.post(f"{BASE}/zones/{ZONE}/instances", json=body).status_code == 400

    def test_duplicate_conflicts(self, client, instance):
        assert (
            client.post(f"{BASE}/zones/{ZONE}/instances", json=_instance_body(instance)).status_code
            == 409
        )

    def test_stop_then_start(self, client, instance):
        client.post(f"{BASE}/zones/{ZONE}/instances/{instance}/stop")
        assert (
            client.get(f"{BASE}/zones/{ZONE}/instances/{instance}").json()["status"] == "TERMINATED"
        )
        client.post(f"{BASE}/zones/{ZONE}/instances/{instance}/start")
        assert client.get(f"{BASE}/zones/{ZONE}/instances/{instance}").json()["status"] == "RUNNING"

    def test_set_machine_type_requires_a_stopped_instance(self, client, instance):
        response = client.post(
            f"{BASE}/zones/{ZONE}/instances/{instance}/setMachineType",
            json={"machineType": "c3-standard-8"},
        )
        assert response.status_code == 400
        assert "must be stopped" in response.json()["error"]["message"]

    def test_set_machine_type_when_stopped(self, client, instance):
        client.post(f"{BASE}/zones/{ZONE}/instances/{instance}/stop")
        client.post(
            f"{BASE}/zones/{ZONE}/instances/{instance}/setMachineType",
            json={"machineType": "c3-standard-8"},
        )
        body = client.get(f"{BASE}/zones/{ZONE}/instances/{instance}").json()
        assert body["machineType"].endswith("/machineTypes/c3-standard-8")

    def test_set_labels_and_metadata(self, client, instance):
        client.post(
            f"{BASE}/zones/{ZONE}/instances/{instance}/setLabels", json={"labels": {"env": "dev"}}
        )
        client.post(
            f"{BASE}/zones/{ZONE}/instances/{instance}/setMetadata",
            json={"items": [{"key": "startup-script", "value": "#!/bin/sh"}]},
        )
        body = client.get(f"{BASE}/zones/{ZONE}/instances/{instance}").json()
        assert body["labels"] == {"env": "dev"}
        assert body["metadata"]["items"][0]["key"] == "startup-script"

    def test_attach_and_detach_a_disk(self, client, instance):
        client.post(f"{BASE}/zones/{ZONE}/disks", json={"name": "data-1", "sizeGb": 200})
        client.post(
            f"{BASE}/zones/{ZONE}/instances/{instance}/attachDisk",
            json={"source": "data-1", "deviceName": "data-1"},
        )
        body = client.get(f"{BASE}/zones/{ZONE}/instances/{instance}").json()
        assert any(disk["deviceName"] == "data-1" for disk in body["disks"])
        assert client.get(f"{BASE}/zones/{ZONE}/disks/data-1").json()["users"]

        client.post(f"{BASE}/zones/{ZONE}/instances/{instance}/detachDisk?deviceName=data-1")
        body = client.get(f"{BASE}/zones/{ZONE}/instances/{instance}").json()
        assert not any(disk["deviceName"] == "data-1" for disk in body["disks"])
        assert client.get(f"{BASE}/zones/{ZONE}/disks/data-1").json()["users"] == []

    def test_detach_an_unattached_device(self, client, instance):
        response = client.post(
            f"{BASE}/zones/{ZONE}/instances/{instance}/detachDisk?deviceName=absent"
        )
        assert response.status_code == 404

    def test_delete_removes_auto_delete_disks(self, client, instance):
        client.delete(f"{BASE}/zones/{ZONE}/instances/{instance}")
        assert client.get(f"{BASE}/zones/{ZONE}/instances/{instance}").status_code == 404
        assert client.get(f"{BASE}/zones/{ZONE}/disks/{instance}").status_code == 404

    def test_delete_keeps_disks_marked_no_auto_delete(self, client, subnetwork):
        del subnetwork
        client.post(f"{BASE}/zones/{ZONE}/disks", json={"name": "keep-me", "sizeGb": 10})
        body = _instance_body("vm-keep")
        body["disks"].append({"source": "keep-me", "autoDelete": False, "deviceName": "keep-me"})
        client.post(f"{BASE}/zones/{ZONE}/instances", json=body)
        client.delete(f"{BASE}/zones/{ZONE}/instances/vm-keep")
        assert client.get(f"{BASE}/zones/{ZONE}/disks/keep-me").status_code == 200

    def test_aggregated_list_covers_every_zone(self, client, instance):
        del instance
        items = client.get(f"{BASE}/aggregated/instances").json()["items"]
        assert set(items) == {
            f"zones/{zone}" for zone in ("u-france-east1-a", "u-france-east1-b", "u-france-east1-c")
        }
        assert len(items[f"zones/{ZONE}"]["instances"]) == 1
        assert "warning" in items["zones/u-france-east1-b"]


class TestDisks:
    def test_create_defaults_to_hyperdisk(self, client):
        client.post(f"{BASE}/zones/{ZONE}/disks", json={"name": "d1"})
        body = client.get(f"{BASE}/zones/{ZONE}/disks/d1").json()
        assert body["type"].endswith("/diskTypes/hyperdisk-balanced")
        assert body["sizeGb"] == "100"

    def test_resize_grows_only(self, client):
        client.post(f"{BASE}/zones/{ZONE}/disks", json={"name": "d1", "sizeGb": 100})
        assert (
            client.post(f"{BASE}/zones/{ZONE}/disks/d1/resize", json={"sizeGb": 200}).status_code
            == 200
        )
        assert client.get(f"{BASE}/zones/{ZONE}/disks/d1").json()["sizeGb"] == "200"

        shrink = client.post(f"{BASE}/zones/{ZONE}/disks/d1/resize", json={"sizeGb": 50})
        assert shrink.status_code == 400
        assert "smaller than the current size" in shrink.json()["error"]["message"]

    def test_delete_refuses_a_disk_in_use(self, client, instance):
        response = client.delete(f"{BASE}/zones/{ZONE}/disks/{instance}")
        assert response.status_code == 400
        assert "already being used" in response.json()["error"]["message"]

    def test_create_snapshot(self, client):
        client.post(f"{BASE}/zones/{ZONE}/disks", json={"name": "d1", "sizeGb": 40})
        client.post(f"{BASE}/zones/{ZONE}/disks/d1/createSnapshot", json={"name": "snap-1"})
        body = client.get(f"{BASE}/global/snapshots/snap-1").json()
        assert body["diskSizeGb"] == "40"
        assert body["status"] == "READY"
        assert client.delete(f"{BASE}/global/snapshots/snap-1").status_code == 200


class TestFirewallsRoutesAddresses:
    def test_firewall_lifecycle(self, client, network):
        client.post(
            f"{BASE}/global/firewalls",
            json={
                "name": "allow-ssh",
                "network": network,
                "allowed": [{"IPProtocol": "tcp", "ports": ["22"]}],
            },
        )
        body = client.get(f"{BASE}/global/firewalls/allow-ssh").json()
        assert body["direction"] == "INGRESS"
        assert body["priority"] == 1000

        client.patch(f"{BASE}/global/firewalls/allow-ssh", json={"priority": 100})
        assert client.get(f"{BASE}/global/firewalls/allow-ssh").json()["priority"] == 100
        assert client.delete(f"{BASE}/global/firewalls/allow-ssh").status_code == 200

    def test_firewall_needs_an_existing_network(self, client):
        response = client.post(
            f"{BASE}/global/firewalls", json={"name": "fw", "network": "absent-vpc"}
        )
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["rule"] == "default-network"

    def test_route_lifecycle(self, client, network):
        client.post(
            f"{BASE}/global/routes",
            json={"name": "to-internet", "network": network, "destRange": "0.0.0.0/0"},
        )
        assert client.get(f"{BASE}/global/routes/to-internet").json()["destRange"] == "0.0.0.0/0"
        assert len(client.get(f"{BASE}/global/routes").json()["items"]) == 1
        assert client.delete(f"{BASE}/global/routes/to-internet").status_code == 200

    def test_address_allocation(self, client):
        client.post(f"{BASE}/regions/{REGION}/addresses", json={"name": "ip-1"})
        body = client.get(f"{BASE}/regions/{REGION}/addresses/ip-1").json()
        assert body["status"] == "RESERVED"
        assert body["addressType"] == "EXTERNAL"
        assert body["address"].count(".") == 3
        assert client.delete(f"{BASE}/regions/{REGION}/addresses/ip-1").status_code == 200

    def test_boot_disk_records_the_image_a_family_resolved_to(self, client, instance):
        """Compute Engine answers with the image, not the family, and the provider compares
        against exactly that — the family path forces a replacement on every plan."""
        disk = client.get(f"{BASE}/zones/{ZONE}/disks/{instance}").json()
        assert "/family/" not in disk["sourceImage"]
        assert disk["sourceImage"].endswith(f"/images/{machines.IMAGE_FAMILIES[0].name}")

    def test_address_labels_can_be_set(self, client):
        """The Terraform provider labels every address it creates, in a call of its own."""
        client.post(f"{BASE}/regions/{REGION}/addresses", json={"name": "ip-2"})
        before = client.get(f"{BASE}/regions/{REGION}/addresses/ip-2").json()

        response = client.post(
            f"{BASE}/regions/{REGION}/addresses/ip-2/setLabels",
            json={"labels": {"tier": "web"}, "labelFingerprint": before["labelFingerprint"]},
        )
        assert response.status_code == 200

        after = client.get(f"{BASE}/regions/{REGION}/addresses/ip-2").json()
        assert after["labels"] == {"tier": "web"}
        assert after["labelFingerprint"] != before["labelFingerprint"]


class TestTemplatesAndGroups:
    @pytest.fixture
    def template(self, client) -> str:
        response = client.post(
            f"{BASE}/global/instanceTemplates",
            json={
                "name": "tpl-1",
                "properties": {
                    "machineType": "c3-standard-4",
                    "disks": [{"initializeParams": {"diskType": "hyperdisk-balanced"}}],
                },
            },
        )
        assert response.status_code == 200
        return "tpl-1"

    def test_template_lifecycle(self, client, template):
        body = client.get(f"{BASE}/global/instanceTemplates/{template}").json()
        assert body["properties"]["machineType"] == "c3-standard-4"
        assert client.delete(f"{BASE}/global/instanceTemplates/{template}").status_code == 200

    def test_template_is_addressable_by_numeric_id(self, client, template):
        """The provider reads back the id the insert returned, never the name it sent."""
        template_id = client.get(f"{BASE}/global/instanceTemplates/{template}").json()["id"]
        by_id = client.get(f"{BASE}/global/instanceTemplates/{template_id}")
        assert by_id.status_code == 200
        assert by_id.json()["name"] == template

    def test_template_delete_by_numeric_id_really_deletes(self, client, template):
        """A delete that answered 200 and left the template behind blocked the next apply."""
        template_id = client.get(f"{BASE}/global/instanceTemplates/{template}").json()["id"]
        assert client.delete(f"{BASE}/global/instanceTemplates/{template_id}").status_code == 200
        assert client.get(f"{BASE}/global/instanceTemplates/{template}").status_code == 404

    def test_template_machine_type_is_checked(self, client):
        response = client.post(
            f"{BASE}/global/instanceTemplates",
            json={"name": "tpl-bad", "properties": {"machineType": "e2-medium"}},
        )
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["rule"] == "machine-type"

    def test_template_disk_type_is_checked(self, client):
        response = client.post(
            f"{BASE}/global/instanceTemplates",
            json={
                "name": "tpl-bad",
                "properties": {
                    "machineType": "c3-standard-4",
                    "disks": [{"initializeParams": {"diskType": "pd-ssd"}}],
                },
            },
        )
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["rule"] == "disk-type"

    def test_instance_group_manager_lifecycle(self, client, template):
        client.post(
            f"{BASE}/zones/{ZONE}/instanceGroupManagers",
            json={"name": "mig-1", "instanceTemplate": template, "targetSize": 2},
        )
        body = client.get(f"{BASE}/zones/{ZONE}/instanceGroupManagers/mig-1").json()
        assert body["targetSize"] == 2

        client.post(f"{BASE}/zones/{ZONE}/instanceGroupManagers/mig-1/resize?size=5")
        assert (
            client.get(f"{BASE}/zones/{ZONE}/instanceGroupManagers/mig-1").json()["targetSize"] == 5
        )
        assert client.delete(f"{BASE}/zones/{ZONE}/instanceGroupManagers/mig-1").status_code == 200

    def test_unmanaged_group_collects_instances(self, client, instance, network):
        client.post(
            f"{BASE}/zones/{ZONE}/instanceGroups", json={"name": "ig-1", "network": network}
        )
        response = client.post(
            f"{BASE}/zones/{ZONE}/instanceGroups/ig-1/addInstances",
            json={"instances": [{"instance": instance}]},
        )
        assert response.status_code == 200

        body = client.get(f"{BASE}/zones/{ZONE}/instanceGroups/ig-1").json()
        assert body["size"] == 1
        assert body["members"][0].endswith(f"/instances/{instance}")

        client.post(
            f"{BASE}/zones/{ZONE}/instanceGroups/ig-1/removeInstances",
            json={"instances": [{"instance": instance}]},
        )
        assert client.get(f"{BASE}/zones/{ZONE}/instanceGroups/ig-1").json()["size"] == 0
        assert client.delete(f"{BASE}/zones/{ZONE}/instanceGroups/ig-1").status_code == 200

    def test_unmanaged_group_named_ports(self, client, network):
        client.post(
            f"{BASE}/zones/{ZONE}/instanceGroups", json={"name": "ig-2", "network": network}
        )
        client.post(
            f"{BASE}/zones/{ZONE}/instanceGroups/ig-2/setNamedPorts",
            json={"namedPorts": [{"name": "http", "port": 8080}]},
        )
        body = client.get(f"{BASE}/zones/{ZONE}/instanceGroups/ig-2").json()
        assert body["namedPorts"] == [{"name": "http", "port": 8080}]

    def test_manager_and_its_group_are_two_resources(self, client, template):
        """They share a name; on Compute Engine they still have ids of their own."""
        client.post(
            f"{BASE}/zones/{ZONE}/instanceGroupManagers",
            json={"name": "mig-ids", "instanceTemplate": template, "targetSize": 1},
        )
        manager = client.get(f"{BASE}/zones/{ZONE}/instanceGroupManagers/mig-ids").json()
        group = client.get(f"{BASE}/zones/{ZONE}/instanceGroups/mig-ids").json()
        assert manager["id"] != group["id"]

    def test_manager_refuses_to_take_over_an_unmanaged_group(self, client, template, network):
        """The manager creates a group under its own name, so it must not adopt one silently
        — deleting the manager would then delete a group it never owned."""
        client.post(
            f"{BASE}/zones/{ZONE}/instanceGroups", json={"name": "shared", "network": network}
        )
        response = client.post(
            f"{BASE}/zones/{ZONE}/instanceGroupManagers",
            json={"name": "shared", "instanceTemplate": template, "targetSize": 1},
        )
        assert response.status_code == 409
        assert client.get(f"{BASE}/zones/{ZONE}/instanceGroups/shared").status_code == 200

    def test_manager_owns_an_instance_group_of_its_own(self, client, template):
        """The link the manager advertises has to resolve, or a backend points at nothing."""
        client.post(
            f"{BASE}/zones/{ZONE}/instanceGroupManagers",
            json={"name": "mig-owned", "instanceTemplate": template, "targetSize": 3},
        )
        group = client.get(f"{BASE}/zones/{ZONE}/instanceGroups/mig-owned")
        assert group.status_code == 200
        assert group.json()["size"] == 3

        client.delete(f"{BASE}/zones/{ZONE}/instanceGroupManagers/mig-owned")
        assert client.get(f"{BASE}/zones/{ZONE}/instanceGroups/mig-owned").status_code == 404

    def test_manager_exposes_the_instance_group_a_backend_points_at(self, client, template):
        client.post(
            f"{BASE}/zones/{ZONE}/instanceGroupManagers",
            json={"name": "mig-2", "instanceTemplate": template, "targetSize": 3},
        )
        body = client.get(f"{BASE}/zones/{ZONE}/instanceGroupManagers/mig-2").json()
        assert body["instanceGroup"].endswith(f"zones/{ZONE}/instanceGroups/mig-2")

    def test_manager_accepts_versions_instead_of_a_template(self, client, template):
        """Terraform sends ``versions``; gcloud sends ``instanceTemplate``. Both are valid."""
        response = client.post(
            f"{BASE}/zones/{ZONE}/instanceGroupManagers",
            json={
                "name": "mig-3",
                "versions": [{"instanceTemplate": template}],
                "targetSize": 3,
            },
        )
        assert response.status_code == 200

        body = client.get(f"{BASE}/zones/{ZONE}/instanceGroupManagers/mig-3").json()
        assert body["instanceTemplate"].endswith(f"global/instanceTemplates/{template}")
        assert body["versions"][0]["instanceTemplate"] == body["instanceTemplate"]

    def test_manager_requires_a_template_or_a_version(self, client):
        response = client.post(
            f"{BASE}/zones/{ZONE}/instanceGroupManagers", json={"name": "mig-empty"}
        )
        assert response.status_code == 400

    def test_manager_requires_an_existing_template(self, client):
        response = client.post(
            f"{BASE}/zones/{ZONE}/instanceGroupManagers",
            json={"name": "mig-x", "instanceTemplate": "absent"},
        )
        assert response.status_code == 404


class TestOperations:
    """Terraform polls these until DONE; a wrong shape hangs the provider rather than failing."""

    def test_zonal_operation_is_retrievable_and_scoped(self, client, subnetwork):
        del subnetwork
        operation = client.post(f"{BASE}/zones/{ZONE}/instances", json=_instance_body()).json()
        assert operation["zone"].endswith(f"/zones/{ZONE}")

        fetched = client.get(f"{BASE}/zones/{ZONE}/operations/{operation['name']}").json()
        assert fetched["status"] == "DONE"
        assert fetched["progress"] == 100
        assert fetched["targetLink"].endswith("/instances/vm-1")

    def test_wait_returns_the_completed_operation(self, client, network):
        del network
        operation = client.post(f"{BASE}/global/networks", json={"name": "vpc-2"}).json()
        waited = client.post(f"{BASE}/global/operations/{operation['name']}/wait").json()
        assert waited["status"] == "DONE"

    def test_regional_operation_carries_its_region(self, client, network):
        operation = client.post(
            f"{BASE}/regions/{REGION}/subnetworks",
            json={"name": "sub-2", "network": network, "ipCidrRange": "10.12.0.0/24"},
        ).json()
        fetched = client.get(f"{BASE}/regions/{REGION}/operations/{operation['name']}").json()
        assert fetched["region"].endswith(f"/regions/{REGION}")

    def test_unknown_operation(self, client):
        assert client.get(f"{BASE}/global/operations/absent").status_code == 404

    def test_operations_can_be_listed_and_deleted(self, client, network):
        del network
        operations = client.get(f"{BASE}/global/operations").json()["items"]
        assert operations
        assert client.delete(f"{BASE}/zones/{ZONE}/operations/absent").status_code == 404


class TestProjectResource:
    def test_get_project_reports_the_s3ns_service_account(self, client):
        body = client.get(BASE).json()
        assert body["defaultServiceAccount"].endswith("s3ns.iam.gserviceaccount.com")

    def test_common_instance_metadata_round_trip(self, client):
        client.post(
            f"{BASE}/setCommonInstanceMetadata",
            json={"items": [{"key": "ssh-keys", "value": "eric:ssh-rsa AAA"}]},
        )
        body = client.get(BASE).json()
        assert body["commonInstanceMetadata"]["items"][0]["key"] == "ssh-keys"


class TestReviewRegressions:
    """Each of these reproduces a defect found in the phase-2 review."""

    def test_internal_ips_are_unique_within_a_subnet(self, client, subnetwork):
        """A weak hash gave two instances in the same /24 the same address."""
        del subnetwork
        names = ["web-1", "web-2", "web-3", "app-1", "app-2", "db-1", "db-2", "api-1"]
        for name in names:
            client.post(f"{BASE}/zones/{ZONE}/instances", json=_instance_body(name))
        addresses = [
            client.get(f"{BASE}/zones/{ZONE}/instances/{name}").json()["networkInterfaces"][0][
                "networkIP"
            ]
            for name in names
        ]
        assert len(set(addresses)) == len(names)

    def test_detach_releases_only_the_detaching_instance(self, client, subnetwork):
        """Clearing the whole users list let a shared disk be deleted while still in use."""
        del subnetwork
        client.post(f"{BASE}/zones/{ZONE}/disks", json={"name": "shared", "sizeGb": 10})
        for name in ("vm-a", "vm-b"):
            client.post(f"{BASE}/zones/{ZONE}/instances", json=_instance_body(name))
            client.post(
                f"{BASE}/zones/{ZONE}/instances/{name}/attachDisk",
                json={"source": "shared", "deviceName": "shared"},
            )
        assert len(client.get(f"{BASE}/zones/{ZONE}/disks/shared").json()["users"]) == 2

        client.post(f"{BASE}/zones/{ZONE}/instances/vm-a/detachDisk?deviceName=shared")
        remaining = client.get(f"{BASE}/zones/{ZONE}/disks/shared").json()["users"]
        assert len(remaining) == 1 and remaining[0].endswith("/instances/vm-b")
        assert client.delete(f"{BASE}/zones/{ZONE}/disks/shared").status_code == 400

    def test_deleting_one_instance_keeps_a_disk_another_still_uses(self, client, subnetwork):
        del subnetwork
        client.post(f"{BASE}/zones/{ZONE}/disks", json={"name": "shared", "sizeGb": 10})
        for name in ("vm-a", "vm-b"):
            client.post(f"{BASE}/zones/{ZONE}/instances", json=_instance_body(name))
            client.post(
                f"{BASE}/zones/{ZONE}/instances/{name}/attachDisk",
                json={"source": "shared", "deviceName": "shared", "autoDelete": True},
            )
        client.delete(f"{BASE}/zones/{ZONE}/instances/vm-a")
        assert client.get(f"{BASE}/zones/{ZONE}/disks/shared").status_code == 200

    def test_attached_disk_indices_stay_unique_after_a_detach(self, client, instance):
        for name in ("d1", "d2", "d3"):
            client.post(f"{BASE}/zones/{ZONE}/disks", json={"name": name, "sizeGb": 10})
            client.post(
                f"{BASE}/zones/{ZONE}/instances/{instance}/attachDisk",
                json={"source": name, "deviceName": name},
            )
        client.post(f"{BASE}/zones/{ZONE}/instances/{instance}/detachDisk?deviceName=d2")
        client.post(f"{BASE}/zones/{ZONE}/disks", json={"name": "d4", "sizeGb": 10})
        client.post(
            f"{BASE}/zones/{ZONE}/instances/{instance}/attachDisk",
            json={"source": "d4", "deviceName": "d4"},
        )
        disks = client.get(f"{BASE}/zones/{ZONE}/instances/{instance}").json()["disks"]
        indices = [disk["index"] for disk in disks]
        assert len(indices) == len(set(indices))

    def test_resizing_a_disk_updates_the_instance_view(self, client, instance):
        client.post(f"{BASE}/zones/{ZONE}/disks/{instance}/resize", json={"sizeGb": 500})
        attached = client.get(f"{BASE}/zones/{ZONE}/instances/{instance}").json()["disks"][0]
        assert attached["diskSizeGb"] == "500"

    def test_a_failed_insert_leaves_no_orphan_disk(self, client, subnetwork):
        """Orphans made an identical Terraform retry fail with 409 forever."""
        del subnetwork
        body = _instance_body("vm-x")
        body["disks"].append({"source": "missing-disk"})
        assert client.post(f"{BASE}/zones/{ZONE}/instances", json=body).status_code == 404
        assert client.get(f"{BASE}/zones/{ZONE}/disks/vm-x").status_code == 404

        del body["disks"][1]
        assert client.post(f"{BASE}/zones/{ZONE}/instances", json=body).status_code == 200

    def test_a_region_is_not_accepted_as_a_zone(self, client, subnetwork):
        del subnetwork
        response = client.post(f"{BASE}/zones/{REGION}/instances", json=_instance_body("vm-r"))
        assert response.status_code == 400
        assert "is a region, not a zone" in response.json()["error"]["message"]

    def test_a_zone_is_not_accepted_as_a_region(self, client, network):
        response = client.post(
            f"{BASE}/regions/{ZONE}/subnetworks",
            json={"name": "s", "network": network, "ipCidrRange": "10.1.0.0/24"},
        )
        assert response.status_code == 400
        assert "is not a region" in response.json()["error"]["message"]

    @pytest.mark.parametrize("cidr", ["not-a-cidr", "10.0.0.0/33"])
    def test_a_malformed_cidr_is_a_client_error(self, client, network, cidr):
        response = client.post(
            f"{BASE}/regions/{REGION}/subnetworks",
            json={"name": "bad", "network": network, "ipCidrRange": cidr},
        )
        assert response.status_code == 400
        assert response.json()["error"]["status"] == "INVALID_ARGUMENT"

    def test_expand_cannot_poison_a_subnetwork(self, client, subnetwork):
        response = client.post(
            f"{BASE}/regions/{REGION}/subnetworks/{subnetwork}/expandIpCidrRange",
            json={"ipCidrRange": "garbage"},
        )
        assert response.status_code == 400
        assert (
            client.post(f"{BASE}/zones/{ZONE}/instances", json=_instance_body("vm-ok")).status_code
            == 200
        )

    def test_disk_names_cannot_escape_the_project(self, client, subnetwork):
        """An unvalidated initializeParams.diskName went straight into the selfLink."""
        del subnetwork
        body = _instance_body("vm-esc")
        body["disks"][0]["initializeParams"]["diskName"] = "../../../s3ns:victim/disks/stolen"
        response = client.post(f"{BASE}/zones/{ZONE}/instances", json=body)
        assert response.status_code == 400
        assert response.json()["error"]["status"] == "INVALID_ARGUMENT"

    @pytest.mark.parametrize(
        "payload",
        [
            {"name": 123, "machineType": "c3-standard-4"},
            {"name": "vm-t", "machineType": 4},
            {"name": "vm-t", "machineType": "c3-standard-4", "scheduling": "SPOT"},
            {"name": "vm-t", "machineType": "c3-standard-4", "disks": ["boot"]},
            {"name": "vm-t", "machineType": "c3-standard-4", "networkInterfaces": ["nic0"]},
            {"name": "vm-t", "machineType": "c3-standard-4", "guestAccelerators": ["h100"]},
        ],
    )
    def test_wrong_types_are_client_errors_not_crashes(self, client, subnetwork, payload):
        del subnetwork
        response = client.post(f"{BASE}/zones/{ZONE}/instances", json=payload)
        assert response.status_code == 400, response.text

    def test_disk_size_bounds_are_enforced(self, client):
        for size in (1, 999999):
            response = client.post(f"{BASE}/zones/{ZONE}/disks", json={"name": "d", "sizeGb": size})
            assert response.status_code == 400
            assert "valid sizes are" in response.json()["error"]["message"]

    def test_public_images_cannot_be_deleted(self, client):
        response = client.delete(f"{BASE}/global/images/debian-12-bookworm-v20260701")
        assert response.status_code == 400
        assert client.get(f"{BASE}/global/images/family/debian-12").status_code == 200

    def test_custom_image_lifecycle(self, client):
        client.post(f"{BASE}/global/images", json={"name": "app-v1", "family": "app"})
        assert client.get(f"{BASE}/global/images/app-v1").json()["status"] == "READY"
        assert client.get(f"{BASE}/global/images/family/app").json()["name"] == "app-v1"
        assert client.delete(f"{BASE}/global/images/app-v1").status_code == 200
        assert client.get(f"{BASE}/global/images/app-v1").status_code == 404

    def test_arm_images_are_refused(self, client):
        response = client.post(
            f"{BASE}/global/images", json={"name": "arm-v1", "architecture": "ARM64"}
        )
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["rule"] == "architecture"


class TestTemplateParity:
    """Templates are VM specifications, so they get the VM rules — they used to skip three."""

    @pytest.fixture
    def vpc(self, client):
        client.post(f"{BASE}/global/networks", json={"name": "vpc-main"})
        return "vpc-main"

    def _template(self, **properties):
        base = {"machineType": "c3-standard-4"}
        base.update(properties)
        return {"name": "tpl-x", "properties": base}

    def test_confidential_compute_is_refused(self, client):
        response = client.post(
            f"{BASE}/global/instanceTemplates",
            json=self._template(confidentialInstanceConfig={"enableConfidentialCompute": True}),
        )
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["rule"] == "confidential"

    def test_an_unavailable_accelerator_is_refused(self, client):
        response = client.post(
            f"{BASE}/global/instanceTemplates",
            json=self._template(guestAccelerators=[{"acceleratorType": "nvidia-tesla-t4"}]),
        )
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["rule"] == "accelerator"

    def test_a_missing_network_is_refused(self, client):
        response = client.post(
            f"{BASE}/global/instanceTemplates",
            json=self._template(networkInterfaces=[{"network": "does-not-exist"}]),
        )
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["rule"] == "default-network"

    def test_a_valid_template_still_passes(self, client, vpc):
        response = client.post(
            f"{BASE}/global/instanceTemplates",
            json=self._template(networkInterfaces=[{"network": vpc}]),
        )
        assert response.status_code == 200
