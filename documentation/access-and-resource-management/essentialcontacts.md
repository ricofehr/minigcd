# Essential Contacts

> **Endpoint** `essentialcontacts.s3nsapis.fr` · **Version** `v1` · **Local root** `/essentialcontacts/v1/`
> **Terraform** `essential_contacts_custom_endpoint` · **gcloud** `api_endpoint_overrides/essentialcontacts`

## What it is

The people the cloud provider notifies about a project, folder or organization: security
bulletins, billing, legal notices, suspensions and technical announcements. Each contact is an
email address, a language and the categories it subscribes to.

## On Cloud de Confiance

- The categories are `ALL`, `BILLING`, `LEGAL`, `PRODUCT_UPDATES`, `SECURITY`, `SUSPENSION`
  and `TECHNICAL`. Google Cloud's `TECHNICAL_INCIDENTS` is not offered, and is refused with
  `contacts-category`.
- Project ids carry the `s3ns:` prefix, as everywhere (`project-prefix`).
- Essential Contacts is one of the twenty services a VPC Service Controls perimeter can
  restrict, though it is not on the products page.

Source: <https://documentation.s3ns.fr/resource-manager/docs/managing-notification-contacts>

## In minis3ns

Implemented: contacts on `projects/<p>`, `folders/<f>` and `organizations/<o>` (create, get,
list, patch with `updateMask`, delete). A contact reads back with `validationState: VALID`.
The category rule runs on create and on patch.

**Nothing is ever sent**, and `:sendTestMessage` and `:compute` are not implemented.

## Terraform

### Validate against minis3ns

```hcl
resource "google_essential_contacts_contact" "security" {
  parent                              = "projects/s3ns:docs-demo-project"
  email                               = "secops@example.fr"
  language_tag                        = "fr"
  notification_category_subscriptions = ["SECURITY", "TECHNICAL"]
}
```

### Provision on S3NS

The same resource, unchanged.
