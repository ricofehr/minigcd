"""The CLI, the generated client configuration and the s3nslocal wrapper."""

from __future__ import annotations

import importlib.metadata
import json
import sys

import pytest

from minigcd.domain import catalog
from minigcd.interfaces import cli, generators, s3nslocal


class TestGenerators:
    def test_terraform_block_sets_the_universe_domain(self):
        block = generators.terraform_provider("localhost", 4599, "s3ns:demo-project")
        assert 'universe_domain = "s3nsapis.fr"' in block
        assert 'region          = "u-france-east1"' in block

    def test_terraform_block_covers_every_emulated_service_with_an_endpoint_argument(self):
        block = generators.terraform_provider("localhost", 4599, "s3ns:demo-project")
        expected = [
            service.terraform_endpoint
            for service in catalog.emulated()
            if service.terraform_endpoint
        ]
        assert expected
        for argument in expected:
            assert argument in block

    def test_planned_services_get_no_endpoint_override(self):
        """Pointing Terraform or gcloud at a planned service would only ever answer 501."""
        block = generators.terraform_provider("localhost", 4599, "s3ns:demo-project")
        endpoints = {value for _, value in generators.gcloud_overrides("localhost", 4599)}
        planned = [service for service in catalog.CATALOG if not service.is_emulated]
        assert planned
        for service in planned:
            root = f"http://localhost:4599{service.synthetic_root}/"
            assert root not in block
            assert not any(endpoint.startswith(root) for endpoint in endpoints)
        assert "bigtable_custom_endpoint" not in block

    def test_the_2026_10_products_get_their_endpoints(self):
        block = generators.terraform_provider("localhost", 4599, "s3ns:demo-project")
        for argument in (
            "cloud_run_v2_custom_endpoint",
            "secret_manager_custom_endpoint",
            "secret_manager_regional_custom_endpoint",
            "filestore_custom_endpoint",
            "composer_custom_endpoint",
            "storage_transfer_custom_endpoint",
            "essential_contacts_custom_endpoint",
            "cloud_quotas_custom_endpoint",
        ):
            assert argument in block, argument

    def test_terraform_endpoints_include_the_version(self):
        block = generators.terraform_provider("localhost", 4599, "s3ns:demo-project")
        assert 'storage_custom_endpoint            = "http://localhost:4599/storage/v1/"' in block
        assert '"http://localhost:4599/bigquery/v2/"' in block

    def test_gcloud_overrides_start_with_the_universe_domain(self):
        pairs = generators.gcloud_overrides("localhost", 4599)
        assert pairs[0] == ("universe_domain", "s3nsapis.fr")
        assert ("api_endpoint_overrides/storage", "http://localhost:4599/storage/v1/") in pairs

    def test_gcloud_script_is_executable_bash(self):
        script = generators.gcloud_script("localhost", 4599)
        assert script.startswith("#!/usr/bin/env bash")
        assert "set -euo pipefail" in script
        assert "gcloud config set universe_domain s3nsapis.fr" in script

    def test_environment_covers_the_emulator_aware_variables(self):
        variables = dict(generators.environment("localhost", 4599, 4600))
        assert variables["GOOGLE_CLOUD_UNIVERSE_DOMAIN"] == "s3nsapis.fr"
        assert variables["STORAGE_EMULATOR_HOST"] == "http://localhost:4599"
        assert variables["PUBSUB_EMULATOR_HOST"] == "localhost:4600"

    def test_hosts_block_is_delimited_and_deduplicated(self):
        block = generators.hosts_block()
        lines = block.strip().splitlines()
        assert lines[0] == "# minigcd begin"
        assert lines[-1] == "# minigcd end"
        assert len(lines) == len(set(lines))
        assert "127.0.0.1\tstorage.s3nsapis.fr" in lines
        assert "127.0.0.1\toauth2.s3nsapis.fr" in lines


class TestDistribution:
    def test_installs_as_minigcd_without_the_former_command(self):
        distribution = importlib.metadata.distribution("minigcd")
        scripts = {e.name for e in distribution.entry_points if e.group == "console_scripts"}
        assert scripts == {"minigcd", "s3nslocal"}
        assert "github.com/ricofehr/minigcd" in distribution.metadata["Project-URL"]


class TestCli:
    def test_help_names_the_minigcd_program(self, capsys):
        with pytest.raises(SystemExit) as exit_info:
            cli.main(["--help"])
        assert exit_info.value.code == 0
        assert capsys.readouterr().out.startswith("usage: minigcd")

    def test_catalog_marks_emulated_services(self, capsys):
        assert cli.main(["catalog"]) == 0
        output = capsys.readouterr().out
        assert "ok  Cloud Storage" in output
        assert "ok  Compute Engine" in output
        assert "ok  Cloud SQL" in output
        assert "ok  Secret Manager" in output
        assert "ok  Cloud Run" in output
        assert "--  Bigtable" in output
        assert "APIs emulated" in output

    def test_catalog_names_products_that_share_another_products_endpoint(self, capsys):
        """Cloud Armor has no endpoint of its own, but a reader still has to find it."""
        assert cli.main(["catalog"]) == 0
        output = capsys.readouterr().out
        assert "Google Cloud Armor" in output
        assert "Cloud NAT" in output
        assert "Cloud Code" in output

    def test_catalog_json_is_machine_readable(self, capsys):
        assert cli.main(["catalog", "--json"]) == 0
        entries = json.loads(capsys.readouterr().out)
        assert {entry.get("key") for entry in entries} >= {"storage", "pubsub"}
        armor = next(entry for entry in entries if entry["title"] == "Google Cloud Armor")
        assert armor["servedBy"] == "compute"

    def test_tf_provider(self, capsys):
        assert cli.main(["tf-provider", "--project", "s3ns:my-project"]) == 0
        assert 'project         = "s3ns:my-project"' in capsys.readouterr().out

    def test_tf_provider_emits_every_alias_for_one_endpoint(self, capsys):
        """One API can back several provider arguments, and the obvious one is not enough.

        ``google_iam_workforce_pool`` reads ``iam_workforce_pool_custom_endpoint`` and
        ``google_iam_workload_identity_pool`` reads ``iam_beta_custom_endpoint``; neither
        responds to ``iam_custom_endpoint``, so omitting them sends both to the real host.
        """
        assert cli.main(["tf-provider"]) == 0
        output = capsys.readouterr().out
        for argument in (
            "iam_custom_endpoint",
            "iam_workforce_pool_custom_endpoint",
            "iam_beta_custom_endpoint",
        ):
            assert f'{argument:<34} = "http://localhost:4599/iam/v1/"' in output

    def test_gcloud_config(self, capsys):
        assert cli.main(["gcloud-config", "--port", "5000"]) == 0
        assert "localhost:5000" in capsys.readouterr().out

    def test_env(self, capsys):
        assert cli.main(["env"]) == 0
        assert "export GOOGLE_CLOUD_UNIVERSE_DOMAIN=s3nsapis.fr" in capsys.readouterr().out

    def test_dns(self, capsys):
        assert cli.main(["dns"]) == 0
        assert "storage.s3nsapis.fr" in capsys.readouterr().out

    def test_seed_emits_credentials_with_the_universe_domain(self, capsys):
        assert cli.main(["seed", "--project", "s3ns:seed-project"]) == 0
        credentials = json.loads(capsys.readouterr().out)
        assert credentials["universe_domain"] == "s3nsapis.fr"
        assert credentials["project_id"] == "s3ns:seed-project"

    def test_ca_generates_certificates(self, capsys, tmp_path):
        assert cli.main(["ca", "--state-dir", str(tmp_path)]) == 0
        output = capsys.readouterr().out
        assert (tmp_path / "tls" / "minigcd-ca.crt").exists()
        assert (tmp_path / "tls" / "minigcd-server.crt").exists()
        assert "Trust it:" in output

    def test_doctor_reports_a_stopped_emulator(self, capsys):
        assert cli.main(["doctor", "--port", "1"]) == 1
        assert "minigcd serve" in capsys.readouterr().out

    def test_a_subcommand_is_required(self):
        with pytest.raises(SystemExit):
            cli.main([])


class TestS3nsLocal:
    def test_help(self, capsys):
        assert s3nslocal.main(["--help"]) == 0
        assert "s3nslocal gcloud" in capsys.readouterr().out

    def test_no_arguments_is_a_usage_error(self, capsys):
        assert s3nslocal.main([]) == 2
        assert "usage:" in capsys.readouterr().out

    def test_endpoint_without_a_value_is_a_usage_error(self):
        assert s3nslocal.main(["--endpoint"]) == 2

    def test_endpoint_with_no_command_is_a_usage_error(self):
        assert s3nslocal.main(["--endpoint", "localhost:4599"]) == 2

    def test_unknown_command(self, capsys):
        assert s3nslocal.main(["definitely-not-a-command"]) == 127
        assert "command not found" in capsys.readouterr().err

    def test_environment_is_injected_into_the_child(self, capfd):
        exit_code = s3nslocal.main(
            [
                sys.executable,
                "-c",
                "import os; print(os.environ['CLOUDSDK_API_ENDPOINT_OVERRIDES_STORAGE']);"
                " print(os.environ['CLOUDSDK_CORE_UNIVERSE_DOMAIN'])",
            ]
        )
        output = capfd.readouterr().out
        assert exit_code == 0
        assert "http://localhost:4599/storage/v1/" in output
        assert "s3nsapis.fr" in output

    def test_custom_endpoint_is_honoured(self, capfd):
        s3nslocal.main(
            [
                "--endpoint",
                "127.0.0.1:5555",
                sys.executable,
                "-c",
                "import os; print(os.environ['CLOUDSDK_API_ENDPOINT_OVERRIDES_PUBSUB'])",
            ]
        )
        assert "127.0.0.1:5555" in capfd.readouterr().out

    def test_the_child_exit_code_is_propagated(self):
        assert s3nslocal.main([sys.executable, "-c", "raise SystemExit(3)"]) == 3
