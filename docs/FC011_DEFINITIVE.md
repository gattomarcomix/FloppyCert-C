# FC011 — Definitive implementation on FloppyCert-C

**Date:** 2026-12-24  
**Status:** Ready for end-to-end collaudo. Not yet closed.

## Delivered on FloppyCert-C
| Requirement | Implementation |
|-------------|----------------|
| 1. Early persist before API | `dispatched_at` written and persisted before dispatch call. Optimistic concurrency via content SHA. |
| 2. Unique request_id in workflow | DEV_TEST workflow receives `request_id` input; run title contains it. |
| 3. Reconcile UNCONFIRMED | Every pass re-examines `DISPATCHED_UNCONFIRMED` and `RUNNING`; promotes or receipts. |
| 4. API failure distinction | 4xx → revert to PENDING (certain rejection, retryable). 5xx/network → leave UNCONFIRMED (uncertain). |
| 5. Terminal result + receipt | On completion, state becomes PASS/FAIL and a receipt JSON is published under `registry/fc011_receipts/`. |
| 6. Real DEV_TEST | Dedicated workflow `fc011-devtest.yml` with `test` selector. Not silently replaced by R3. |
| 7. CERT reuses FC008 | CERT requests post `/fc008 poll` instead of dispatching a new certification workflow. |

## Collaudo blocked on
The two pending requests (`FORCE-PLAN001C-DEVTEST-001`, `FORCE-PLAN001D-CERT-001`) lack `sha`.  
PLAN 001.C and PLAN 001.D must resubmit with the candidate SHA before an end-to-end run can be observed.

## Closure criterion
End-to-end evidence: request_id + SHA + run_id + result + receipt.  
Code alone is not completion. Propagation to A/B/main waits for positive collaudo on C.
