"""Transparent-mode certificates."""

from __future__ import annotations

import ssl
from pathlib import Path

from cryptography import x509

from minis3ns.infrastructure import tls

API_DOMAIN = "s3nsapis.fr"


class TestCertificates:
    def test_generation_creates_a_ca_and_a_wildcard_leaf(self, tmp_path: Path):
        paths = tls.ensure_certificates(tmp_path, API_DOMAIN)
        assert paths.all_exist

        leaf = x509.load_pem_x509_certificate(paths.server_certificate.read_bytes())
        names = leaf.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        assert f"*.{API_DOMAIN}" in names.get_values_for_type(x509.DNSName)
        assert "localhost" in names.get_values_for_type(x509.DNSName)

    def test_the_chain_verifies_under_openssl(self, tmp_path: Path):
        """OpenSSL 3 rejects a chain missing Subject/Authority Key Identifier extensions."""
        paths = tls.ensure_certificates(tmp_path, API_DOMAIN)
        context = ssl.create_default_context(cafile=str(paths.ca_certificate))
        context.load_cert_chain(str(paths.server_certificate), str(paths.server_key))

        ca = x509.load_pem_x509_certificate(paths.ca_certificate.read_bytes())
        leaf = x509.load_pem_x509_certificate(paths.server_certificate.read_bytes())
        assert ca.extensions.get_extension_for_class(x509.SubjectKeyIdentifier)
        assert leaf.extensions.get_extension_for_class(x509.AuthorityKeyIdentifier)
        assert leaf.issuer == ca.subject

    def test_the_private_key_is_not_world_readable(self, tmp_path: Path):
        paths = tls.ensure_certificates(tmp_path, API_DOMAIN)
        assert paths.ca_key.stat().st_mode & 0o077 == 0

    def test_generation_is_idempotent(self, tmp_path: Path):
        first = tls.ensure_certificates(tmp_path, API_DOMAIN).ca_certificate.read_bytes()
        second = tls.ensure_certificates(tmp_path, API_DOMAIN).ca_certificate.read_bytes()
        assert first == second

    def test_the_ca_is_name_constrained(self, tmp_path: Path):
        """Users are told to trust this CA system-wide, so it must not be able to sign
        certificates for anything outside the S3NS domain."""
        paths = tls.ensure_certificates(tmp_path, API_DOMAIN)
        ca = x509.load_pem_x509_certificate(paths.ca_certificate.read_bytes())
        constraints = ca.extensions.get_extension_for_class(x509.NameConstraints)
        permitted = constraints.value.permitted_subtrees
        assert x509.DNSName(f".{API_DOMAIN}") in permitted
        assert constraints.critical
