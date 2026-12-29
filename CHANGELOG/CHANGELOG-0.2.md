# v0.2.0

## Changes by Kind

### Improvement

- Emulate Compute Engine: instances, Hyperdisk disks, snapshots, images, machine/disk/accelerator types, VPC networks, subnetworks, firewalls, routes, addresses, instance templates, managed instance groups and operations
- Emulate GKE Autopilot clusters, their operations and server config (control plane only, no Kubernetes API behind a cluster)
- Add nine parity rules for the S3NS hardware restrictions (machine series, Hyperdisk Balanced only, H100 only, no Arm, Spot, Confidential VMs or default network), each naming the alternative
- Add an OpenTofu fixture that applies the whole stack and checks that the next plan is empty
