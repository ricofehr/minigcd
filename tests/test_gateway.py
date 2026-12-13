"""Gateway routing, the error envelope, persistence and the control plane."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from minigcd.application.parity import ParityMode
from minigcd.config import DEFAULT_PORT, Settings
from minigcd.infrastructure.http.router import Router, compile_template
from minigcd.infrastructure.objectstore import FilesystemObjectStore, InMemoryObjectStore
from minigcd.infrastructure.persistence import InMemoryStore

from .conftest import PROJECT


class TestRouting:
    def test_synthetic_root_is_routed(self, client):
        assert client.get(f"/storage/v1/b?project={PROJECT}").status_code == 200

    def test_host_header_routes_a_bare_native_path(self, client):
        """The transparent-mode case: ``/v1/projects/...`` is ambiguous without the host."""
        response = client.put(
            f"/v1/projects/{PROJECT}/topics/t1",
            json={},
            headers={"host": "pubsub.s3nsapis.fr"},
        )
        assert response.status_code == 200
        assert response.json()["name"] == f"projects/{PROJECT}/topics/t1"

    def test_host_header_wins_over_the_path(self, client):
        response = client.get(
            f"/storage/v1/b?project={PROJECT}", headers={"host": "storage.s3nsapis.fr"}
        )
        assert response.status_code == 200

    def test_unroutable_path_explains_itself(self, client):
        response = client.get("/nope/v1/things")
        assert response.status_code == 404
        assert "minigcd catalog" in response.json()["error"]["message"]

    def test_unknown_method_on_a_known_service(self, client):
        response = client.get("/storage/v1/nonsense")
        assert response.status_code == 404
        assert "not implemented for Cloud Storage" in response.json()["error"]["message"]

    def test_error_envelope_shape(self, client):
        error = client.get("/storage/v1/b/absent-bucket").json()["error"]
        assert error["code"] == 404
        assert error["status"] == "NOT_FOUND"
        assert error["errors"][0]["reason"] == "notFound"
        assert error["errors"][0]["domain"] == "global"

    def test_malformed_json_body(self, client):
        response = client.post(
            f"/storage/v1/b?project={PROJECT}",
            content=b"{not json",
            headers={"content-type": "application/json"},
        )
        assert response.status_code == 400
        assert "not valid JSON" in response.json()["error"]["message"]

    def test_non_object_json_body(self, client):
        response = client.post(
            f"/storage/v1/b?project={PROJECT}",
            content=b"[1, 2]",
            headers={"content-type": "application/json"},
        )
        assert response.status_code == 400


class TestTemplates:
    def test_single_segment_variable(self):
        pattern = compile_template("/v1/projects/{project}/topics/{topic}")
        match = pattern.match("/v1/projects/s3ns:demo-project/topics/t1")
        assert match is not None
        assert match.groupdict() == {"project": "s3ns:demo-project", "topic": "t1"}

    def test_custom_method_suffix_is_split_off(self):
        pattern = compile_template("/v1/projects/{project}/topics/{topic}:publish")
        match = pattern.match("/v1/projects/p/topics/t1:publish")
        assert match is not None and match.group("topic") == "t1"

    def test_deep_variable_spans_segments(self):
        pattern = compile_template("/storage/v1/b/{bucket}/o/{object=**}")
        match = pattern.match("/storage/v1/b/bkt/o/a/b/c.txt")
        assert match is not None and match.group("object") == "a/b/c.txt"

    def test_registration_order_decides_precedence(self):
        router = Router("test")
        calls: list[str] = []
        router.add("GET", "/v1/{name}:verb", lambda request, params: calls.append("verb"))
        router.add("GET", "/v1/{name}", lambda request, params: calls.append("plain"))

        handler, params = router.match("GET", "/v1/thing:verb")
        handler(None, params)
        assert calls == ["verb"]

    def test_method_mismatch_does_not_match(self):
        router = Router("test")
        router.add("GET", "/v1/things", lambda request, params: None)
        assert router.match("POST", "/v1/things") is None


class TestPersistence:
    def test_scan_is_prefix_filtered_and_sorted(self):
        store = InMemoryStore()
        for key in ("b/2", "a/1", "b/1"):
            store.put("things", key, {"key": key})
        assert [key for key, _ in store.scan("things", "b/")] == ["b/1", "b/2"]

    def test_values_are_copied_in_and_out(self):
        store = InMemoryStore()
        original = {"labels": {"a": "1"}}
        store.put("things", "k", original)
        original["labels"]["a"] = "mutated"
        assert store.get("things", "k")["labels"]["a"] == "1"

        fetched = store.get("things", "k")
        fetched["labels"]["a"] = "also mutated"
        assert store.get("things", "k")["labels"]["a"] == "1"

    def test_delete_reports_whether_it_removed_anything(self):
        store = InMemoryStore()
        store.put("things", "k", {})
        assert store.delete("things", "k") is True
        assert store.delete("things", "k") is False

    def test_the_snapshot_is_owner_only(self, tmp_path: Path):
        """It holds Secret Manager payloads and KMS key material."""
        snapshot = tmp_path / "state.json"
        store = InMemoryStore(snapshot_path=snapshot)
        store.put("secretmanager_payloads", "k", {"data": "c2VjcmV0"})
        store.flush()
        assert snapshot.stat().st_mode & 0o777 == 0o600

    def test_snapshot_survives_a_restart(self, tmp_path: Path):
        snapshot = tmp_path / "state.json"
        store = InMemoryStore(snapshot_path=snapshot)
        store.put("things", "k", {"value": 1})

        reloaded = InMemoryStore(snapshot_path=snapshot)
        assert reloaded.get("things", "k") == {"value": 1}

    def test_snapshot_from_a_future_version_is_ignored(self, tmp_path: Path):
        snapshot = tmp_path / "state.json"
        snapshot.write_text(json.dumps({"version": 999, "collections": {"things": {"k": {}}}}))
        assert InMemoryStore(snapshot_path=snapshot).get("things", "k") is None

    def test_clear_empties_every_collection(self):
        store = InMemoryStore()
        store.put("things", "k", {})
        store.clear()
        assert store.get("things", "k") is None


class TestObjectStores:
    @pytest.fixture(params=["memory", "filesystem"])
    def store(self, request, tmp_path: Path):
        if request.param == "memory":
            return InMemoryObjectStore()
        return FilesystemObjectStore(tmp_path / "objects")

    def test_write_read_exists_remove(self, store):
        assert store.exists("k") is False
        store.write("k", b"payload")
        assert store.exists("k") is True
        assert store.read("k") == b"payload"
        store.remove("k")
        assert store.exists("k") is False

    def test_read_missing_raises_not_found(self, store):
        from minigcd.domain.errors import NotFound

        with pytest.raises(NotFound):
            store.read("absent")

    def test_removing_an_absent_key_is_not_an_error(self, store):
        store.remove("absent")

    def test_keys_with_slashes_do_not_escape_the_root(self, tmp_path: Path):
        store = FilesystemObjectStore(tmp_path / "objects")
        store.write("../../escape.txt", b"x")
        assert store.read("../../escape.txt") == b"x"
        assert not (tmp_path.parent / "escape.txt").exists()


class TestControlPlane:
    def test_health_describes_the_universe_and_parity(self, client):
        body = client.get("/_minigcd/health").json()
        assert body["status"] == "ok"
        assert body["universe"]["apiDomain"] == "s3nsapis.fr"
        assert body["universe"]["region"] == "u-france-east1"
        assert body["universe"]["projectPrefix"] == "s3ns:"
        assert body["parity"] == "strict"
        assert {"storage", "compute", "container", "cloudkms"} <= set(body["services"]["emulated"])
        assert {"secretmanager", "run"} <= set(body["services"]["emulated"])
        assert {"bigtableadmin", "dataproc"} <= set(body["services"]["planned"])

    def test_the_former_control_plane_prefix_is_gone(self, client):
        response = client.get("/_minis3ns/health")
        assert response.status_code == 404

    def test_reset_wipes_state(self, client, bucket):
        assert client.get(f"/storage/v1/b/{bucket}").status_code == 200
        assert client.post("/_minigcd/reset").json()["status"] == "reset"
        assert client.get(f"/storage/v1/b/{bucket}").status_code == 404

    def test_catalog_lists_every_product(self, client):
        services = client.get("/_minigcd/catalog").json()["services"]
        keys = {service["key"] for service in services}
        assert {"storage", "pubsub", "bigquery", "compute", "cloudkms"} <= keys

    def test_routes_lists_the_registered_templates(self, client):
        routes = client.get("/_minigcd/routes").json()
        assert any("/storage/v1/b" in template for template in routes["storage"])

    def test_seed_returns_usable_credentials(self, client):
        body = client.post("/_minigcd/seed", json={}).json()
        assert body["project"]["projectId"].startswith("s3ns:")
        assert body["credentials"]["universe_domain"] == "s3nsapis.fr"
        assert body["serviceAccount"]["email"].endswith("s3ns.iam.gserviceaccount.com")

    def test_seed_accepts_a_project_id(self, client):
        body = client.post("/_minigcd/seed", json={"projectId": "s3ns:seeded-project"}).json()
        assert body["project"]["projectId"] == "s3ns:seeded-project"

    def test_control_plane_errors_use_the_envelope(self, client):
        response = client.post("/_minigcd/seed", json={"projectId": "bare-project"})
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["rule"] == "project-prefix"


class TestSettings:
    def test_env_parsing(self, monkeypatch):
        monkeypatch.setenv("MINIGCD_PORT", "5000")
        monkeypatch.setenv("MINIGCD_PARITY", "warn")
        monkeypatch.setenv("MINIGCD_PERSIST", "true")
        monkeypatch.setenv("MINIGCD_STATE_DIR", "/tmp/minigcd-test")

        settings = Settings.from_env()
        assert settings.port == 5000
        assert settings.parity is ParityMode.WARN
        assert settings.persist is True
        assert settings.snapshot_path == Path("/tmp/minigcd-test/state.json")
        assert settings.duckdb_path.endswith("bigquery.duckdb")

    def test_the_former_variable_prefix_is_ignored(self, monkeypatch):
        monkeypatch.delenv("MINIGCD_PORT", raising=False)
        monkeypatch.delenv("MINIGCD_STATE_DIR", raising=False)
        monkeypatch.setenv("MINIS3NS_PORT", "5000")
        monkeypatch.setenv("MINIS3NS_STATE_DIR", "/tmp/old-state")

        settings = Settings.from_env()
        assert settings.port == DEFAULT_PORT
        assert settings.state_dir == Path(".minigcd")

    def test_volatile_settings_have_no_paths(self):
        settings = Settings(persist=False)
        assert settings.snapshot_path is None
        assert settings.objects_path is None
        assert settings.duckdb_path == ":memory:"


class TestNativePathRouting:
    """Override mode must also route the native paths, not just the synthetic ones.

    Every other HTTP test uses the synthetic `/service/version/...` form, which hid two
    routing defects: custom methods like `/v2/entries:write` matched nothing, and
    `/v3/projects` resolved to Monitoring instead of Resource Manager.
    """

    def test_logging_custom_method_resolves_by_path(self, client):
        response = client.post(
            "/v2/entries:write",
            json={"logName": f"projects/{PROJECT}/logs/native", "entries": [{"textPayload": "x"}]},
        )
        assert response.status_code == 200

    def test_resource_manager_owns_v3_projects(self, client):
        client.post("/cloudresourcemanager/v3/projects", json={"projectId": PROJECT})
        response = client.get(f"/v3/projects/{PROJECT}")
        assert response.status_code == 200
        assert response.json()["projectId"] == PROJECT

    def test_resource_manager_owns_v3_folders(self, client):
        assert client.get("/v3/folders").status_code == 200

    @pytest.mark.parametrize(
        ("path", "expected"),
        [
            ("/storage/v1/b", "storage"),
            ("/bigquery/v2/projects/p/datasets", "bigquery"),
            ("/v2/entries:write", "logging"),
            ("/v2/entries:list", "logging"),
            ("/v3/projects/p", "cloudresourcemanager"),
            ("/v1/token", "sts"),
        ],
    )
    def test_every_declared_native_prefix_resolves(self, path, expected):
        from minigcd.domain import catalog

        resolved = catalog.resolve_path(path)
        assert resolved is not None and resolved[0].key == expected


class TestResetIsComplete:
    """`/_minigcd/reset` is documented as wiping all state, which means DuckDB and blobs too."""

    def test_bigquery_rows_do_not_survive(self, client):
        base = f"/bigquery/v2/projects/{PROJECT}/datasets"
        client.post(base, json={"datasetReference": {"datasetId": "sales"}})
        client.post(
            f"{base}/sales/tables",
            json={
                "tableReference": {"tableId": "orders"},
                "schema": {"fields": [{"name": "item", "type": "STRING"}]},
            },
        )
        client.post(
            f"{base}/sales/tables/orders/insertAll", json={"rows": [{"json": {"item": "before"}}]}
        )

        client.post("/_minigcd/reset")

        client.post(base, json={"datasetReference": {"datasetId": "sales"}})
        client.post(
            f"{base}/sales/tables",
            json={
                "tableReference": {"tableId": "orders"},
                "schema": {"fields": [{"name": "item", "type": "STRING"}]},
            },
        )
        body = client.post(
            f"/bigquery/v2/projects/{PROJECT}/queries",
            json={"query": f"SELECT item FROM `{PROJECT}.sales.orders`"},
        ).json()
        assert body["totalRows"] == "0"

    def test_object_payloads_do_not_survive(self, client, bucket):
        client.post(
            f"/upload/storage/v1/b/{bucket}/o?uploadType=media&name=secret.txt",
            content=b"classified",
        )
        context = client.app.state.context
        client.post("/_minigcd/reset")
        assert not context.objects.exists(f"{bucket}/secret.txt")
