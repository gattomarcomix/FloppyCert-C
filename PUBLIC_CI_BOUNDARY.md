# FloppyCert — public CI boundary

FloppyCert is a public, standalone runner diagnostic and a staging area for **explicitly approved, non-confidential** test material.

## Confidentiality boundary

- Do not copy source code, Git history, patches, archives, fixtures, logs, build outputs, credentials, or artifacts from any private repository.
- Do not use a public runner to check out a private repository or download private code using tokens or secrets.
- Do not publish private repository identifiers, commit mappings, internal branch names, or test details without explicit approval.
- Treat workflow logs, caches and uploaded artifacts as public information.
- Review each proposed file and its entire Git history for disclosure before committing.
- Changes to visibility or access permissions require separate explicit approval.

## What is currently certified

The public runner diagnostic checks only that a GitHub-hosted Ubuntu runner starts and executes basic shell/compiler commands. It **does not certify FloppyC** or its FULL/LIGHT/SQLite/ABI/sanitizer tests.

## Next gate

Before adding any real certification workflow, define a self-contained, publicly releasable test subject, verify its provenance and disclosure safety, and establish that the intended runner use complies with GitHub's applicable terms. Keep all private-source testing on an appropriately authorized private execution environment.

## Evidence contract

For each public test, record the workflow path, public commit SHA, run ID, runner label, job conclusion, and exact scope. Never infer private-code correctness from a public diagnostic pass.
