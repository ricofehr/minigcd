# v0.7.0

## Changes by Kind

### Improvement

- Follow the October 2026 S3NS differences pages: accept C4 and A3 High machine types, Spot VMs, Partner Interconnect, NPM and remote/virtual Artifact Registry repositories, and the documented VPC-SC services
- Refuse a VPC-SC perimeter that lists Service Usage, which S3NS no longer restricts (breaking)
- Catalogue ten new S3NS products as planned: enabling them succeeds and their calls answer 501
- Support the Terraform Google provider 8, Python 3.12 to 3.15 and a `python:3.14-slim` image
