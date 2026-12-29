# v0.3.1

## Changes by Kind

### Bug Fix

- Collapse a doubled version segment in request paths, so the provider's Cloud Monitoring requests reach the emulator
- Serve the Resource Manager v1 project lifecycle that `google_project` calls (create, update, delete, operation polling), with the v1 field shapes
- Add a documentation page per emulated service, each with Terraform and curl examples verified against a live emulator

# v0.3.0

## Changes by Kind

### Improvement

- Emulate every remaining product of the Cloud de Confiance catalog: Cloud KMS (real AES-GCM and signatures), Cloud SQL, Artifact Registry, Cloud DNS, Service Directory, Organization Policy, Access Context Manager, BigQuery Reservation, Access Transparency, Lakehouse and the API Discovery Service
- Serve Load Balancing, Cloud Armor, Cloud NGFW, Cloud Router/NAT, Cloud VPN and Cloud Interconnect on the Compute Engine API, where the provider actually sends them
- Add twenty-four parity rules, one per restriction documented on each product's differences page
- Answer global load balancer routes with a parity error instead of a 404
