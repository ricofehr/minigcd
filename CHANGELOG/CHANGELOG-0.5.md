# v0.5.0

## Changes by Kind

### Improvement

- Add two hardened three-tier example deployments as Terraform modules (small: one VM, HTTP load balancer, Cloud SQL; large: scale set, HTTPS with Cloud Armor, Cloud SQL replica, GKE Autopilot, Pub/Sub) and a script that applies either and fails on drift
- Close fourteen fidelity gaps the examples found, among them instance templates by numeric id, unmanaged instance groups, Cloud SQL read replicas and Private Service Connect, GKE private clusters, Pub/Sub dead-letter and CMEK, and Resource Manager v1 project IAM
