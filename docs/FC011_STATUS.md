# FC011 — Federated execution status

Date: 2026-12-25
Normative reference: FCP v1.19 and FC011_PUBLIC_REMOTE_EXECUTION.md.

## Historical scope
FC011 v1 closure (2026-12-24) covered initial dispatch and request tracking, not selector-specific execution or live end-to-end evidence.

## Current implementation
- CERT and DEV_TEST are distinct services.
- DEV_TEST uses the dedicated fc011-devtest.yml workflow and exact SHA.
- Shared selector catalog, admission, queue validation, execution contracts and specialized scripts are deployed on all four nodes.
- Node profiles still constrain eligible selectors and source policy.
- Universal workflow candidate passed legacy compatibility regression on all four nodes (runs 51849268465, 51849273893, 51849278657, 51849283324).

## Deployment checkpoint
- Central pilot activated at b0dbd404; post-activation R3 and FC011 regression runs 51849476557 and 51849476629 passed.
- A/B/C retain legacy workflow wrappers pending pilot evidence.
- Pilot smoke manifest delivered through LINE 0 in FloppyChat commit b075086d.
- Live DEV_TEST receipt not yet acquired at this checkpoint.

## Acceptance boundary
Regression PASS is not live DEV_TEST evidence. Complete pilot admission, dispatch and persistent receipt before further activation. Preserve authorization, exact SHA, diagnostic evidence and independent CERT operation. Dynamic node allocation remains a subsequent phase.
