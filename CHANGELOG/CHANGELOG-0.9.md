# v0.9.1

## Changes by Kind

### Bug Fix

- Merge the OpenSpec archive PR through the ruleset's admin bypass, so the archive run no longer fails while required checks are pending

# v0.9.0

## Changes by Kind

### Improvement

- Rename the project from minis3ns to minigcd: package, console script, image and compose service (breaking, no aliases)
- Rename `MINIS3NS_*` variables to `MINIGCD_*`, the control plane to `/_minigcd/*`, the state directory to `.minigcd` and the Terraform variable to `minigcd_endpoint`; emulated APIs, `s3nsapis.fr` domains and rule names are unchanged
- Add a migration list to the README
