"""Local certificate authority for transparent mode.

Transparent mode serves ``https://storage.s3nsapis.fr`` from localhost so unmodified
application code runs untouched. That needs a certificate the client trusts, which means a
locally generated CA — kept in the state directory and never leaving the machine.
"""

from __future__ import annotations

import datetime
import ipaddress
import os
from dataclasses import dataclass
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

CA_VALIDITY_DAYS = 3650
LEAF_VALIDITY_DAYS = 825
KEY_SIZE = 2048


@dataclass(frozen=True)
class CertificatePaths:
    ca_certificate: Path
    ca_key: Path
    server_certificate: Path
    server_key: Path

    @classmethod
    def under(cls, directory: Path) -> CertificatePaths:
        return cls(
            ca_certificate=directory / "minis3ns-ca.crt",
            ca_key=directory / "minis3ns-ca.key",
            server_certificate=directory / "minis3ns-server.crt",
            server_key=directory / "minis3ns-server.key",
        )

    @property
    def all_exist(self) -> bool:
        return all(
            path.exists()
            for path in (self.ca_certificate, self.ca_key, self.server_certificate, self.server_key)
        )


def ensure_certificates(directory: Path, api_domain: str) -> CertificatePaths:
    """Generate the CA and a wildcard leaf for ``*.<api_domain>`` if not already present."""
    directory.mkdir(parents=True, exist_ok=True)
    paths = CertificatePaths.under(directory)
    if paths.all_exist:
        return paths

    ca_key, ca_certificate = _build_ca(api_domain)
    server_key, server_certificate = _build_leaf(api_domain, ca_key, ca_certificate)

    _write_key(paths.ca_key, ca_key)
    _write_certificate(paths.ca_certificate, ca_certificate)
    _write_key(paths.server_key, server_key)
    _write_certificate(paths.server_certificate, server_certificate)
    return paths


def _build_ca(api_domain: str) -> tuple[rsa.RSAPrivateKey, x509.Certificate]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=KEY_SIZE)
    subject = x509.Name(
        [
            x509.NameAttribute(NameOID.COMMON_NAME, "minis3ns local CA"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "minis3ns"),
        ]
    )
    now = datetime.datetime.now(datetime.timezone.utc)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=CA_VALIDITY_DAYS))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                key_cert_sign=True,
                crl_sign=True,
                key_encipherment=False,
                content_commitment=False,
                data_encipherment=False,
                key_agreement=False,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        # OpenSSL 3 refuses to verify a chain whose CA has no Subject Key Identifier.
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        # The README tells users to install this CA in their system trust store, so constrain
        # it to the S3NS domain: an unconstrained root would be a universal MITM certificate
        # if the key ever leaked off the machine.
        .add_extension(
            x509.NameConstraints(
                permitted_subtrees=[x509.DNSName(f".{api_domain}"), x509.DNSName("localhost")],
                excluded_subtrees=None,
            ),
            critical=True,
        )
        .sign(key, hashes.SHA256())
    )
    return key, certificate


def _build_leaf(
    api_domain: str, ca_key: rsa.RSAPrivateKey, ca_certificate: x509.Certificate
) -> tuple[rsa.RSAPrivateKey, x509.Certificate]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=KEY_SIZE)
    now = datetime.datetime.now(datetime.timezone.utc)
    names: list[x509.GeneralName] = [
        x509.DNSName(f"*.{api_domain}"),
        x509.DNSName(api_domain),
        x509.DNSName("localhost"),
        x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
    ]
    certificate = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"*.{api_domain}")]))
        .issuer_name(ca_certificate.subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=LEAF_VALIDITY_DAYS))
        .add_extension(x509.SubjectAlternativeName(names), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]), critical=False
        )
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False
        )
        .sign(ca_key, hashes.SHA256())
    )
    return key, certificate


def _write_key(path: Path, key: rsa.RSAPrivateKey) -> None:
    """Create the file already restricted rather than chmod-ing it afterwards.

    ``write_bytes`` then ``chmod`` leaves the key world-readable for the moment in between,
    which matters on a shared host.
    """
    material = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.TraditionalOpenSSL,
        encryption_algorithm=serialization.NoEncryption(),
    )
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(material)


def _write_certificate(path: Path, certificate: x509.Certificate) -> None:
    path.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
