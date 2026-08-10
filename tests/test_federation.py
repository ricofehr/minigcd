"""Workforce and Workload Identity Federation — the only way into Cloud de Confiance.

The two assertions that matter are the ones a client cannot get from Google Cloud's docs: a
workforce provider without ``google.posix_username`` is refused, and an STS audience naming a
pool that does not exist is refused.
"""

from __future__ import annotations

import pytest

from .conftest import PROJECT

WORKFORCE = "/iam/v1/locations/global/workforcePools"
WORKLOAD = f"/iam/v1/projects/{PROJECT}/locations/global/workloadIdentityPools"

MAPPING = {
    "google.subject": "assertion.sub",
    "google.posix_username": "assertion.sub.split('@')[0]",
}
OIDC = {"issuerUri": "https://idp.example.fr", "clientId": "minis3ns"}


@pytest.fixture
def pool(client) -> str:
    response = client.post(
        f"{WORKFORCE}?workforcePoolId=docs-corp", json={"parent": "organizations/123456789"}
    )
    assert response.status_code == 200
    return f"{WORKFORCE}/docs-corp"


@pytest.fixture
def workload_pool(client) -> str:
    response = client.post(f"{WORKLOAD}?workloadIdentityPoolId=docs-ci", json={})
    assert response.status_code == 200
    return f"{WORKLOAD}/docs-ci"


class TestWorkforcePools:
    def test_create_returns_a_finished_operation(self, client):
        body = client.post(
            f"{WORKFORCE}?workforcePoolId=docs-corp",
            json={"parent": "organizations/123456789", "displayName": "Corp"},
        ).json()
        assert body["done"] is True
        assert body["response"]["name"] == "locations/global/workforcePools/docs-corp"
        assert body["response"]["state"] == "ACTIVE"
        assert body["response"]["sessionDuration"] == "3600s"

    def test_pools_are_organization_parented(self, client):
        """A workforce pool is configured at the organization, not the project."""
        response = client.post(
            f"{WORKFORCE}?workforcePoolId=docs-corp", json={"parent": f"projects/{PROJECT}"}
        )
        assert response.status_code == 400
        assert "organization" in response.json()["error"]["message"]

    def test_pool_id_is_required(self, client):
        response = client.post(WORKFORCE, json={"parent": "organizations/123456789"})
        assert response.status_code == 400

    def test_get_list_and_patch(self, client, pool):
        assert client.get(pool).json()["parent"] == "organizations/123456789"
        listed = client.get(f"{WORKFORCE}?parent=organizations/123456789").json()
        assert len(listed["workforcePools"]) == 1
        assert client.get(f"{WORKFORCE}?parent=organizations/999").json()["workforcePools"] == []
        patched = client.patch(pool, json={"displayName": "Renamed"})
        assert patched.json()["response"]["displayName"] == "Renamed"

    def test_duplicate_is_rejected(self, client, pool):
        del pool
        response = client.post(
            f"{WORKFORCE}?workforcePoolId=docs-corp", json={"parent": "organizations/123456789"}
        )
        assert response.status_code == 409

    def test_delete_is_soft_and_reversible(self, client, pool):
        """The real API soft-deletes; the id stays taken until it is purged."""
        assert client.delete(pool).json()["response"]["state"] == "DELETED"
        assert client.get(pool).json()["expireTime"]
        assert client.post(f"{pool}:undelete").json()["response"]["state"] == "ACTIVE"
        assert "expireTime" not in client.get(pool).json()


class TestWorkforceProviders:
    def test_create_get_and_list(self, client, pool):
        created = client.post(
            f"{pool}/providers?workforcePoolProviderId=okta",
            json={"attributeMapping": MAPPING, "oidc": OIDC, "displayName": "Okta"},
        )
        assert created.json()["response"]["oidc"] == OIDC
        assert client.get(f"{pool}/providers/okta").json()["displayName"] == "Okta"
        assert len(client.get(f"{pool}/providers").json()["workforcePoolProviders"]) == 1

    def test_provider_on_an_absent_pool_is_not_found(self, client):
        response = client.post(
            f"{WORKFORCE}/ghost/providers?workforcePoolProviderId=okta",
            json={"attributeMapping": MAPPING},
        )
        assert response.status_code == 404

    def test_google_subject_is_required_anywhere(self, client, pool):
        """Required by Google Cloud too, so an ordinary bad request rather than a parity rule."""
        response = client.post(
            f"{pool}/providers?workforcePoolProviderId=okta",
            json={"attributeMapping": {"google.posix_username": "assertion.sub"}},
        )
        assert response.status_code == 400
        assert "details" not in response.json()["error"]

    def test_one_identity_source_at_a_time(self, client, pool):
        response = client.post(
            f"{pool}/providers?workforcePoolProviderId=okta",
            json={"attributeMapping": MAPPING, "oidc": OIDC, "saml": {"idpMetadataXml": "<x/>"}},
        )
        assert response.status_code == 400

    def test_patch_and_delete(self, client, pool):
        client.post(
            f"{pool}/providers?workforcePoolProviderId=okta",
            json={"attributeMapping": MAPPING, "oidc": OIDC},
        )
        patched = client.patch(f"{pool}/providers/okta", json={"description": "primary"})
        assert patched.json()["response"]["description"] == "primary"
        assert client.delete(f"{pool}/providers/okta").json()["response"]["state"] == "DELETED"


class TestWorkloadIdentityPools:
    def test_pool_and_provider(self, client, workload_pool):
        assert client.get(workload_pool).json()["state"] == "ACTIVE"
        created = client.post(
            f"{workload_pool}/providers?workloadIdentityPoolProviderId=github",
            json={
                "attributeMapping": {"google.subject": "assertion.sub"},
                "oidc": {"issuerUri": "https://token.actions.githubusercontent.com"},
            },
        )
        assert created.status_code == 200
        assert (
            len(client.get(f"{workload_pool}/providers").json()["workloadIdentityPoolProviders"])
            == 1
        )

    def test_posix_username_is_not_required_for_a_workload_provider(self, client, workload_pool):
        """Workload identities never SSH, so the S3NS mapping requirement does not apply."""
        response = client.post(
            f"{workload_pool}/providers?workloadIdentityPoolProviderId=github",
            json={"attributeMapping": {"google.subject": "assertion.sub"}},
        )
        assert response.status_code == 200

    def test_delete_and_undelete(self, client, workload_pool):
        assert client.delete(workload_pool).json()["response"]["state"] == "DELETED"
        assert client.post(f"{workload_pool}:undelete").json()["response"]["state"] == "ACTIVE"

    def test_list_attestation_rules(self, client, workload_pool):
        """Always empty, but the route must exist.

        The Terraform provider calls it during its read, and a 404 made it conclude the pool
        had vanished — "root object was present, but now absent", which fails the apply.
        """
        response = client.get(f"{workload_pool}:listAttestationRules")
        assert response.status_code == 200
        assert response.json() == {"attestationRules": []}
        assert client.get(f"{WORKLOAD}/ghost:listAttestationRules").status_code == 404

    def test_an_aws_provider(self, client, workload_pool):
        response = client.post(
            f"{workload_pool}/providers?workloadIdentityPoolProviderId=aws-idp",
            json={
                "attributeMapping": {"google.subject": "assertion.arn"},
                "aws": {"accountId": "123456789012"},
            },
        )
        assert response.json()["response"]["aws"] == {"accountId": "123456789012"}


class TestProviderSecrets:
    def test_an_oidc_client_secret_is_never_echoed_back(self, client, pool):
        """INPUT_ONLY upstream: the response carries a thumbprint, never the secret.

        Echoing it would put the secret in every list response and, under
        ``MINIS3NS_PERSIST``, in the snapshot on disk — and the Terraform provider reads the
        thumbprint unconditionally, so its absence panics the apply.
        """
        created = client.post(
            f"{pool}/providers?workforcePoolProviderId=okta",
            json={
                "attributeMapping": MAPPING,
                "oidc": {
                    **OIDC,
                    "clientSecret": {"value": {"plainText": "REAL-IDP-CLIENT-SECRET"}},
                },
            },
        ).json()
        secret = created["response"]["oidc"]["clientSecret"]
        assert secret["value"]["thumbprint"]
        assert "plainText" not in secret["value"]
        assert "REAL-IDP-CLIENT-SECRET" not in str(client.get(f"{pool}/providers").json())


class TestResourceNames:
    @pytest.mark.parametrize("provider_id", ["a/b", "UPPER", "-lead", "trail-", "a b", "..", "abc"])
    def test_provider_ids_are_validated(self, client, pool, provider_id):
        """A slash-bearing id produced a resource no route could ever read back."""
        response = client.post(
            f"{pool}/providers?workforcePoolProviderId={provider_id}",
            json={"attributeMapping": MAPPING},
        )
        assert response.status_code == 400

    @pytest.mark.parametrize(
        ("pool_id", "reason"),
        [("short", "5 characters, under the workforce minimum of 6"), ("gcp-pool", "reserved")],
    )
    def test_workforce_pool_ids_follow_the_real_rules(self, client, pool_id, reason):
        """Legal as a generic resource name, refused by the real API — so refused here."""
        del reason
        response = client.post(
            f"{WORKFORCE}?workforcePoolId={pool_id}", json={"parent": "organizations/123456789"}
        )
        assert response.status_code == 400

    def test_workload_pool_ids_have_their_own_limits(self, client):
        """4-32, not the workforce 6-63."""
        assert client.post(f"{WORKLOAD}?workloadIdentityPoolId=abcd", json={}).status_code == 200
        assert client.post(f"{WORKLOAD}?workloadIdentityPoolId=abc", json={}).status_code == 400
        assert (
            client.post(f"{WORKLOAD}?workloadIdentityPoolId={'a' * 33}", json={}).status_code == 400
        )

    def test_workforce_only_provider_blocks_are_echoed(self, client, pool):
        """Dropping a field the caller set gives Terraform an inconsistent-result error."""
        created = client.post(
            f"{pool}/providers?workforcePoolProviderId=okta",
            json={
                "attributeMapping": MAPPING,
                "oidc": OIDC,
                "detailedAuditLogging": {"enabled": True},
            },
        ).json()
        assert created["response"]["detailedAuditLogging"] == {"enabled": True}

    def test_an_x509_workload_provider(self, client, workload_pool):
        response = client.post(
            f"{workload_pool}/providers?workloadIdentityPoolProviderId=mtls",
            json={
                "attributeMapping": {"google.subject": "assertion.subject_dn"},
                "x509": {"trustStore": {"trustAnchors": [{"pemCertificate": "---"}]}},
            },
        )
        assert response.status_code == 200
        assert "x509" in response.json()["response"]

    def test_the_location_comes_from_the_path_not_the_body(self, client):
        """Honouring a body 'location' named a pool the URL never mentioned."""
        client.post(
            f"{WORKFORCE}?workforcePoolId=docs-corp",
            json={"parent": "organizations/123456789", "location": "elsewhere"},
        )
        assert client.get(f"{WORKFORCE}/docs-corp").status_code == 200

    def test_an_operation_name_hangs_off_the_resource(self, client):
        """``<resource>/operations/<id>``; a client that polls instead of trusting done needs it."""
        body = client.post(
            f"{WORKFORCE}?workforcePoolId=docs-corp", json={"parent": "organizations/123456789"}
        ).json()
        assert body["name"].startswith("locations/global/workforcePools/docs-corp/operations/")
        assert body["response"]["@type"].endswith("WorkforcePool")

    @pytest.mark.parametrize(
        ("family", "message"),
        [("workforcePools", "WorkforcePool"), ("workloadIdentityPools", "WorkloadIdentityPool")],
    )
    def test_each_family_reports_its_own_type(self, client, family, message):
        if family == "workforcePools":
            body = client.post(
                f"{WORKFORCE}?workforcePoolId=docs-corp", json={"parent": "organizations/123456789"}
            ).json()
        else:
            body = client.post(f"{WORKLOAD}?workloadIdentityPoolId=docs-ci", json={}).json()
        assert body["response"]["@type"].endswith(message)

    def test_a_provider_can_be_undeleted(self, client, pool):
        """Without it, ``tofu destroy`` then ``tofu apply`` fails: the id is still taken."""
        client.post(
            f"{pool}/providers?workforcePoolProviderId=okta",
            json={"attributeMapping": MAPPING, "oidc": OIDC},
        )
        client.delete(f"{pool}/providers/okta")
        assert client.get(f"{pool}/providers/okta").json()["state"] == "DELETED"
        response = client.post(f"{pool}/providers/okta:undelete")
        assert response.json()["response"]["state"] == "ACTIVE"

    def test_patching_a_deleted_provider_does_not_resurrect_it(self, client, pool):
        client.post(
            f"{pool}/providers?workforcePoolProviderId=okta",
            json={"attributeMapping": MAPPING, "oidc": OIDC},
        )
        client.delete(f"{pool}/providers/okta")
        client.patch(f"{pool}/providers/okta", json={"description": "x"})
        assert client.get(f"{pool}/providers/okta").json()["state"] == "DELETED"


class TestS3nsRestrictions:
    def test_a_workforce_provider_must_map_posix_username(self, client, pool):
        response = client.post(
            f"{pool}/providers?workforcePoolProviderId=okta",
            json={"attributeMapping": {"google.subject": "assertion.sub"}, "oidc": OIDC},
        )
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["rule"] == "federation-posix-username"
        assert "SSH" in response.json()["error"]["message"]

    def test_patching_a_provider_cannot_drop_the_mapping(self, client, pool):
        client.post(
            f"{pool}/providers?workforcePoolProviderId=okta",
            json={"attributeMapping": MAPPING, "oidc": OIDC},
        )
        response = client.patch(
            f"{pool}/providers/okta",
            json={"attributeMapping": {"google.subject": "assertion.sub"}},
        )
        assert response.json()["error"]["details"][0]["rule"] == "federation-posix-username"

    def test_warn_mode_lets_it_through(self, lenient_client):
        lenient_client.post(
            f"{WORKFORCE}?workforcePoolId=docs-corp", json={"parent": "organizations/123456789"}
        )
        response = lenient_client.post(
            f"{WORKFORCE}/docs-corp/providers?workforcePoolProviderId=okta",
            json={"attributeMapping": {"google.subject": "assertion.sub"}},
        )
        assert response.status_code == 200


class TestStsAudienceResolution:
    """A typo'd audience otherwise fails at the far end of a real deployment."""

    def _exchange(self, client, audience):
        return client.post(
            "/sts/v1/token",
            json={
                "grantType": "urn:ietf:params:oauth:grant-type:token-exchange",
                "audience": audience,
                "subjectToken": "external",
            },
        )

    def test_a_resolvable_workforce_audience_succeeds(self, client, pool):
        client.post(
            f"{pool}/providers?workforcePoolProviderId=okta",
            json={"attributeMapping": MAPPING, "oidc": OIDC},
        )
        for audience in (
            "locations/global/workforcePools/docs-corp/providers/okta",
            "//iam.s3nsapis.fr/locations/global/workforcePools/docs-corp/providers/okta",
        ):
            assert self._exchange(client, audience).status_code == 200, audience

    def test_an_unknown_pool_is_refused(self, client):
        response = self._exchange(
            client, "//iam.s3nsapis.fr/locations/global/workforcePools/ghost/providers/okta"
        )
        assert response.status_code == 404
        assert "Workforce pool" in response.json()["error"]["message"]

    def test_an_unknown_provider_is_refused(self, client, pool):
        del pool
        response = self._exchange(
            client, "locations/global/workforcePools/docs-corp/providers/typo"
        )
        assert response.status_code == 404

    def test_a_workload_audience_resolves_too(self, client, workload_pool):
        client.post(
            f"{workload_pool}/providers?workloadIdentityPoolProviderId=github",
            json={"attributeMapping": {"google.subject": "assertion.sub"}},
        )
        audience = (
            f"//iam.s3nsapis.fr/projects/{PROJECT}/locations/global"
            "/workloadIdentityPools/docs-ci/providers/github"
        )
        assert self._exchange(client, audience).status_code == 200

    def test_an_audience_that_names_no_pool_is_left_alone(self, client):
        """The emulator only gets strict once you have told it which pool you mean."""
        assert self._exchange(client, "my-test-audience").status_code == 200
        assert self._exchange(client, "").status_code == 200

    def test_a_workload_audience_by_project_number_resolves(self, client, workload_pool):
        """Every real credential config names the project by number, not id.

        The pool is stored under whatever the creating URL carried — the id — so refusing the
        number would reject the one audience shape workloads actually send.
        """
        del workload_pool
        number = client.get(f"/cloudresourcemanager/v3/projects/{PROJECT}").json()["projectNumber"]
        audience = (
            f"//iam.s3nsapis.fr/projects/{number}/locations/global"
            "/workloadIdentityPools/docs-ci/providers/github"
        )
        client.post(
            f"{WORKLOAD}/docs-ci/providers?workloadIdentityPoolProviderId=github",
            json={"attributeMapping": {"google.subject": "assertion.sub"}},
        )
        assert self._exchange(client, audience).status_code == 200

    def test_a_scheme_prefixed_audience_is_stripped_too(self, client, pool):
        del pool
        response = self._exchange(
            client, "https://iam.s3nsapis.fr/locations/global/workforcePools/docs-corp"
        )
        assert response.status_code == 200

    def test_a_deleted_pool_stops_resolving(self, client, pool):
        """ "My login config still points at the pool I deleted" is worth catching."""
        client.post(
            f"{pool}/providers?workforcePoolProviderId=okta",
            json={"attributeMapping": MAPPING, "oidc": OIDC},
        )
        audience = "locations/global/workforcePools/docs-corp/providers/okta"
        assert self._exchange(client, audience).status_code == 200
        client.delete(pool)
        response = self._exchange(client, audience)
        assert response.status_code == 400
        assert "deleted" in response.json()["error"]["message"]

    def test_a_disabled_provider_stops_resolving(self, client, pool):
        client.post(
            f"{pool}/providers?workforcePoolProviderId=okta",
            json={"attributeMapping": MAPPING, "oidc": OIDC, "disabled": True},
        )
        response = self._exchange(
            client, "locations/global/workforcePools/docs-corp/providers/okta"
        )
        assert response.status_code == 400
        assert "disabled" in response.json()["error"]["message"]

    def test_an_audience_naming_only_a_pool_resolves_to_the_pool(self, client, pool):
        """It must not report a missing *provider* for a string that names no provider."""
        del pool
        assert (
            self._exchange(client, "locations/global/workforcePools/docs-corp").status_code == 200
        )

    def test_a_non_string_grant_type_is_a_bad_request_not_a_crash(self, client):
        response = client.post("/sts/v1/token", json={"grantType": ["a"]})
        assert response.status_code == 400
