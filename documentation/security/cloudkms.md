# Cloud Key Management Service

> **Endpoint** `cloudkms.s3nsapis.fr` · **Version** `v1` · **Local root** `/cloudkms/v1/`
> **Terraform** `kms_custom_endpoint` · **gcloud** `api_endpoint_overrides/cloudkms`

## What it is

Cloud KMS holds cryptographic keys and performs operations with them, so key material never
leaves the service. Keys live in key rings; each key has versions; a version does the
encrypting, decrypting or signing. It is also what backs customer-managed encryption keys
(CMEK) for other services.

## On Cloud de Confiance

- **`SOFTWARE` is the only protection level** (`kms-protection-level`). Multi-tenant Cloud HSM,
  single-tenant Cloud HSM and EKM over internet are all unavailable, so `HSM`,
  `HSM_SINGLE_TENANT`, `EXTERNAL` and `EXTERNAL_VPC` are refused. Most Google Cloud examples
  and most compliance templates specify `HSM`, so this is the restriction you will hit first.
- **Cloud KMS Autokey is unavailable**, because it requires HSM keys.
- **`generateRandomBytes` is not supported**, for the same reason.
- **Key tracking and key usage tracking are unavailable**, and the Cloud KMS Inventory API is
  inaccessible — so you cannot ask "what is this key protecting?".
- **Locations:** `u-france-east1` and `global`. The `global` location exists but contains only
  `u-france-east1`. Other multi-regions are unsupported.
- **CMEK integration covers a subset of services** — check the product list before assuming a
  service can use your key.

Source: <https://documentation.s3ns.fr/kms/docs/tpc-differences>

## In minis3ns

Implemented: key rings, crypto keys, key versions, IAM, `updatePrimaryVersion`, `destroy` and
`restore` with the real scheduled-destruction states, and the cryptographic operations
`encrypt`, `decrypt`, `asymmetricSign`, `asymmetricDecrypt` and `getPublicKey`.

**This is the one service where the cryptography is real.** `cryptography` was already a
dependency, so:

- `encrypt` performs AES-GCM and `decrypt` reverses it — a tampered ciphertext or the wrong
  additional authenticated data fails, rather than round-tripping;
- `asymmetricSign` produces a signature that **verifies against the PEM returned by
  `getPublicKey`**, using real RSA or EC keys.

That matters for anyone testing an envelope-encryption path: a stub that echoed the plaintext
back as "ciphertext" would pass a shape test and still let a broken key-rotation bug through.

> **The keys are not protected.** Symmetric key material is derived deterministically from the
> key version's resource name — so anyone who knows the name can decrypt — and asymmetric
> private keys sit in the state store in plaintext. That is deliberate, so a persisted emulator
> can still decrypt what it encrypted before a restart. **Never encrypt anything real with it**,
> and never move a ciphertext it produced somewhere that matters. minis3ns is a development
> tool, not a key management service.

Key material is destroyed by `POST /_minis3ns/reset` along with everything else.

## Terraform

```hcl
resource "google_kms_key_ring" "main" {
  name     = "docs-keyring"
  location = "u-france-east1"
}

resource "google_kms_crypto_key" "data" {
  name     = "docs-key"
  key_ring = google_kms_key_ring.main.id

  version_template {
    algorithm        = "GOOGLE_SYMMETRIC_ENCRYPTION"
    protection_level = "SOFTWARE"
  }
}
```

`protection_level = "HSM"` fails with `kms-protection-level`. To exercise the real
cryptography after applying:

```bash
K=localhost:4599/cloudkms/v1/projects/s3ns:docs-demo-project/locations/u-france-east1/keyRings/docs-keyring/cryptoKeys/docs-key
CT=$(curl -s -X POST "$K:encrypt" -d "{\"plaintext\":\"$(printf 'bonjour' | base64)\"}" | jq -r .ciphertext)
curl -s -X POST "$K:decrypt" -d "{\"ciphertext\":\"$CT\"}" | jq -r .plaintext | base64 -d
```
