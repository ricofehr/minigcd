"""``apply_update_mask``: the ``PATCH ?updateMask=`` semantics the newer APIs share."""

from __future__ import annotations

from minis3ns.application.payload import apply_update_mask

RESOURCE = {
    "labels": {"env": "prod"},
    "config": {"softwareConfig": {"imageVersion": "v1"}, "environmentSize": "LARGE"},
}


def test_without_a_mask_every_body_field_replaces_its_namesake():
    patched = apply_update_mask(RESOURCE, {"labels": {"env": "qa"}}, "")
    assert patched == {**RESOURCE, "labels": {"env": "qa"}}


def test_a_nested_path_replaces_only_that_value():
    body = {"config": {"softwareConfig": {"imageVersion": "v2"}}}
    patched = apply_update_mask(RESOURCE, body, "config.softwareConfig.imageVersion")
    assert patched["config"] == {
        "softwareConfig": {"imageVersion": "v2"},
        "environmentSize": "LARGE",
    }


def test_snake_case_paths_are_accepted():
    body = {"config": {"softwareConfig": {"imageVersion": "v2"}}}
    patched = apply_update_mask(RESOURCE, body, "config.software_config.image_version")
    assert patched["config"]["softwareConfig"] == {"imageVersion": "v2"}


def test_a_masked_field_missing_from_the_body_is_cleared():
    assert "labels" not in apply_update_mask(RESOURCE, {}, "labels")


def test_the_resource_is_not_mutated():
    apply_update_mask(RESOURCE, {"config": {"environmentSize": "SMALL"}}, "config.environmentSize")
    assert RESOURCE["config"]["environmentSize"] == "LARGE"


def test_a_missing_parent_in_the_body_clears_only_the_leaf():
    patched = apply_update_mask(RESOURCE, {}, "config.softwareConfig.imageVersion")
    assert patched["config"] == {"softwareConfig": {}, "environmentSize": "LARGE"}


def test_map_keys_are_not_camel_cased():
    resource = {"labels": {"myLabel": "a", "my_label": "b"}}
    patched = apply_update_mask(resource, {}, "labels.my_label")
    assert patched["labels"] == {"myLabel": "a"}


def test_protected_fields_are_never_touched():
    resource = {"name": "n", "labels": {}}
    patched = apply_update_mask(resource, {"name": "other"}, "name,labels", ("name",))
    assert patched == {"name": "n"}
