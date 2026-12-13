# Spec Delta

## MODIFIED Requirements

### Requirement: Container image runtime
The published container image SHALL run on the `python:3.14-slim` base and pass its health check.

#### Scenario: Image health
- **WHEN** the image is built and started
- **THEN** `/_minigcd/health` answers 200
