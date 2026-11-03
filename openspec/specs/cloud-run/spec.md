# cloud-run Specification

## Purpose
Emulates Cloud Run v2 services, jobs and executions as Cloud de Confiance offers them, and
refuses the Cloud Run features the S3NS Cloud Run differences page lists as unavailable.

## Requirements

### Requirement: Cloud Run services and jobs are emulated
The emulator SHALL serve the Cloud Run v2 API for services and jobs: create, get, list, patch and delete, plus getIamPolicy, setIamPolicy and testIamPermissions. Mutations SHALL return a long-running operation that is already done and carries the resource. The resource SHALL read back with the fields the client sent.

#### Scenario: Service round trip
- **WHEN** a client creates service `web` in `projects/s3ns:demo-project/locations/u-france-east1` with a container image and Direct VPC egress
- **THEN** the operation is `done: true`, and `GET` on the service returns the image, the VPC access settings and a `uri`

#### Scenario: Job IAM binding
- **WHEN** a client sets an IAM policy granting `roles/run.invoker` on a job
- **THEN** `getIamPolicy` on that job returns the binding

### Requirement: Service URLs are deterministic S3NS URLs
A service's `uri` and `urls` SHALL use the form `https://<service>-<project-number>.<region>.s3nsrun.fr`, the only URL form Cloud de Confiance issues.

#### Scenario: URL of a created service
- **WHEN** service `web` is created in project `s3ns:demo-project`
- **THEN** its `uri` ends in `.u-france-east1.s3nsrun.fr` and starts with `https://web-`

### Requirement: Running a job records a succeeded execution
`jobs/<job>:run` SHALL create an execution that has already succeeded, with as many tasks as the job template asks for, and SHALL NOT run any container. Executions SHALL be listable and readable under the job.

#### Scenario: Run a job
- **WHEN** a client calls `:run` on a job whose template has `taskCount: 2`
- **THEN** the returned operation is done, and the execution listed under the job reports 2 succeeded tasks

### Requirement: Cloud Run has no GPUs
The emulator SHALL refuse, with the `run-accelerator` rule, a service or job whose template sets a node-selector accelerator or a `nvidia.com/gpu` resource limit.

#### Scenario: GPU on a service
- **WHEN** a service template sets `nodeSelector.accelerator: nvidia-l4`
- **THEN** the request fails with rule `run-accelerator`

### Requirement: Only the second-generation execution environment exists
The emulator SHALL refuse, with the `run-execution-environment` rule, a template whose `executionEnvironment` is `EXECUTION_ENVIRONMENT_GEN1`. An unset value and `EXECUTION_ENVIRONMENT_GEN2` SHALL be accepted.

#### Scenario: First-generation environment
- **WHEN** a job template sets `executionEnvironment: EXECUTION_ENVIRONMENT_GEN1`
- **THEN** the request fails with rule `run-execution-environment`

### Requirement: VPC access goes through Direct VPC egress only
The emulator SHALL refuse, with the `run-vpc-egress` rule, a template whose `vpcAccess` names a Serverless VPC Access `connector`. A template with no VPC access SHALL be accepted on its own, since Direct VPC egress is only needed to reach a VPC.

#### Scenario: Connector
- **WHEN** a service template sets `vpcAccess.connector`
- **THEN** the request fails with rule `run-vpc-egress`

#### Scenario: Direct VPC egress
- **WHEN** a service template sets `vpcAccess.networkInterfaces` with a network and subnetwork
- **THEN** the service is created

### Requirement: Identity-Aware Proxy is unavailable on Cloud Run
The emulator SHALL refuse, with the `run-iap` rule, a service with `iapEnabled: true`.

#### Scenario: IAP on a service
- **WHEN** a service is created with `iapEnabled: true`
- **THEN** the request fails with rule `run-iap`

### Requirement: Binary Authorization is unavailable on Cloud Run
The emulator SHALL refuse, with the `run-binary-authorization` rule, a service or job that sets `binaryAuthorization` with a policy or `useDefault: true`.

#### Scenario: Binary Authorization on a job
- **WHEN** a job is created with `binaryAuthorization.useDefault: true`
- **THEN** the request fails with rule `run-binary-authorization`

### Requirement: Service names are at most 50 characters
The emulator SHALL refuse, with the `run-service-name` rule, a service id longer than 50 characters.

#### Scenario: Long service name
- **WHEN** a service is created with a 51-character `serviceId`
- **THEN** the request fails with rule `run-service-name`

### Requirement: Cloud Run resources live in the S3NS region
The emulator SHALL apply `single-region` to the location of every Cloud Run service and job, and `project-prefix` to its project.

#### Scenario: Other region
- **WHEN** a service is created in `locations/europe-west9`
- **THEN** the request fails with rule `single-region`
