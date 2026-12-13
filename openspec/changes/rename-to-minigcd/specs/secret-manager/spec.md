# Spec Delta

## MODIFIED Requirements

### Requirement: Regional secrets use the global endpoint
Regional secrets SHALL be reachable on the same endpoint as global ones, because Cloud de Confiance has no regional Secret Manager endpoints. The generated Terraform provider block SHALL set `secret_manager_regional_custom_endpoint` to that endpoint.

#### Scenario: Terraform provider block
- **WHEN** `minigcd tf-provider` is run
- **THEN** `secret_manager_custom_endpoint` and `secret_manager_regional_custom_endpoint` are both present and point at the same emulated API
