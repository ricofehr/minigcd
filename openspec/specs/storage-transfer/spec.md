# storage-transfer Specification

## Purpose
Emulates Storage Transfer Service jobs and agent pools as Cloud de Confiance offers them:
Cloud Storage, POSIX and agent-based S3-compatible sources, on a schedule, never event-driven.

## Requirements

### Requirement: Transfer jobs and agent pools are emulated
The emulator SHALL serve Storage Transfer v1 `transferJobs` (create, get, list, patch, and deletion by setting status `DELETED`) and `projects/<p>/agentPools` (create, get, list, patch, delete). Resources SHALL read back as sent. No data SHALL be copied.

#### Scenario: Scheduled bucket-to-bucket job
- **WHEN** a client creates a transfer job from a Cloud Storage source to a Cloud Storage sink with a schedule
- **THEN** `GET transferJobs/<name>?projectId=<p>` returns the same spec and schedule with status `ENABLED`

#### Scenario: Agent pool
- **WHEN** a client creates agent pool `onprem` with a bandwidth limit
- **THEN** `GET` returns the pool in state `CREATED` with the same limit

#### Scenario: Deleting a job
- **WHEN** a client patches a job's status to `DELETED`
- **THEN** the job no longer appears in the project's list

### Requirement: Only Cloud Storage, POSIX and agent-based S3-compatible sources exist
The emulator SHALL refuse, with the `transfer-source` rule, a job whose source is Azure Blob Storage (`azureBlobStorageDataSource`), a URL list (`httpDataSource`) or agentless Amazon S3 (`awsS3DataSource`). The error for Amazon S3 SHALL point to an S3-compatible source through an agent pool.

#### Scenario: Azure source
- **WHEN** a job is created with `transferSpec.azureBlobStorageDataSource`
- **THEN** the request fails with rule `transfer-source`

#### Scenario: Agentless Amazon S3
- **WHEN** a job is created with `transferSpec.awsS3DataSource`
- **THEN** the request fails with rule `transfer-source`

### Requirement: Event-driven transfers are unavailable
The emulator SHALL refuse, with the `transfer-event-driven` rule, a job that sets `eventStream`, on create and on patch.

#### Scenario: Event stream
- **WHEN** a job is created with `eventStream.name` set
- **THEN** the request fails with rule `transfer-event-driven`

### Requirement: Transfer resources name S3NS projects
The emulator SHALL apply `project-prefix` to the `projectId` of every transfer job and agent pool.

#### Scenario: Unprefixed project
- **WHEN** a job is created with `projectId: demo-project`
- **THEN** the request fails with rule `project-prefix`
