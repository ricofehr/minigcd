"""Cloud KMS v1 — with real cryptography.

This is the one new service that is not control-plane only. ``cryptography`` is already a
dependency (the local CA needs it), so ``encrypt`` really encrypts and ``asymmetricSign``
really signs, in the same spirit as BigQuery running queries on DuckDB. That matters for
anyone testing an envelope-encryption path: a stub that echoes the plaintext back as
"ciphertext" would let a broken key-rotation bug through, and a signature nobody can verify
tests nothing.

Key material lives in the state store beside the metadata, so a ``POST /_minis3ns/reset``
destroys it along with everything else. It is emulated key material for a local emulator, not
a secret — see the security note in the README.

Cloud de Confiance offers neither Cloud HSM nor EKM, which leaves ``SOFTWARE`` as the only
protection level: https://documentation.s3ns.fr/kms/docs/tpc-differences
"""

from __future__ import annotations

import base64
import hashlib
from typing import Any

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from ...domain.errors import AlreadyExists, FailedPrecondition, InvalidArgument, NotFound
from ...domain.names import validate_gce_name
from ..payload import as_dict, as_enum, as_str
from .base import IamPolicyMixin, ServiceDeps

KEY_RINGS = "kms_key_rings"
CRYPTO_KEYS = "kms_crypto_keys"
KEY_VERSIONS = "kms_key_versions"
KEY_MATERIAL = "kms_key_material"

PROTECTION_LEVEL = "SOFTWARE"
DEFAULT_PURPOSE = "ENCRYPT_DECRYPT"

PURPOSE_ALGORITHMS = {
    "ENCRYPT_DECRYPT": "GOOGLE_SYMMETRIC_ENCRYPTION",
    "ASYMMETRIC_SIGN": "RSA_SIGN_PKCS1_2048_SHA256",
    "ASYMMETRIC_DECRYPT": "RSA_DECRYPT_OAEP_2048_SHA256",
    "MAC": "HMAC_SHA256",
}

GCM_NONCE_BYTES = 12
"""AES-GCM standard nonce length. Prepended to the ciphertext so decrypt is self-contained."""

# Enum numbers, because ``google-cloud-kms`` asks for ``$alt=json;enum-encoding=int``. Only the
# values Cloud de Confiance can actually produce are listed; ``as_enum`` passes anything else
# through untranslated. See :func:`minis3ns.application.payload.as_enum`.
PURPOSE_BY_NUMBER = {
    1: "ENCRYPT_DECRYPT",
    5: "ASYMMETRIC_SIGN",
    6: "ASYMMETRIC_DECRYPT",
    7: "RAW_ENCRYPT_DECRYPT",
    9: "MAC",
}

PROTECTION_LEVEL_BY_NUMBER = {
    1: "SOFTWARE",
    2: "HSM",
    3: "EXTERNAL",
    4: "EXTERNAL_VPC",
    5: "HSM_SINGLE_TENANT",
}

STATE_BY_NUMBER = {
    1: "ENABLED",
    2: "DISABLED",
    3: "DESTROYED",
    4: "DESTROY_SCHEDULED",
}

ALGORITHM_BY_NUMBER = {
    1: "GOOGLE_SYMMETRIC_ENCRYPTION",
    2: "RSA_SIGN_PSS_2048_SHA256",
    5: "RSA_SIGN_PKCS1_2048_SHA256",
    6: "RSA_SIGN_PKCS1_3072_SHA256",
    7: "RSA_SIGN_PKCS1_4096_SHA256",
    8: "RSA_DECRYPT_OAEP_2048_SHA256",
    9: "RSA_DECRYPT_OAEP_3072_SHA256",
    10: "RSA_DECRYPT_OAEP_4096_SHA256",
    12: "EC_SIGN_P256_SHA256",
    13: "EC_SIGN_P384_SHA384",
    19: "AES_256_GCM",
    32: "HMAC_SHA256",
}


class CloudKmsService(IamPolicyMixin):
    """Use cases for cloudkms.s3nsapis.fr."""

    def __init__(self, deps: ServiceDeps):
        self.deps = deps

    # --- key rings ----------------------------------------------------------------------

    def create_key_ring(
        self, project_id: str, location: str, key_ring_id: str, payload: dict[str, Any]
    ) -> dict[str, Any]:
        del payload
        self.deps.parity.check_kms_location(location)
        validate_gce_name("key ring", key_ring_id)
        name = self._ring_name(project_id, location, key_ring_id)
        if self.deps.store.get(KEY_RINGS, name) is not None:
            raise AlreadyExists(f"KeyRing {name!r} already exists.")
        ring = {"name": name, "createTime": self.deps.clock.now_rfc3339()}
        self.deps.store.put(KEY_RINGS, name, ring)
        return ring

    def get_key_ring(self, name: str) -> dict[str, Any]:
        ring = self.deps.store.get(KEY_RINGS, name)
        if ring is None:
            raise NotFound(f"KeyRing {name!r} not found.")
        return ring

    def list_key_rings(self, parent: str) -> dict[str, Any]:
        rings = [ring for _, ring in self.deps.store.scan(KEY_RINGS, f"{parent}/keyRings/")]
        return {"keyRings": rings, "totalSize": len(rings)}

    # --- crypto keys --------------------------------------------------------------------

    def create_crypto_key(
        self, parent: str, crypto_key_id: str, payload: dict[str, Any], skip_initial: bool = False
    ) -> dict[str, Any]:
        self.get_key_ring(parent)
        validate_gce_name("crypto key", crypto_key_id)
        name = f"{parent}/cryptoKeys/{crypto_key_id}"
        if self.deps.store.get(CRYPTO_KEYS, name) is not None:
            raise AlreadyExists(f"CryptoKey {name!r} already exists.")

        purpose = as_enum(payload, "purpose", PURPOSE_BY_NUMBER, DEFAULT_PURPOSE)
        template = as_dict(payload, "versionTemplate")
        self.deps.parity.check_protection_level(
            as_enum(template, "protectionLevel", PROTECTION_LEVEL_BY_NUMBER) or None
        )
        algorithm = as_enum(template, "algorithm", ALGORITHM_BY_NUMBER) or PURPOSE_ALGORITHMS.get(
            purpose, PURPOSE_ALGORITHMS[DEFAULT_PURPOSE]
        )

        now = self.deps.clock.now_rfc3339()
        key = {
            "name": name,
            "purpose": purpose,
            "createTime": now,
            "labels": as_dict(payload, "labels"),
            "versionTemplate": {"protectionLevel": PROTECTION_LEVEL, "algorithm": algorithm},
            "destroyScheduledDuration": as_str(payload, "destroyScheduledDuration", "2592000s"),
        }
        if "rotationPeriod" in payload:
            key["rotationPeriod"] = as_str(payload, "rotationPeriod")
            key["nextRotationTime"] = as_str(payload, "nextRotationTime")
        if payload.get("importOnly"):
            key["importOnly"] = True
        self.deps.store.put(CRYPTO_KEYS, name, key)

        if not skip_initial:
            key["primary"] = self.create_crypto_key_version(name, {})
            self.deps.store.put(CRYPTO_KEYS, name, key)
        return key

    def get_crypto_key(self, name: str) -> dict[str, Any]:
        key = self.deps.store.get(CRYPTO_KEYS, name)
        if key is None:
            raise NotFound(f"CryptoKey {name!r} not found.")
        return key

    def list_crypto_keys(self, parent: str) -> dict[str, Any]:
        keys = [key for _, key in self.deps.store.scan(CRYPTO_KEYS, f"{parent}/cryptoKeys/")]
        return {"cryptoKeys": keys, "totalSize": len(keys)}

    def patch_crypto_key(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        key = self.get_crypto_key(name)
        for field in ("labels", "rotationPeriod", "nextRotationTime", "destroyScheduledDuration"):
            if field in payload:
                key[field] = payload[field]
        if "versionTemplate" in payload:
            template = as_dict(payload, "versionTemplate")
            self.deps.parity.check_protection_level(
                as_enum(template, "protectionLevel", PROTECTION_LEVEL_BY_NUMBER) or None
            )
            key["versionTemplate"] = {
                "protectionLevel": PROTECTION_LEVEL,
                "algorithm": as_enum(
                    template,
                    "algorithm",
                    ALGORITHM_BY_NUMBER,
                    key["versionTemplate"]["algorithm"],
                ),
            }
        self.deps.store.put(CRYPTO_KEYS, name, key)
        return key

    def update_primary_version(self, name: str, version_id: str) -> dict[str, Any]:
        key = self.get_crypto_key(name)
        key["primary"] = self.get_crypto_key_version(f"{name}/cryptoKeyVersions/{version_id}")
        self.deps.store.put(CRYPTO_KEYS, name, key)
        return key

    # --- key versions -------------------------------------------------------------------

    def create_crypto_key_version(self, parent: str, payload: dict[str, Any]) -> dict[str, Any]:
        key = self.get_crypto_key(parent)
        version_id = str(len(list(self.deps.store.scan(KEY_VERSIONS, f"{parent}/"))) + 1)
        name = f"{parent}/cryptoKeyVersions/{version_id}"
        algorithm = key["versionTemplate"]["algorithm"]
        now = self.deps.clock.now_rfc3339()
        version = {
            "name": name,
            "state": as_enum(payload, "state", STATE_BY_NUMBER, "ENABLED"),
            "protectionLevel": PROTECTION_LEVEL,
            "algorithm": algorithm,
            "createTime": now,
            "generateTime": now,
            "destroyScheduledDuration": key.get("destroyScheduledDuration", "2592000s"),
        }
        self.deps.store.put(KEY_VERSIONS, name, version)
        self._generate_material(name, key["purpose"], algorithm)
        return version

    def get_crypto_key_version(self, name: str) -> dict[str, Any]:
        version = self.deps.store.get(KEY_VERSIONS, name)
        if version is None:
            raise NotFound(f"CryptoKeyVersion {name!r} not found.")
        return version

    def list_crypto_key_versions(self, parent: str) -> dict[str, Any]:
        versions = [
            version
            for _, version in self.deps.store.scan(KEY_VERSIONS, f"{parent}/cryptoKeyVersions/")
        ]
        return {"cryptoKeyVersions": versions, "totalSize": len(versions)}

    def patch_crypto_key_version(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        version = self.get_crypto_key_version(name)
        state = as_enum(payload, "state", STATE_BY_NUMBER)
        if state:
            version["state"] = state
        self.deps.store.put(KEY_VERSIONS, name, version)
        return version

    def destroy_crypto_key_version(self, name: str) -> dict[str, Any]:
        version = self.get_crypto_key_version(name)
        version["state"] = "DESTROY_SCHEDULED"
        version["destroyTime"] = self.deps.clock.rfc3339_in(30 * 24 * 3600)
        self.deps.store.put(KEY_VERSIONS, name, version)
        return version

    def restore_crypto_key_version(self, name: str) -> dict[str, Any]:
        version = self.get_crypto_key_version(name)
        if version["state"] != "DESTROY_SCHEDULED":
            raise FailedPrecondition(
                f"CryptoKeyVersion {name!r} is {version['state']}, not DESTROY_SCHEDULED, so it "
                "cannot be restored."
            )
        version["state"] = "DISABLED"
        version.pop("destroyTime", None)
        self.deps.store.put(KEY_VERSIONS, name, version)
        return version

    # --- cryptographic operations -------------------------------------------------------

    def encrypt(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        """``name`` is a CryptoKey; the primary version does the work, as on real KMS."""
        key = self.get_crypto_key(name)
        version = self._primary_version(key)
        plaintext = _decode(payload, "plaintext")
        aad = _decode(payload, "additionalAuthenticatedData")

        secret = self._material(version["name"])
        nonce = hashlib.sha256(secret + plaintext + aad).digest()[:GCM_NONCE_BYTES]
        sealed = AESGCM(secret).encrypt(nonce, plaintext, aad or None)
        return {
            "name": version["name"],
            "ciphertext": base64.b64encode(nonce + sealed).decode(),
            "protectionLevel": PROTECTION_LEVEL,
            "ciphertextCrc32c": str(_crc32c(nonce + sealed)),
            "verifiedPlaintextCrc32c": "plaintextCrc32c" in payload,
            "verifiedAdditionalAuthenticatedDataCrc32c": (
                "additionalAuthenticatedDataCrc32c" in payload
            ),
        }

    def decrypt(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        key = self.get_crypto_key(name)
        version = self._primary_version(key)
        blob = _decode(payload, "ciphertext")
        aad = _decode(payload, "additionalAuthenticatedData")
        if len(blob) <= GCM_NONCE_BYTES:
            raise InvalidArgument("Decryption failed: the ciphertext is malformed.")

        secret = self._material(version["name"])
        try:
            plaintext = AESGCM(secret).decrypt(
                blob[:GCM_NONCE_BYTES], blob[GCM_NONCE_BYTES:], aad or None
            )
        except Exception as error:  # InvalidTag and friends are all the same to a caller
            raise InvalidArgument(
                "Decryption failed: the ciphertext, the additional authenticated data or the "
                "key is wrong."
            ) from error
        return {
            "plaintext": base64.b64encode(plaintext).decode(),
            "plaintextCrc32c": str(_crc32c(plaintext)),
            "protectionLevel": PROTECTION_LEVEL,
            "usedPrimary": True,
        }

    def get_public_key(self, name: str) -> dict[str, Any]:
        version = self.get_crypto_key_version(name)
        private_key = self._private_key(name)
        pem = private_key.public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        return {
            "name": name,
            "pem": pem.decode(),
            "algorithm": version["algorithm"],
            "protectionLevel": PROTECTION_LEVEL,
            "pemCrc32c": str(_crc32c(pem)),
        }

    def asymmetric_sign(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        version = self.get_crypto_key_version(name)
        digest = _sign_digest(payload)
        private_key = self._private_key(name)
        if isinstance(private_key, rsa.RSAPrivateKey):
            signature = private_key.sign(digest, padding.PKCS1v15(), hashes.SHA256())
        else:
            signature = private_key.sign(digest, ec.ECDSA(hashes.SHA256()))
        return {
            "name": name,
            "signature": base64.b64encode(signature).decode(),
            "signatureCrc32c": str(_crc32c(signature)),
            "protectionLevel": PROTECTION_LEVEL,
            "verifiedDigestCrc32c": "digestCrc32c" in payload,
            "algorithm": version["algorithm"],
        }

    def asymmetric_decrypt(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.get_crypto_key_version(name)
        private_key = self._private_key(name)
        if not isinstance(private_key, rsa.RSAPrivateKey):
            raise InvalidArgument(f"CryptoKeyVersion {name!r} is not an RSA decryption key.")
        try:
            plaintext = private_key.decrypt(
                _decode(payload, "ciphertext"),
                padding.OAEP(
                    mgf=padding.MGF1(algorithm=hashes.SHA256()),
                    algorithm=hashes.SHA256(),
                    label=None,
                ),
            )
        except Exception as error:
            raise InvalidArgument("Decryption failed: the ciphertext is wrong.") from error
        return {
            "plaintext": base64.b64encode(plaintext).decode(),
            "plaintextCrc32c": str(_crc32c(plaintext)),
            "protectionLevel": PROTECTION_LEVEL,
        }

    def generate_random_bytes(self) -> dict[str, Any]:
        """Refused outright: the method exists only on HSM keys, and there are none."""
        self.deps.parity.check_random_bytes()
        return {"data": ""}

    def list_locations(self, project_id: str) -> dict[str, Any]:
        """``global`` is real here — it exists but contains only ``u-france-east1``."""
        region = self.deps.universe.region
        return {
            "locations": [
                {
                    "name": f"projects/{project_id}/locations/{location}",
                    "locationId": location,
                    "displayName": location,
                }
                for location in (region, "global")
            ]
        }

    # --- helpers ------------------------------------------------------------------------

    def _ring_name(self, project_id: str, location: str, key_ring_id: str) -> str:
        return f"projects/{project_id}/locations/{location}/keyRings/{key_ring_id}"

    def _primary_version(self, key: dict[str, Any]) -> dict[str, Any]:
        primary = key.get("primary")
        if not primary:
            raise FailedPrecondition(
                f"CryptoKey {key['name']!r} has no primary version, so it cannot encrypt or "
                "decrypt."
            )
        version = self.get_crypto_key_version(primary["name"])
        if version["state"] != "ENABLED":
            raise FailedPrecondition(
                f"CryptoKeyVersion {version['name']!r} is {version['state']}, not ENABLED."
            )
        return version

    def _generate_material(self, version_name: str, purpose: str, algorithm: str) -> None:
        """Derive or generate the version's key material and store it.

        Symmetric material is derived deterministically from the version name so that a
        persisted emulator (``MINIS3NS_PERSIST``) can still decrypt what it encrypted before a
        restart — the state store round-trips JSON, and raw AES bytes do not survive that.
        """
        if purpose in ("ENCRYPT_DECRYPT", "MAC"):
            self.deps.store.put(KEY_MATERIAL, version_name, {"kind": "symmetric"})
            return
        if algorithm.startswith("EC_SIGN"):
            private_key: Any = ec.generate_private_key(ec.SECP256R1())
        else:
            private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        pem = private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
        self.deps.store.put(KEY_MATERIAL, version_name, {"kind": "asymmetric", "pem": pem.decode()})

    def _material(self, version_name: str) -> bytes:
        record = self.deps.store.get(KEY_MATERIAL, version_name)
        if record is None or record["kind"] != "symmetric":
            raise InvalidArgument(
                f"CryptoKeyVersion {version_name!r} is not a symmetric encryption key."
            )
        return hashlib.sha256(f"minis3ns-kms-{version_name}".encode()).digest()

    def _private_key(self, version_name: str) -> Any:
        record = self.deps.store.get(KEY_MATERIAL, version_name)
        if record is None or record["kind"] != "asymmetric":
            raise InvalidArgument(
                f"CryptoKeyVersion {version_name!r} is not an asymmetric key; create the key "
                "with purpose ASYMMETRIC_SIGN or ASYMMETRIC_DECRYPT."
            )
        return serialization.load_pem_private_key(record["pem"].encode(), password=None)


def _decode(payload: dict[str, Any], field: str) -> bytes:
    """Read a base64 ``bytes`` field, as proto3 JSON encodes it."""
    raw = payload.get(field)
    if raw is None or raw == "":
        return b""
    if not isinstance(raw, str):
        raise InvalidArgument(f"Field {field!r} must be a base64 string.")
    try:
        return base64.b64decode(raw, validate=True)
    except Exception as error:
        raise InvalidArgument(f"Field {field!r} is not valid base64.") from error


def _sign_digest(payload: dict[str, Any]) -> bytes:
    """Accept either ``digest.sha256`` or the raw ``data`` the newer clients send."""
    digest = payload.get("digest")
    if isinstance(digest, dict):
        for algorithm in ("sha256", "sha384", "sha512"):
            if digest.get(algorithm):
                return _decode(digest, algorithm)
    if payload.get("data"):
        return hashlib.sha256(_decode(payload, "data")).digest()
    raise InvalidArgument("Either 'digest' or 'data' is required to sign.")


_CRC32C_POLYNOMIAL = 0x82F63B78
_CRC32C_TABLE = []
for _byte in range(256):
    _value = _byte
    for _ in range(8):
        _value = (_value >> 1) ^ (_CRC32C_POLYNOMIAL if _value & 1 else 0)
    _CRC32C_TABLE.append(_value)


def _crc32c(data: bytes) -> int:
    """CRC32C (Castagnoli), which KMS attaches to every payload as an integrity check.

    ``zlib.crc32`` is the wrong polynomial, and the ``crc32c`` package is not a dependency;
    the table above is eight lines and removes the need for one.
    """
    crc = 0xFFFFFFFF
    for byte in data:
        crc = (crc >> 8) ^ _CRC32C_TABLE[(crc ^ byte) & 0xFF]
    return crc ^ 0xFFFFFFFF
