# essential-contacts Specification

## Purpose
Emulates Essential Contacts on projects, folders and organizations, with the notification
categories Cloud de Confiance documents.

## Requirements

### Requirement: Contacts are emulated
The emulator SHALL serve Essential Contacts v1 contacts under `projects/<p>/contacts`, `folders/<f>/contacts` and `organizations/<o>/contacts`: create, get, list, patch and delete. A contact SHALL read back with its email, categories and language tag, with `validationState: VALID`.

#### Scenario: Project contact round trip
- **WHEN** a client creates a contact on `projects/s3ns:demo-project` with categories `SECURITY` and `TECHNICAL` and language `fr`
- **THEN** `GET` on the returned name returns the same email, categories and language

### Requirement: Only the documented notification categories exist
The emulator SHALL accept `ALL`, `BILLING`, `LEGAL`, `PRODUCT_UPDATES`, `SECURITY`, `SUSPENSION` and `TECHNICAL`. It SHALL refuse any other category, `TECHNICAL_INCIDENTS` included, with the `contacts-category` rule, on create and on patch.

#### Scenario: Technical incidents
- **WHEN** a contact subscribes to `TECHNICAL_INCIDENTS`
- **THEN** the request fails with rule `contacts-category`

### Requirement: Project contacts name S3NS projects
The emulator SHALL apply `project-prefix` to the project of a project-level contact.

#### Scenario: Unprefixed project
- **WHEN** a contact is created on `projects/demo-project`
- **THEN** the request fails with rule `project-prefix`
