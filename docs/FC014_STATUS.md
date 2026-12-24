# FC014 — Federated Full Regression Execution

**Status:** Implementation on FloppyCert-C. Not yet operative.  
**Date:** 2026-12-24  
**Protocol:** FCP v1.16

## Delivered
- Workflow `fc014-full-regression.yml` with four parallel jobs:
  - J1 LINEAR OFF
  - J2 LINEAR ON
  - J3 BYTECODE OFF
  - J4 BYTECODE ON
- Fifth aggregation job that fails if any job is missing
- Exact SHA checkout and verification
- `request_id` propagated for unambiguous association
- Ready for FC011 CERT integration (dispatchable via workflow_dispatch)

## Not yet done
- Real suite execution (current jobs are structural placeholders)
- FC013 invocation with real evidence
- End-to-end collaudo with a qualifiable candidate
- Negative verification (missing/failed/cancelled jobs)
- Persistent receipts
- Propagation to FloppyCert, FloppyCert-A, FloppyCert-B

## Closure criterion
FC014 is not operative until:
- Real full-matrix execution
- Positive FC013 validation on a qualifiable candidate
- Negative verification
- Persistent verifiable receipts

Code publication alone does not constitute completion.
