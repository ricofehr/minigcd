"""Cloud KMS — the one new service with real cryptography behind it.

The round-trip assertions are the point: a stub that echoed the plaintext back as
"ciphertext" would pass a shape test and still let a broken envelope-encryption path through.
"""

from __future__ import annotations

import base64
import hashlib

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

from .conftest import PROJECT

LOCATION = "u-france-east1"
BASE = f"/cloudkms/v1/projects/{PROJECT}/locations/{LOCATION}"


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


@pytest.fixture
def key_ring(client) -> str:
    assert client.post(f"{BASE}/keyRings?keyRingId=ring-1", json={}).status_code == 200
    return "ring-1"


@pytest.fixture
def crypto_key(client, key_ring) -> str:
    response = client.post(
        f"{BASE}/keyRings/{key_ring}/cryptoKeys?cryptoKeyId=key-1",
        json={"purpose": "ENCRYPT_DECRYPT"},
    )
    assert response.status_code == 200
    return f"{BASE}/keyRings/{key_ring}/cryptoKeys/key-1"


class TestKeyRings:
    def test_create_get_and_list(self, client, key_ring):
        ring = client.get(f"{BASE}/keyRings/{key_ring}").json()
        assert ring["name"].endswith(f"/keyRings/{key_ring}")
        assert "createTime" in ring
        body = client.get(f"{BASE}/keyRings").json()
        assert body["totalSize"] == 1

    def test_duplicate_is_rejected(self, client, key_ring):
        assert client.post(f"{BASE}/keyRings?keyRingId={key_ring}", json={}).status_code == 409

    def test_unknown_ring_is_not_found(self, client):
        assert client.get(f"{BASE}/keyRings/absent").status_code == 404

    def test_iam_policy_round_trips(self, client, key_ring):
        resource = f"{BASE}/keyRings/{key_ring}"
        policy = {"policy": {"bindings": [{"role": "roles/cloudkms.admin", "members": ["user:a"]}]}}
        assert client.post(f"{resource}:setIamPolicy", json=policy).status_code == 200
        assert client.get(f"{resource}:getIamPolicy").json()["bindings"][0]["members"] == ["user:a"]

    def test_global_location_exists_and_contains_only_the_region(self, client):
        assert (
            client.post(
                f"/cloudkms/v1/projects/{PROJECT}/locations/global/keyRings?keyRingId=g", json={}
            ).status_code
            == 200
        )
        locations = client.get(f"/cloudkms/v1/projects/{PROJECT}/locations").json()["locations"]
        assert {entry["locationId"] for entry in locations} == {LOCATION, "global"}


class TestCryptoKeys:
    def test_creating_a_key_creates_a_primary_version(self, client, crypto_key):
        key = client.get(crypto_key).json()
        assert key["primary"]["name"].endswith("/cryptoKeyVersions/1")
        assert key["primary"]["state"] == "ENABLED"
        assert key["versionTemplate"]["protectionLevel"] == "SOFTWARE"

    def test_skip_initial_version_creation(self, client, key_ring):
        response = client.post(
            f"{BASE}/keyRings/{key_ring}/cryptoKeys"
            "?cryptoKeyId=key-empty&skipInitialVersionCreation=true",
            json={"purpose": "ENCRYPT_DECRYPT"},
        )
        assert "primary" not in response.json()

    def test_encrypting_without_a_primary_version_fails(self, client, key_ring):
        client.post(
            f"{BASE}/keyRings/{key_ring}/cryptoKeys"
            "?cryptoKeyId=key-empty&skipInitialVersionCreation=true",
            json={"purpose": "ENCRYPT_DECRYPT"},
        )
        response = client.post(
            f"{BASE}/keyRings/{key_ring}/cryptoKeys/key-empty:encrypt",
            json={"plaintext": _b64(b"x")},
        )
        assert response.status_code == 400
        assert "no primary version" in response.json()["error"]["message"]

    def test_rotation_adds_a_version_and_updates_the_primary(self, client, crypto_key):
        second = client.post(f"{crypto_key}/cryptoKeyVersions", json={}).json()
        assert second["name"].endswith("/cryptoKeyVersions/2")
        assert client.get(f"{crypto_key}/cryptoKeyVersions").json()["totalSize"] == 2
        client.post(f"{crypto_key}:updatePrimaryVersion", json={"cryptoKeyVersionId": "2"})
        assert client.get(crypto_key).json()["primary"]["name"].endswith("/2")

    def test_patch_updates_labels_and_rotation(self, client, crypto_key):
        patched = client.patch(
            crypto_key, json={"labels": {"env": "dev"}, "rotationPeriod": "7776000s"}
        ).json()
        assert patched["labels"] == {"env": "dev"}
        assert patched["rotationPeriod"] == "7776000s"

    def test_destroy_then_restore(self, client, crypto_key):
        version = f"{crypto_key}/cryptoKeyVersions/1"
        assert client.post(f"{version}:destroy").json()["state"] == "DESTROY_SCHEDULED"
        assert client.get(version).json()["destroyTime"]
        assert client.post(f"{version}:restore").json()["state"] == "DISABLED"

    def test_restoring_a_live_version_is_rejected(self, client, crypto_key):
        response = client.post(f"{crypto_key}/cryptoKeyVersions/1:restore")
        assert response.status_code == 400

    def test_a_disabled_version_cannot_encrypt(self, client, crypto_key):
        client.patch(f"{crypto_key}/cryptoKeyVersions/1", json={"state": "DISABLED"})
        response = client.post(crypto_key + ":encrypt", json={"plaintext": _b64(b"x")})
        assert response.status_code == 400
        assert "not ENABLED" in response.json()["error"]["message"]


class TestSymmetricCryptography:
    def test_encrypt_decrypt_round_trip(self, client, crypto_key):
        plaintext = b"bonjour le cloud de confiance"
        encrypted = client.post(f"{crypto_key}:encrypt", json={"plaintext": _b64(plaintext)}).json()
        assert base64.b64decode(encrypted["ciphertext"]) != plaintext
        decrypted = client.post(
            f"{crypto_key}:decrypt", json={"ciphertext": encrypted["ciphertext"]}
        ).json()
        assert base64.b64decode(decrypted["plaintext"]) == plaintext
        assert decrypted["usedPrimary"] is True

    def test_ciphertext_is_authenticated(self, client, crypto_key):
        encrypted = client.post(f"{crypto_key}:encrypt", json={"plaintext": _b64(b"x")}).json()
        tampered = bytearray(base64.b64decode(encrypted["ciphertext"]))
        tampered[-1] ^= 0xFF
        response = client.post(f"{crypto_key}:decrypt", json={"ciphertext": _b64(bytes(tampered))})
        assert response.status_code == 400
        assert "Decryption failed" in response.json()["error"]["message"]

    def test_additional_authenticated_data_must_match(self, client, crypto_key):
        encrypted = client.post(
            f"{crypto_key}:encrypt",
            json={"plaintext": _b64(b"x"), "additionalAuthenticatedData": _b64(b"context-a")},
        ).json()
        wrong = client.post(
            f"{crypto_key}:decrypt",
            json={
                "ciphertext": encrypted["ciphertext"],
                "additionalAuthenticatedData": _b64(b"context-b"),
            },
        )
        assert wrong.status_code == 400

    def test_a_different_key_cannot_decrypt(self, client, key_ring, crypto_key):
        encrypted = client.post(f"{crypto_key}:encrypt", json={"plaintext": _b64(b"x")}).json()
        client.post(
            f"{BASE}/keyRings/{key_ring}/cryptoKeys?cryptoKeyId=key-2",
            json={"purpose": "ENCRYPT_DECRYPT"},
        )
        response = client.post(
            f"{BASE}/keyRings/{key_ring}/cryptoKeys/key-2:decrypt",
            json={"ciphertext": encrypted["ciphertext"]},
        )
        assert response.status_code == 400

    def test_malformed_base64_is_invalid_argument(self, client, crypto_key):
        response = client.post(f"{crypto_key}:encrypt", json={"plaintext": "not base64!!"})
        assert response.status_code == 400
        assert "base64" in response.json()["error"]["message"]


class TestAsymmetricCryptography:
    @pytest.fixture
    def signing_key(self, client, key_ring) -> str:
        client.post(
            f"{BASE}/keyRings/{key_ring}/cryptoKeys?cryptoKeyId=sign-1",
            json={"purpose": "ASYMMETRIC_SIGN"},
        )
        return f"{BASE}/keyRings/{key_ring}/cryptoKeys/sign-1/cryptoKeyVersions/1"

    def test_signature_verifies_against_the_published_public_key(self, client, signing_key):
        pem = client.get(f"{signing_key}/publicKey").json()["pem"]
        payload = b"a document to sign"
        signature = base64.b64decode(
            client.post(f"{signing_key}:asymmetricSign", json={"data": _b64(payload)}).json()[
                "signature"
            ]
        )
        public_key = serialization.load_pem_public_key(pem.encode())
        public_key.verify(
            signature, hashlib.sha256(payload).digest(), padding.PKCS1v15(), hashes.SHA256()
        )

    def test_signing_accepts_a_precomputed_digest(self, client, signing_key):
        digest = hashlib.sha256(b"payload").digest()
        response = client.post(
            f"{signing_key}:asymmetricSign", json={"digest": {"sha256": _b64(digest)}}
        )
        assert response.status_code == 200
        assert response.json()["algorithm"] == "RSA_SIGN_PKCS1_2048_SHA256"

    def test_signing_without_data_or_digest_is_rejected(self, client, signing_key):
        assert client.post(f"{signing_key}:asymmetricSign", json={}).status_code == 400

    def test_a_symmetric_key_cannot_sign(self, client, crypto_key):
        response = client.post(
            f"{crypto_key}/cryptoKeyVersions/1:asymmetricSign", json={"data": _b64(b"x")}
        )
        assert response.status_code == 400
        assert "not an asymmetric key" in response.json()["error"]["message"]


class TestIntEncodedEnums:
    """The generated clients ask for ``$alt=json;enum-encoding=int``.

    Handwritten HTTP always sends the enum name, so this is invisible to the rest of the suite
    — and it is what the conformance run caught first.
    """

    def test_purpose_and_protection_level_as_numbers(self, client, key_ring):
        response = client.post(
            f"{BASE}/keyRings/{key_ring}/cryptoKeys?cryptoKeyId=int-1",
            json={"purpose": 1, "versionTemplate": {"protectionLevel": 1, "algorithm": 1}},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["purpose"] == "ENCRYPT_DECRYPT"
        assert body["versionTemplate"]["algorithm"] == "GOOGLE_SYMMETRIC_ENCRYPTION"

    def test_an_hsm_protection_level_as_a_number_is_still_refused(self, client, key_ring):
        response = client.post(
            f"{BASE}/keyRings/{key_ring}/cryptoKeys?cryptoKeyId=int-2",
            json={"purpose": 1, "versionTemplate": {"protectionLevel": 2}},
        )
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["rule"] == "kms-protection-level"

    def test_an_asymmetric_purpose_as_a_number_generates_a_key_pair(self, client, key_ring):
        client.post(f"{BASE}/keyRings/{key_ring}/cryptoKeys?cryptoKeyId=int-3", json={"purpose": 5})
        version = f"{BASE}/keyRings/{key_ring}/cryptoKeys/int-3/cryptoKeyVersions/1"
        assert "BEGIN PUBLIC KEY" in client.get(f"{version}/publicKey").json()["pem"]

    def test_state_as_a_number(self, client, crypto_key):
        patched = client.patch(f"{crypto_key}/cryptoKeyVersions/1", json={"state": 2})
        assert patched.json()["state"] == "DISABLED"

    def test_an_unknown_enum_number_passes_through(self, client, key_ring):
        """The emulator does not need to know every value of an enum it merely echoes."""
        response = client.post(
            f"{BASE}/keyRings/{key_ring}/cryptoKeys?cryptoKeyId=int-4",
            json={"purpose": 1, "versionTemplate": {"algorithm": 9999}},
        )
        assert response.json()["versionTemplate"]["algorithm"] == "9999"

    def test_a_boolean_is_not_an_enum(self, client, key_ring):
        response = client.post(
            f"{BASE}/keyRings/{key_ring}/cryptoKeys?cryptoKeyId=int-5", json={"purpose": True}
        )
        assert response.status_code == 400


class TestS3nsRestrictions:
    @pytest.mark.parametrize("level", ["HSM", "HSM_SINGLE_TENANT", "EXTERNAL", "EXTERNAL_VPC"])
    def test_only_software_protection_exists(self, client, key_ring, level):
        key_id = "k-" + level.lower().replace("_", "-")
        response = client.post(
            f"{BASE}/keyRings/{key_ring}/cryptoKeys?cryptoKeyId={key_id}",
            json={"versionTemplate": {"protectionLevel": level}},
        )
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["rule"] == "kms-protection-level"

    def test_generate_random_bytes_is_refused(self, client):
        response = client.post(f"{BASE}:generateRandomBytes", json={"lengthBytes": 16})
        assert response.status_code == 400
        assert "Cloud HSM" in response.json()["error"]["message"]

    def test_a_google_cloud_region_is_refused(self, client):
        response = client.post(
            f"/cloudkms/v1/projects/{PROJECT}/locations/europe-west1/keyRings?keyRingId=x",
            json={},
        )
        assert response.status_code == 400
        assert response.json()["error"]["details"][0]["rule"] == "single-region"
