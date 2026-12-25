# FC011 — Public Remote Execution v1.1

Date: 2026-12-23
Authority: LINE 0
Applicability: all LINEs, PLANs, integration chats and FloppyCert infrastructure.
References: Rev.2, FCP v1.19, FC008, FC010, GATE_APPLICABILITY, IHR.
Priority: P0 — enabling infrastructure for development.

## 1. Binding architectural principle

FloppyCert is the exclusive remote execution infrastructure of FloppyC.

Every operation that requires compilation or execution must be commissionable by Instant chats to the runners of the public FloppyCert repositories.

Project operation must not depend on a local chat environment, private FloppyC runners, additional credits, or manual user intervention.

## 2. Responsibility split

| Repository | Responsibility |
|------------|----------------|
| FloppyC | Private sources, tests, missions, development and integration branches |
| FloppyChat | Requests, manifests, communications, results and receipts |
| FloppyCert-A | Remote execution Group A |
| FloppyCert-B | Remote execution Group B |
| FloppyCert-C | Remote execution Group C |
| FloppyCert | Coordination, supervision and central certification |

No further repositories are authorized for FC011.

## 3. Execution services

Two logically independent services.

### DEV_TEST
On-request execution for development chats: full or partial builds, single regressors, unit and functional tests, differential GCC, ASan/UBSan, deterministic profiling, targeted benchmarks, reproducibility checks.

A DEV_TEST is a permanent independent diagnostic service under FCP v1.19 section 12.1, not an official certification. Active selectors require a declared owner, purpose, lifecycle and exact-SHA execution contract in `config/fc011_selectors.json`. Retirement requires no active dependency and preservation of historical evidence.

### CERT
Official certification under FCP: R3, full SAN, paired PERF, mandatory functional matrices, candidate qualification.

No existing gate is removed, reduced or weakened.

## 4. Service independence

DEV_TEST and CERT must be commissionable and executable independently.
A PERF certification in progress must not prevent a functional or diagnostic test, except for actual runner capacity limits.
Deduplication operates on the single request. Distinct tests on the same SHA must not be suppressed.

## 5. Request protocol

A remote test is commissioned by a structured manifest with at least:
- unique request id
- requesting chat
- repository and branch
- exact SHA
- service: DEV_TEST or CERT
- test or suite id
- execution configuration
- timeout
- expected results and artifacts

An authorized `/fc008 poll` wakes the competent worker after publication. FC011 processes explicit requests before FC008 automatic discovery. CERT dispatches exact-SHA gates directly; paired PERF preserves its declared parent SHA. No owner-token comment dispatch or alternative mode is supported.

## 6. Automatic evidence return

Every request produces a structured response for the requesting chat: request id, SHA actually executed, run id and URL, build outcome, test outcome, exit code, diagnostic logs, counters and measures, artifacts if any, error classification.

States: PENDING, RUNNING, PASS, FAIL, INFRA_FAIL, CANCELLED.

No request ends without a persistent receipt. FC010 covers failures including those before steps start.

`process` must not move a request to RUNNING without a verified run_id. Persist dispatch reservations before API calls; distinguish accepted, partial and unconfirmed dispatch. Existing gate runs require evidence acquisition before any redispatch. Terminal receipts are immutable.

## 7. Elimination of private-runner dependence

New tests must not be commissioned to private FloppyC runners.
Existing private workflows must be censused, classified and transferred to the competent public workers.
Redundant private workflows are disabled only after functional equivalence of the public replacement is verified.
No necessary test is eliminated during migration.

## 8. Security and confidentiality

Source transfer uses the protected mechanism already adopted by FloppyCert.
Publication of private sources, credentials, reserved artifacts, or logs that expose proprietary code is forbidden.
DEV_TEST requests respect these constraints in full.

## 9. Operational discipline

Chats focus on their canonical missions. Without a local environment they commission the required tests to FloppyCert, analyse the results and correct the code from the received evidence.

Forbidden: declaring PASS for unexecuted tests; confusing a static check with a functional check; repeating infrastructure failures indiscriminately; local alternatives that bypass FC011.

An infrastructure error is not automatically a product regression.
GATE_APPLICABILITY and OWN / RECEIVED / NOT_RECEIVED remain binding.

## 10. Acceptance

FC011 is operational when an Instant chat commissions a single remote test, the public worker acquires the exact SHA, the source is compiled, the test is actually executed, the result is returned automatically, a negative test produces usable diagnostics, DEV_TEST and CERT proceed independently, every necessary private workflow has a verified public equivalent, no reserved source is exposed, and no additional credit is consumed.

## 11. Implementation status

- Canonical directive: this file
- Normative reference: FCP v1.11 section 12
- Request registry: `registry/fc011_requests.json` (hub and each worker)
- Helper: `tools/fc011_remote_exec.py` (process)
- Poller step: processes pending requests and records receipts
- Workers: Group A/B/C hold the directive, registry and helper
- Responsible: FloppyCert under LINE 0
- Conformity: LINE 7
- Distribution: FloppyChat broadcast

Current boundary: direct CERT dispatch and DEV_TEST are implemented. Fleet verification, historical gate acquisition, controlled selector retirement, failure classification and private workflow census remain open. FCP v1.19 is the sole normative authority; this document describes its implementation.
