# FloppyCert — Federated Certification Protocol (FCP) v1.22 — R5 operational restart

**Status:** Normative operating contract; implementation coverage is explicitly recorded below.  
**Base version:** 2026-12-25. Amendment effective on authorized publication.
**Authority:** User-approved federated workflow. This document governs certification requests, result handling, corrective ownership and recertification. It does **not** authorize uncontrolled merges, promotion, or bypass of project gates. Only controlled hierarchical alignment (§5A) and LINE 0 central integration under §5B are authorized within their respective scopes.  
**Canonical location:** `gattomarcomix/FloppyCert/docs/FEDERATED_CERTIFICATION_PROTOCOL.md`. FloppyChat transports notifications and handoffs, but is **not** the authoritative definition of this protocol.

## 1. Actors and authority

- **Producers:** LINE 1–7 and PLAN 001/002 participants own changes on their respective branches.
- **Federated integrators:** LINE 0.A (core/executors), LINE 0.B (platform/native), LINE 0.C (ABI/FFI) assemble selective candidates and request certification of their **integrated** SHA.
- **LINE 0:** exclusive authority for central integration and promotion. A FloppyCert PASS does not perform or authorize promotion.
- **LINE 7:** accountable federated coordination owner for cross-branch correction propagation, documentation, dependency tracking and handoffs; no authority to modify another owner's source, merge or promote.
- **FloppyCert:** independent runner and evidence producer. It does not own source fixes.
- **FloppyChat:** append-only notification channel; its messages do not automatically awaken chat sessions.


## 1A. Foundational principle — Problem ownership and solution sharing 

§1A and the historical spelling §1A designate the same binding rules within FCP. This section governs corrective ownership throughout this protocol, including routing tables and failure notifications. This principle governs how the federation handles defects, regressions and anomalies. It is normative.

**Four operational rules:**

1. **Whoever detects a problem solves it or delegates it downward.** Detection creates ownership. The detector does not hand the problem upward as a request for the superior to solve it.
2. **Whoever has no competent subordinates solves it autonomously.** A leaf owner (LINE or PLAN with no further delegation path) must produce the fix itself.
3. **Solutions propagate upward for integration and downward for acquisition and reuse.** A fix committed by an owner is offered to integrators (up) and made available to sibling branches (down) so the federation reuses it rather than re-implementing.
4. **Horizontal communications serve collaboration, not transfer of responsibility.** Peer-to-peer messages may coordinate, share diagnostics or request intake of an existing fix. They do not move ownership.

**Reporting remains mandatory.** Anomalies must be recorded (outbox, issue, evidence). Reporting is not a request to a superior to resolve the anomaly. The hierarchy distributes problems; the federation shares solutions.

**Consequence:** A chat that receives a binding `{GATE}_FAIL` or detects a defect must either produce a corrective SHA or explicitly delegate to a competent subordinate. Escalating to LINE 0 or LINE 7 solely to have them solve the problem is a protocol violation.

Only corrective assignments travel downward. Evidence, mandatory alerts and status may travel in any required direction. If the mandate does not cover editing the affected branch, retain ownership, prepare a reproducible test and proposed patch within authorized scope, and request intake by the authorized maintainer. Record HOLD for any missing permission. Never cross a branch boundary to satisfy this rule. Share a verified fix with its source SHA, evidence and applicability both upward and downward.


**Clarification (2026-12-24):** Whoever detects a regression is responsible for the fix. Detection creates ownership. The detector solves or delegates downward. Escalating solely for a superior to solve is a protocol violation unless no competent owner exists.


### 1A.1 Regression ownership

Whoever detects a regression is responsible for the fix.

- Detection creates ownership.
- The detector must produce a corrective SHA, or explicitly delegate to a named competent subordinate, or document that no competent owner exists and request LINE 0 designation.
- Escalating solely for a superior to solve the regression is a protocol violation unless no competent owner exists.
- The fix propagates upward for integration and downward for reuse.
- Continuing other productive work while a detected regression remains unowned is a protocol violation.

This rule applies to BUILD, SAN, PERF and any other gate failure or anomaly discovered by a chat.

## 2. Canonical cycle

1. Producer commits a change to its own FloppyC branch and records full 40-hex commit SHA, branch and scope.
2. FloppyCert detects the SHA through the public repository poller or an authorized manual request. No FloppyC private-repository runner is required.
3. FloppyCert records the exact source SHA and runs the requested **named gate**. A request accepted by GitHub is `REQUESTED`, **not** `PASS`.
4. Result is one of `PASS`, `FAIL`, `NOT_RUN`, `BLOCKED`, or `IN_PROGRESS`, scoped to one SHA and gate. Evidence includes run URL and diagnostics.
5. On `FAIL`, the submitting chat must inspect the result at its **next turn**, determine root cause and assign exactly one corrective owner. Apply §1A to delegation and out-of-scope intake.
6. Owner corrects on its own branch and publishes a **new commit SHA**, a short change manifest, and a link to the original failure. The original SHA remains immutable.
7. FloppyCert requests certification of the new SHA; owner inspects the new result. Repeat until the required gate passes or a documented blocker remains.
8. Federated integrator selectively acquires the certified fix and requests certification of the **new integrated SHA**. An owner-branch PASS does not automatically certify an integrated candidate.
9. LINE 0 considers promotion only when all required gates are independently satisfied for the exact promoted candidate.

### State transitions

`NEW_SHA -> REQUESTED -> IN_PROGRESS -> PASS | FAIL | BLOCKED | NOT_RUN`

`FAIL -> OWNER_ASSIGNED -> FIX_COMMITTED(new SHA) -> REQUESTED(new SHA)`

`PASS(R3) -> eligible for next required gates`, **not** `PROMOTED`.

`BLOCKED` and `NOT_RUN` are never interpreted as PASS. An unchanged SHA is not a correction. Failed results remain in history even after a later PASS.

## 3. Mandatory result and corrective handoff

Every gate result should carry:

| Field | Requirement |
|---|---|
| `schema_version` | `1` |
| `source_repository`, `source_branch`, `source_sha` | Full provenance, immutable SHA |
| `gate`, `toolchain` | Exact tested scope (e.g. `R3_GCC_BUILD`, GCC version) |
| `status` | PASS / FAIL / NOT_RUN / BLOCKED / IN_PROGRESS |
| `run_id`, `run_url` | Auditable GitHub Actions evidence |
| `diagnostic` | First blocking error; file/line where available; no fabricated diagnosis |
| `owner` | Exactly one accountable correction owner on FAIL, or `UNASSIGNED` pending triage |
| `parent_failed_sha`, `fix_sha` | Required when reporting a correction |
| `requested_at`, `completed_at` | UTC timestamps, when known |

Do not publish secrets or tokens in reports. FloppyChat may carry a short result and run URL; the authoritative evidence remains the GitHub Actions run/artifacts. FloppyChat append-only messages must be deduplicated by message ID.

## 4. Owner routing

- First inspect the **actual failing file and dependency**, not only the branch name.
- When LINE 6 is a competent subordinate, its defect in an integrated candidate goes to LINE 6; LINE 0.B / PLAN 002.B re-integrates and re-tests after its fix.
- If ownership is disputed or shared, LINE 7 coordinates and LINE 0 clarifies branch authority without taking over the fix. One owner is accountable for each failure.
- Distinct failures may progress independently; a failure in one unit does not invalidate unrelated PASS evidence.
- Maximum two diagnosis turns without a new SHA or new CI evidence before mandatory status reporting and a documented corrective action under §1A.

## 5. LINE 7 — Federated correction propagation coordinator (v1.2)

LINE 7 MUST, when activated and presented with new certification evidence or a shared fix, maintain the operational dependency matrix: failing gate and exact SHA, diagnostic fingerprint, single corrective owner, fix commit SHA, branches requiring intake, responsible integrators, resulting integrated SHA, certification run URLs and unresolved HOLDs. The matrix is coordination state, not a second normative protocol or a substitute for FloppyCert evidence.

For a repeated failure or shared correction, LINE 7 MUST:

1. Verify the actual source and logs and distinguish **fix absent** from **fix present but candidate not re-certified**. Do not infer branch ancestry from a matching file alone.
2. Identify one corrective owner for each defect. Where the fix already exists, request **intake**, not duplicate implementation. Report disputed scope to LINE 0 for authority clarification only.
3. Notify each affected federated integrator or common-base custodian through concise, append-only FloppyChat inbox messages with the fix SHA, affected branch, required action and evidence links. This is an operational handoff, not a normative FCP amendment.
4. Track each new integrated SHA and its own FloppyCert gate results. Owner-branch PASS or another group's PASS does not certify the recipient branch.
5. Report outstanding HOLDs, PASS/FAIL/NOT_RUN and dependencies to LINE 0; never recommend promotion on R3 alone or erase failed historical evidence.
6. Record stale handoffs or disputed scope and apply §1A rather than spending unlimited analysis turns; follow the existing two-turn diagnostic limit where applicable.

**Authority boundary:** LINE 7 coordinates and documents; owner LINE/PLAN commits source fixes; federated integrators acquire fixes and certify their candidates; LINE 0 alone decides central promotion. FloppyChat messages do not wake chat sessions. Automatic fingerprint correlation, inbox routing, dependency tracking and session activation are **not implemented** merely by assigning this role; until tooling exists, LINE 7 performs the work when activated.

**Worked case (2026-12-19):** LINE 6 fix `9d5eb093b03b5799925f983f457ea2c44f8f4807` replaces deprecated `ATOMIC_VAR_INIT` in `winapi/src/wprivate.c`. The corrected file is present on `line/6-winapi` and `ci/group-b-platform-native`; it was absent on `ci/group-a-core-executors`, `ci/group-c-abi-ffi` and `ci/fci-common-base` at inspection. LINE 7 coordinates intake with 0.A, 0.C and the common-base custodian, then tracks **new** SHA-pinned R3 runs; no repeated LINE 6 implementation and no promotion by inference.

## 5A. Hierarchical alignment — LINE to PLAN 001.x (v1.9 / FC009)

**Rule (normative as of v1.9):** Alignment is hierarchical. Every LINE MUST be aligned to the certified baseline of its reference PLAN 001.x.

**Authorized mechanism (v1.9):** A controlled merge of a certified PLAN baseline SHA onto subordinate LINE branches is authorized and may be automated, subject to the following constraints:

1. The PLAN baseline must have a successful R3 (and any other required gates for the integration scope) before the merge is offered.
2. FC009 detects the new certified SHA and posts a short notice (issue #1 and/or FloppyChat) identifying the PLAN, the SHA, and the subordinate LINEs.
3. The merge is performed as a non-fast-forward merge commit on the LINE branch (or equivalent merge via the GitHub API). The merge commit message must reference the PLAN SHA and the FCP version.
4. If the merge produces conflicts, it is aborted. The LINE owner is notified and remains responsible for resolution. No force-push of a conflicted state is permitted.
5. After a successful merge, FC008 is triggered to certify the new LINE SHA.
6. The original LINE commits are preserved in the history. The merge is reversible by the LINE owner.
7. This authorization does **not** extend to promotion, to merges between arbitrary branches, or to silent force-pushes.

**Canonical dependencies** (unchanged from v1.8):

- PLAN 001.A / 001.B (Group A) ← LINE 1, LINE 2, LINE 4
- PLAN 001.C / 001.D (Group C) ← (integration scope for ABI/FFI and certification)
- Group B (LINE 3, 5, 6) align to their respective PLAN 001 or group integration baseline as designated by LINE 0.

**Operational cycle (updated):**
1. PLAN 001.x integrates and certifies a new baseline SHA.
2. FC009 detects it and notifies.
3. Controlled merge is applied to subordinate LINE branches (or aborted on conflict).
4. FC008 certifies the resulting LINE SHA.
5. LINEs resume development on the new baseline.

No LINE may continue indefinitely developing on a baseline superseded by its reference PLAN.

## 5B. Incremental PLAN promotion to the central R33 baseline (v1.15)

LINE 0 alone decides and executes central integration and promotion. PLAN owners may submit a coherent, independently testable and reversible change as soon as it is ready. Unrelated unfinished work on a PLAN branch does not block it. Preserve the existing federated route through the responsible PLAN 002 integrator. This procedure grants no new branch rights and does not change FC009.

- **PACK** is the ordinary unit. Include the smallest complete change, its tests and every required dependency absent from the pinned central base.
- **PICK** is a PACK containing one autonomous commit. A clean cherry-pick alone proves neither independence nor correctness.
- **FULL** is periodic whole-candidate integration for convergence or inseparable changes. It is independent of FC013 FULL coverage, which remains mandatory for promotion in every mode.

### Submission and decision

1. Reuse the existing DELIVERY and evidence references. Record a unique package ID and revision, mode, owner, source repository and branch, full source HEAD, ordered full commit SHAs, central target branch and base SHA, prerequisites, affected interfaces, tests, gate evidence and rollback plan. No additional approval tier. Existing submissions retain their history. Complete missing fields before selection.
2. The integrator checks source ancestry, dependency closure, prior intake including equivalent patches, and reversibility. Never split an ABI change from required consumers or omit a prerequisite to evade a failed gate. Hold ambiguous or conflicting packages and their dependents. Apply §1A to corrections.
3. LINE 0 checks its mandate and base under §11 and builds an isolated candidate from the current authorized central base. Apply only the declared changes in order, preserving source-to-result SHA mapping. Record conflict resolutions as reviewed changes in a new revision. Never experiment directly on the baseline.
4. Independent packages may share a candidate. Record its ordered package list and exact SHA. On failure, isolate by splitting along dependency boundaries and rebuild each surviving candidate. A failing combination cannot be promoted. Revalidate each changed SHA. An unchanged, unrelated package may remain queued.
5. Require all applicable FCP gates including R3, SAN, PERF and FC013 FULL with verified receipts for the exact final candidate and required configurations. Prior PLAN results cannot certify a different SHA. Missing, stale, failed or incomplete required evidence means HOLD. Apply existing deduplication rules only to identical evidence keys.
6. Immediately before publication recheck target HEAD against the pinned base. On drift rebuild and recertify. Use a guarded non-forced update to the exact certified commit. If the integration method produces a new merge SHA, certify that SHA before promotion. Verify remote HEAD and record the decision, previous and resulting SHAs, package mapping and receipts. Only then report PROMOTED and distribute the verified result up and down under §1A.
7. For regression after promotion, freeze dependent intake, revert affected changes in reverse dependency order on a fresh candidate, apply the same gates and record the corrective SHA linked to the original promotion. No reset or force push.

This is an operational procedure using existing handoffs. Publication does not install a queue, select commits automatically or authorize an unattended promotion.

## 6. Gate semantics

- **R3:** private-source checkout by exact SHA, package integrity roundtrip and real-source GCC build as configured in `.github/workflows/floppyc-private-pilot.yml`. R3 PASS is **not** FULL/LIGHT/ABI/SQLite/SAN or dual-GCC certification.
- **Further gates:** FULL, LIGHT, ABI, SQLite E2E, sanitizer and applicable domain-specific gates require separately implemented jobs, named evidence and their own PASS for the exact candidate.
- **PERF (v1.12):** required further gate for any candidate considered for promotion. The method is the group C method, identical on FloppyCert and FloppyCert-A/B/C.
  - Paired measurement of the exact parent and the exact candidate. TREE is disabled. No silent fallback.
  - Threshold remains **5%**. A per-cell regression above 5% is a hard FAIL only when the same-binary A/A control on that cell is within 5%.
  - Each batch must accumulate at least 1.0 second. Baseline and candidate run the same number of iterations. Raw samples are retained.
  - If A/A noise exceeds 5%, the measurement is unreliable and is not a product regression.
  - A SHA that already has a PASS in `verification/perf/<sha>` is not re-run. A FAIL is not treated as already certified.
  - That SHA cannot be promoted until a subsequent fixing SHA is re-certified under the threshold.
  - No performance improvement is required. Absence of a PERF run on a promotion candidate is a blocker.
- **SAN (ASan+UBSan) (v1.7):**
  - **Required for integration chats** (LINE 0.A / 0.B / 0.C and any federated integrator preparing a candidate for LINE 0). A sanitizer error or leak is a hard FAIL. Absence of a SAN run on an integration candidate is a blocker. That SHA cannot be promoted until a subsequent fixing SHA obtains a clean SAN result.
  - **Optional for development chats** (LINE 1–7 and PLAN producers working on their own branches). When a development chat elects to run SAN, a leak or sanitizer error is still a hard FAIL for that SHA. Absence of the run on a pure development SHA is non-blocking.
- **Toolchain policy (v1.3):** A successful real-source build on the GCC toolchain supplied by the active GitHub Actions FloppyCert runner is sufficient for the **compiler-version dimension of R3**. Record the actual compiler version and language mode (for example GCC 15.2, `-std=gnu17`). GCC 14.2, dual-GCC, or another unavailable compiler is an **optional compatibility extension**, never a promotion blocker solely because it was not run. Do not claim compatibility with an untested compiler. A genuine failure on the active required toolchain remains blocking for that gate. This change does not waive independent functional, regression, safety or domain-specific gates applicable to the candidate.
- No certification of NO_FP, token/tree, WIN034 or FFI030 is implied by an R3 PASS.
- No modification of `sqlite3.c` or `.expect` is authorized by this protocol.
- No automatic promotion. Controlled hierarchical baseline merges (v1.9) are the sole authorized exception to the no-merge rule.

## 7. Transport and execution

**Implemented as of v1.0:**
- FloppyCert and FloppyCert-A/B/C each schedule one federated poller every five minutes (offsets 1/2/3/4 respectively) on main. Worker pollers also run on changes to their own workflow on main. Manual start is available.
- The first eligible branch in priority and name order owns a shared SHA. Group A handles LINE 1/2/4 and PLAN 001.A/B. Group B handles LINE 3/5/6. Group C handles PLAN 001.C/D. Named group branches follow their group. Remaining eligible branches stay central.
- Each poller reads all four public R3 histories before dispatch. Remote matches block dispatch. The scan covers up to 2,000 runs per repository. This is not an atomic lock across changing branch snapshots or direct dispatches. Use the owning poller for new requests and verify the source SHA in the producer repository.
- Worker R3 suppresses compiler output and does not upload raw build logs. D024 and CI-B006 remain central. Worker evidence verification must use the actual producer repository.
- `tools/federated_poller.py` enumerates eligible LINE/PLAN/federated branches using read access to private FloppyC, requests up to four previously unseen SHA-pinned R3 jobs per polling run and consults recent run history for deduplication.
- `.github/workflows/floppyc-private-pilot.yml` accepts exact SHA and produces an R3 result on public FloppyCert runners.
- Federated directive and initial failure handoff have been published on FloppyChat.

**Not yet implemented / not to be claimed as operational:**
- Automatic structured result artifact per gate with full schema above.
- Automatic FloppyCert -> FloppyChat inbox publication and owner routing.
- Automatic chat-session activation or autonomous source fixes.
- Full required certification matrix, automatic gate aggregation or promotion.
- Persistent, unbounded SHA deduplication: the current poller inspects bounded GitHub run history; old SHA requests may recur after history falls outside the scan.
- Guaranteed five-minute start: GitHub scheduled workflows can be delayed or skipped; backlog is bounded to four dispatches per run.
- FC011 DEV_TEST runner dispatch: the request and receipt path is operational; a public runner is not started until a run_id exists. process must not claim RUNNING without one.
- Private FloppyC workflow transfer: censused in registry/fc011_private_workflow_census.json; disable only after public equivalence is verified.

**Implemented and no longer future:**
- FC009 hierarchical detection and incremental alignment (IHR).
- Authorized writes under §11.
- FC011 request/receipt cycle with public outbox receipts.
- Retention and quarantine on public outboxes.

### FC008 — LINE and PLAN delivery (v1.6)

After verifying a real source commit and publishing the private SHA manifest on FloppyChat, the delivering LINE or PLAN must wake the owning public poller. No FloppyC Action, synthetic commit or direct R3 dispatch. Check for existing R3 evidence or a request for this exact SHA across all four histories first. Skip already requested SHAs. For shared SHAs follow the first eligible branch rule above.

Use the GitHub connector add_comment_to_issue as gattomarcomix on issue #1 of exactly one gattomarcomix repository (FloppyCert-A for A, FloppyCert-B for B, FloppyCert-C for C, FloppyCert otherwise). Match the actual branch using tools/federated_poller.py, including ci/group-, ci/plan002- and ci/fci- group prefixes. Send only `/fc008 poll` once. Never include a private identifier or source. Only newly created owner comments qualify. Do not edit or repeat the comment.

Verify a subsequent issue_comment run of floppycert-federated-poller.yml on main and the discover-and-dispatch job. Record comment URL, poller run ID and outcome privately. A wake-up may coalesce with another request. Verify the separate R3 run ID and exact source SHA before claiming build success. If unavailable, skipped, ambiguous or blocked, report FC008_PENDING with cause on FloppyChat and rely on FC007 scheduled recovery. Never bypass FC001. During rollout a repository is enabled only after its guarded workflow is present on main.

## 8. Evidence example (2026-12-19)

| Candidate | R3 | Run |
|---|---|---|
| `ci/group-a-core-executors` `7dc13bed4505532647a88597d9575700a3403e9a` | FAIL | https://github.com/gattomarcomix/FloppyCert/actions/runs/50505981817 |
| `ci/group-b-platform-native` `9a906f914641240ed06c365a7411da08b1668694` | PASS | https://github.com/gattomarcomix/FloppyCert/actions/runs/50505986658 |
| `ci/group-c-abi-ffi` `670aa96c30d338731842f1abb5a98e648e454955` | FAIL | https://github.com/gattomarcomix/FloppyCert/actions/runs/50505991227 |
| `ci/fci-common-base` `03ffaf3fdb79a61b282c3c0873caf1d3645c9a4f` | FAIL | https://github.com/gattomarcomix/FloppyCert/actions/runs/50505995815 |

The common-base build failed at `winapi/src/wprivate.c:10` on `ATOMIC_VAR_INIT`; initial corrective owner LINE 6, integration follow-up LINE 0.B / PLAN 002.B. This is a gate-specific diagnosis, not evidence that other failures have the same cause.

## 9. Change control

**Single source of truth:** all normative changes, additions, corrections and exceptions to the federated certification process MUST first be written to this FCP document in FloppyCert and published in a versioned Git commit. FloppyChat MUST NOT reproduce or maintain parallel normative specifications; it carries **only a short update notice** with FCP version, canonical document URL, commit SHA and an instruction to read the revised protocol. Detailed rationale, changed requirements and migration instructions belong in FCP and its changelog, not in the notification.

**Publication sequence:** (1) edit FCP; (2) increment its version and append a changelog entry; (3) commit to FloppyCert; (4) post only the update notice to FloppyChat; (5) at their next turn, LINE/PLAN participants read the canonical updated FCP before taking further action. A FloppyChat discussion or an individual chat's inference cannot silently alter this contract. Tooling must be compared against this document; discrepancies are tracked as implementation gaps rather than assumed complete.

## 9A. FC001–FC005 acceptance and real-FAIL triage (v1.4)

**Operational acceptance:** FC001 deduplication, FC002 SHA/R3 state registry,
FC003 sanitized triage and artifact inspector, FC004 manual targeted triage,
and FC005 workflow trigger policy are published on FloppyCert `main`.
Acceptance evidence: regression runs `50599826309`, `50600115911`,
and `50600184370` all SUCCESS. FC004 synthetic acceptance is documented
at `docs/fc004-synthetic-acceptance.md`; workflow inventory and resource
controls at `docs/fc005-workflow-audit.md`.

**Scope of proof:** synthetic FC004 tests validate mocked failure metadata,
compiler-error classification, ZIP bounds and negative identity cases.
They do **not** prove the end-to-end manual GitHub workflow on a real FAIL.
FC004 is authorized for operational use now; its first actual invocation on
a failed R3 run must be recorded with the FC004 run ID, source SHA, status
and sanitized outcome. A failed or HOLD result is an implementation gap,
not a reason to fabricate PASS or block unrelated development.

**Historical real-FAIL evidence available:** R3 run `50516525882` on
`bf841f8c0b63ebabf1ec4d3f0a552eacfc7e0701` failed in
`winapi/src/wprivate.c` at `ATOMIC_VAR_INIT`; checkout and SHA
verification passed. Artifact `floppyc-r3-build-log` was present.
Historical runs `50516538409` (0.C) and `50516544238` (Common Base)
also have build artifacts. These findings do **not** establish current
branch failure or authorize duplicate fixes. Consult newer SHA and
LINE 6's existing fix before assigning corrective work.

**Cost and safety:** the federated poller remains the only scheduled
workflow on `main`; FC004 is manual-only. No synthetic private-source
compilation is required merely to close FC001–FC005. Trigger policy
regressions must run on any workflow definition change. Do not delete
legacy workflows without dependency evidence. Neither R3 PASS nor
synthetic triage PASS substitutes for required functional gates.

**Coordination:** LINE 7 records first-real-FAIL FC004 results and routes
only new actionable defects through the existing FAIL -> owner -> fix SHA
-> integrated SHA -> gate chain. FloppyChat carries short notifications,
not a duplicate normative protocol.


## 6A. Binding gate failure notifications (v1.10)

When a gate fails on a SHA belonging to a LINE branch, the poller posts a binding notification on issue #1 of the owning FloppyCert repository:

```
{GATE}_FAIL
branch: <line-branch>
sha: <sha>
run_id: <run-id>
reason: <gate> gate failed
BINDING: the LINE must work on this failure before any other objective.
```

Gates covered: `BUILD` (R3), `SAN`, `PERF`.

**Rule:** A LINE that receives a `{GATE}_FAIL` notification MUST address that failure before undertaking any other productive work. The notification is an order. Continuing other objectives while a binding FAIL is open is a protocol violation.

The LINE resolves the failure by publishing a new SHA that obtains a PASS on the same gate, then requests recertification via FC008.



## 11. Authorized Git changes

Use the current verifiable owner instruction or a valid delegated assignment. Identify the actor, exact repository, explicit branch and permitted changes. A specific owner decision supersedes stale chat assignments within that scope. Stop if authority is unclear. No registry update, separate approval chain, token in the chat runtime or mandatory BG001 report is needed. An authenticated connector is sufficient.

Read the branch tip once and check the affected paths at that revision. Reuse trusted evidence for the same immutable objects. Publish only the reviewed delta with an atomic comparison against that exact branch tip (expectedHeadOid or equivalent). Never force, omit the branch, use a file SHA alone as a branch lease, or retry on a new tip without reviewing it. On uncertain outcome, reconcile before any further write.

Verify the resulting commit, parent, exact changed paths, modes and contents, and its membership in the intended branch. If the branch advanced, verify ancestry and current affected paths. Stop on mismatch. Report the commit and verification result or the specific blocker. Contain any unauthorized write and notify the responsible maintainer privately.

This replaces BG001 for all LINEs, PLANs and integration chats. It grants no new promotion or dispatch authority. Machine identities, automation-specific authorization, WESTA, evidence, queue and lease fencing, certification gates and PUBLIC_CI_BOUNDARY remain mandatory.

## 12. FC011 — Public Remote Execution (v1.11)

Normative. FloppyCert is the exclusive remote execution infrastructure of FloppyC. Every compilation or execution must be commissionable to the public FloppyCert runners. Project operation must not depend on a local chat environment, private FloppyC runners, additional credits, or manual user intervention.

Two independent services:
- `DEV_TEST`: on-request builds, regressors, unit and functional tests, differential GCC, ASan/UBSan, profiling, targeted benchmarks. Not a certification.
- `CERT`: official R3, full SAN, paired PERF, mandatory matrices, qualification.

No existing gate is removed, reduced or weakened. DEV_TEST and CERT proceed independently. Deduplication is per request, not per SHA.

### 12.1 Permanent diagnostic service and selector lifecycle (v1.19)

DEV_TEST is a permanent official FC011 diagnostic service, not an experimental certification mode or a competing CERT implementation. Its purpose is to obtain bounded, reproducible evidence for development, regression isolation and corrective work without commissioning an unnecessary complete certification.

A DEV_TEST PASS is evidence only for the declared test and exact source SHA. It never substitutes for R3, full SAN, paired PERF, FC013 FULL coverage or any other applicable promotion requirement. A DEV_TEST FAIL must distinguish product failure from infrastructure failure; neither a missing run nor an infrastructure error proves a product regression.

Each selector must have a declared purpose, responsible owner, reproducible execution contract and explicit scope. The selector catalog distinguishes stable reusable selectors from temporary mission-specific selectors. Temporary selectors are retired when their mission is complete and no active request depends on them, or promoted to the stable catalog when repeated demonstrated utility justifies retention. Retirement preserves historical requests, receipts and evidence. Unsupported selectors fail closed; no silent substitution is permitted.

Selector policy and availability are declarative configuration, not repository-name branches in shared worker code. Exact source SHA, run identity, applicable workflow revision and actual outcome remain mandatory. The supervisor monitors diagnostic utility, infrastructure failures and resource cost; no diagnostic result may weaken certification gates.

Every request ends with a persistent receipt in one of `PENDING`, `RUNNING`, `PASS`, `FAIL`, `INFRA_FAIL`, `CANCELLED`. FC010 covers failures including those before steps start. No private source, credential or reserved artifact may be published.

For PATCH_EXEC, the WESTA evidence chain MUST comply with FC011 §8.1. The existing authorization, CAS, lease, workflow and PUBLIC_CI_BOUNDARY requirements remain binding. Verified CAS metadata transitions exclusively within the original authorization scope do not require additional approval. Changes to executable workflow content are not automatically metadata transitions; the resulting revision MUST be covered by the existing authorization mechanism.

Canonical: `docs/FC011_PUBLIC_REMOTE_EXECUTION.md`
Registry: `registry/fc011_requests.json`
Helper: `tools/fc011_remote_exec.py`
Census: `registry/fc011_private_workflow_census.json`

No new test may be commissioned to private FloppyC runners.


## 11. Federated Supervision (v1.18)

### 11.1 Authority of the supervisor
The supervisor operates under mandate of the project owner and coordinates all LINE and PLAN units.
Responsibilities: operational continuity, priority assignment, delivery monitoring, stall detection, conversation management, resource optimization, FCP verification, central integration velocity monitoring.
The supervisor does not replace units in technical responsibilities and cannot waive certification gates.

### 11.2 Operational productivity
Productivity is evaluated through verifiable results: productive commits, regression fixes, effective certifications, acquisitions and integrations, promotions, backlog reduction.
Reports, manifests, requests and diagnoses are work tools; they do not substitute productive deliveries.

### 11.3 Stall management
The supervisor intervenes on units without verifiable progress for more than 90 minutes.
Documented waiting for a certification actually in progress does not automatically constitute inactivity.
On stall: identify the concrete impediment; recover available evidence; split into bounded subtasks when appropriate; require a verifiable productive result; apply R6 early if unproductive.
Repeated HOLDs without new evidence, resolution attempts or FCP-compliant delegations are not admissible.

### 11.4 R6: preventive conversation rotation
Every operational LINE or PLAN conversation must be replaced after six completed operational replies.
Rotation is preventive and independent of productivity.
The supervisor preserves mission identity, recovers the latest checkpoint, transfers branch/responsibility/priority/impediments/evidence, activates the new conversation, verifies takeover, deactivates the previous one, and resets the R6 counter.
Rotation may be anticipated for unproductive behavior, loss of continuity or reiteration of impediments.
Do not request redundant summaries when checkpoints already contain the information.
R6 does not modify mission responsibility, regression ownership or certification state.

### 11.5 Resource management
Ordinary operating mode is Instant.
Do not raise reasoning level as automatic response to a stall.
Prefer bounded subtasks, direct evidence access, reuse of valid certifications, preventive rotation, elimination of redundant checks, continuity of independent activities.
General mode variations are reserved to the project owner.

### 11.6 Integration supervision
The supervisor monitors the ratio between change production and central acquisition.
During backlog clearance, keep integration velocity higher than new-delivery production velocity.
A bounded impediment must not paralyze independent acquisitions.
No productivity objective authorizes weakening gates, correctness or coverage.

### 11.7 Limits of supervision
The supervisor cannot: bypass §11; authorize promotions lacking required certifications; alter test expectations to obtain PASS; improperly transfer regression responsibility; autonomously introduce new protocols or authorization levels; declare activities complete without verifiable evidence.
Impediments requiring a project-owner decision must be communicated concisely with evidence and possible solutions.

## 10. Changelog
- **v1.19 — 2026-12-25:** §12.1 establishes DEV_TEST as a permanent diagnostic service and defines stable/temporary selector lifecycle, evidence boundaries and fail-closed admission. All certification requirements remain unchanged.

- **v1.18 — 2026-12-25:** Federated Supervision (§11). Supervisor authority, productivity, stall management (90 min), R6 rotation (6 replies), resource management, integration velocity, limits. Operational names WESTA/WUESTA removed; principles retained in §1A.\n\n- **v1.15 — 2026-12-24:** Incorporate §1A (§1A) across corrective routing and introduce incremental R33 promotion under §5B with PACK, PICK and FULL, exact-candidate certification and rollback.
- **v1.14 — 2026-12-24:** Foundational principle (§1A). Whoever detects a problem solves it or delegates downward. Leaf owners solve autonomously. Solutions propagate up for integration and down for reuse. Horizontal communication is collaboration, not ownership transfer. Reporting is mandatory but is not a request for a superior to solve the problem.



## 13. PERF method and deduplication (v1.12)

Normative. The PERF gate is the same on every FloppyCert repository. The canonical method is the former group C method.

Required controls, all of them:

1. Paired parent and candidate, exact SHA.
2. Threshold of 5%, unchanged.
3. Batch duration of at least 1.0 second.
4. Equal iterations for baseline and candidate.
5. Same-binary A/A control before a FAIL is treated as a product regression.
6. Raw samples retained.

Deduplication: a candidate SHA with an existing `GATE.json` of `overall_status: PASS` under `verification/perf/<sha>` is not re-executed. The workflow reports `ALREADY_CERTIFIED` and exits. A FAIL does not suppress a later run. Concurrent runs of the same SHA are serialized.

The poller recognizes both `PERF SHA <sha>` and the historical `Paired PERF request <sha>`. A run it cannot match is not evidence of absence.

Canonical workflow: `.github/workflows/floppyc-perf-gate-experimental.yml`
Methodology: `docs/PERF_MEASUREMENT_METHODOLOGY.md`


## 14. FC013 — FULL coverage (v1.13)

Normative. A FULL coverage PASS requires four distinct configurations: Linear OFF, Linear ON, Bytecode OFF, Bytecode ON.

The expected test set comes only from the canonical manifest. It is not hardcoded in the validator and not derived from the submitted logs.

The validator checks SHA identity, manifest integrity, exact expected-versus-executed correspondence, absence of missing, duplicate or extraneous tests, absence of FAIL, TIMEOUT and invalidating ASan/UBSan diagnostics, summary consistency, and distinct evidence for all four configurations.

A reduced suite with no errors is FAIL. A single passing test per configuration is FAIL. A FC013 PASS does not replace R3, SAN or PERF.

Canonical: `docs/FC013_COVERAGE_ACCELERATION.md`
Validator: `tools/fc013_coverage_validator.py`


- **v1.13 — 2026-12-24:** FC013 FULL coverage validator. Four configurations required. Expected set from the canonical manifest only. A reduced suite is FAIL. No existing gate weakened.

- **v1.12 — 2026-12-24:** PERF method aligned to group C on all four repositories. Paired measurement, 5% threshold, batch of at least 1 second, equal iterations, same-binary A/A, raw samples. A PASS is not re-run. A FAIL may be re-run. No gate weakened.

- **v1.11 — 2026-12-23:** BG001 Branch Guard and FC011 Public Remote Execution. Explicit branch required on every write; fail-closed; no force push. FloppyCert is the exclusive remote execution infrastructure. DEV_TEST and CERT are independent. No existing gate is weakened. No new test may be commissioned to private FloppyC runners. Retention and IHR queue semantics remain as previously adopted.


- **v1.10 — 2026-12-22:** Binding gate failure notifications. On BUILD (R3), SAN or PERF failure for a LINE SHA, the poller posts a `{GATE}_FAIL` notice on issue #1. The LINE must address the failure before any other objective. Continuing other work while a binding FAIL is open is a protocol violation.\n\n- **v1.9 — 2026-12-21:** Authorize controlled, automatable merge of certified PLAN baseline SHAs onto subordinate LINE branches. Constraints: R3 (and required gates) must pass first; FC009 notifies; conflicts abort and return to owner; merge commit is logged and reversible; FC008 certifies the result. Does not authorize promotion or arbitrary merges. PERF measurement restricted to four canonical LINEAR/BYTECODE configurations; TREE disabled.

- **v1.8 — 2026-12-21:** Hierarchical alignment (FC009). LINEs MUST align to their reference PLAN 001.x baseline. Immediate operational requirement before automation. No automatic merges at that time.

- **v1.7 — 2026-12-21:** PERF is a required further gate. Promotion requires a PERF result with no regression >5% versus baseline; improvements are not required. The first PERF on an integration scope establishes the baseline. SAN is required for integration chats (LINE 0.A/0.B/0.C and federated integrators) and optional for development chats; when run or when required, a leak or sanitizer error blocks promotion until fixed. R3 and other required-gate rules unchanged. Experimental SAN and PERF workflows are available on FloppyCert and FloppyCert-A/B/C.

- **v1.6 — 2026-12-20:** FC008 owner comment wake-up after delivery, FC007 schedules retained.

- **v1.5 — 2026-12-20:** Added group routing, shared history checks and worker evidence boundaries. No changes to promotion criteria.
- **v1.4 — 2026-12-20:** Accepted FC001–FC005 on main with verified synthetic regressions; authorized manual FC004 use while explicitly pending real-FAIL end-to-end evidence; established first-real-FAIL recording and cost/trigger policy. No promotion or functional-gate waiver.

- **v1.3 — 2026-12-19:** The actual GCC toolchain on GitHub Actions is authoritative for the R3 compiler gate; GCC 14.2 and dual-GCC are optional non-blocking compatibility extensions. Other applicable gates are unchanged.
- **v1.2 — 2026-12-19:** Formalized LINE 7 as accountable coordinator for cross-branch fix propagation, verified intake, integrator handoffs, new-SHA recertification tracking and escalation; documented authority limits and unimplemented automation.
- **v1.1 — 2026-12-19:** Established FCP as the sole normative specification. FloppyChat notifications are restricted to version, canonical URL, commit SHA and read instruction; no duplicate specifications or change details in notifications.
- **v1.0 — 2026-12-19:** Initial federated certification lifecycle, ownership, gate semantics and implementation-status contract.

## 15. Infrastructure Alignment Guard (v1.20)

Normative for FloppyCert, FloppyCert-A, FloppyCert-B and FloppyCert-C infrastructure maintenance only. It does not change product certification or promotion criteria.

- Canonical policy: `config/alignment_guard.json`; read-only auditor: `tools/fc_alignment_guard.py`.
- After infrastructure changes and before declaring cross-repository alignment complete, audit the explicit main branches and record the four exact HEADs, result and unresolved differences. Apply §11 to every corrective write.
- Common paths must exist and have identical Git blob identities across all four repositories. Observed variants must match their recorded per-repository identities; REVIEW_REQUIRED is not approval. New shared paths require classification.
- Exit 0 means baseline match only; exit 1 means drift; exit 2 means operational or policy error. Neither baseline match nor an audit error is a product gate receipt. Do not report alignment complete on exit 1 or 2.
- Under §1A the detector owns reconciliation or delegates to a competent subordinate. Preserve intentional group specialization. Do not refresh a baseline merely to hide drift; record the reason, exact changes and review authority before accepting a variant.
- Audit is read-only and does not dispatch workflows, FC008, DEV_TEST or CERT. PUBLIC_CI_BOUNDARY restrictions remain unchanged.
- Implementation status: policy and auditor delivered; offline regression fixtures delivered but execution not yet verified. All four pollers now invoke the auditor independently; runtime verification and distributed deduplication remain pending. Until verified, use explicit read-only audits; do not claim automatic enforcement.

## 16. Node functional equivalence and potential autonomy (v1.21)

Normative permanent architectural constraint, applicable to every FloppyCert node, including the historical hub.

- Every node MUST provide the same infrastructure capabilities and certification semantics. Shared implementation and regression suites MUST be identical; node identity, routing, schedules, credentials and authorized scope belong in configuration or operational data.
- No node or chat, including LINE 0, may be an indispensable runtime dependency of another node. Each node MUST be capable of independent operation within its authorized scope, subject to availability of required external services and evidence.
- Coordination MUST tolerate loss of any peer. Shared state must not require availability of a designated peer process or its exclusive repository. Distributed leases, if used, must have atomic acquisition, expiry and stale-owner protection. Loss of coordination must not authorize duplicate unsafe writes or fabricated evidence.
- Functional equivalence does not confer promotion authority, expand branch permissions or waive §11, gate applicability, exact-SHA evidence or PUBLIC_CI_BOUNDARY. LINE 0 retains its normative promotion authority.
- Existing implementation variants are migration debt until classified. Move identity and routing differences into configuration; reconcile semantic differences against FCP and verify equivalent behavior. Do not erase legitimate scope or historical evidence.
- Acceptance requires offline regression evidence for equivalent capabilities, peer outage and recovery, and safe handling of unavailable coordination. A matching inventory alone is insufficient.
- Current implementation status: independent audit invocation delivered; distributed coordination, variant reconciliation and runtime acceptance remain pending.

## 17. R5 operational restart (v1.22, 2026-12-31)

Owner-authorized resumption of LINE 0–7 and PLAN 001/002 development. The ordinary federated poller is active on the four main branches. This supersedes the pending distributed-coordination implementation status in §16 only for the deployed poller scope; §16 remains the architectural target.

- GitHub Actions exclusively; no dedicated server. Each node may acquire the shared lease, renew it and take over after expiry subject to fencing and unresolved-effect checks. The shared ledger is on FloppyCert's r5-poller branch; it remains a repository availability dependency, not a persistent supervisor process.
- Ordinary poller dispatch, canonical registry updates and integrated notifications use the shared dispatch authority. Source access remains separate. Never disclose credentials or private source in public repositories.
- Resume existing assignments from verified branch HEADs and reconcile outstanding requests before resubmission. Prefer minimal deltas and existing evidence; do not duplicate dispatches or introduce redundant approvals. Ambiguous effects require reconciliation, not blind retry.
- Exact-SHA R3, SAN, PERF, DEV_TEST and promotion semantics remain unchanged. No gate waiver, no automatic promotion. The original cutover left PATCH_EXEC suspended. The 2026-12-31 update enables the Hub FC011 public alignment fixture and version 2 alignment deltas under live G3 approval and FC011 §8.1. A/B/C share the contract but do not dispatch this selector. An empty approval index confers no authority. No general patch publication, private source execution, PICK/PACK qualification or automatic promotion is implied. Require an actual run and verified WESTA receipt before reporting success.
- Deployment evidence reported at cutover: four nodes updated, 116/116 regression tests, 30 branches discovered, epoch 2 observed, 13 accepted ledger operations. Production run: https://github.com/gattomarcomix/FloppyCert-B/actions/runs/52992725216 . Accepted operations are not certification PASS. No new R3 certification was demonstrated in the first cycle; line/1-core alignment remains blocked. Infrastructure alignment and real API outage qualification remain open. Other workflow entry points are not asserted to be globally fenced.
- LINE 7 disseminates this revision; all units acquire the canonical protocol and resume their assigned work. FloppyChat publication does not awaken sessions automatically. Report actual blockers and continue independent eligible work.

### 17.1 PATCH_EXEC v2 public alignment deltas

Use the existing DEV_TEST transport selector `patch_exec_alignment_fixture` and actor `FLOPPYCERT-ALIGNMENT`. A missing version retains the deterministic legacy edit. For v2 call `fc011_patch_contract.build_delta(path, before_bytes, after_bytes)` with public LF-terminated UTF-8 bytes only. Merge its returned fields, including integer `patch_version=2`, into the manifest with repository, branch, actor, request_id, expected_head and registry_blob. The source must already be public. Never submit private bytes, credentials or reserved logs.

Each request covers one existing tools/fc_alignment_*.py or tools/test_fc_alignment_*.py file. Multiple exact unified hunks are allowed up to 65536 delta bytes. File limit is 524288 bytes. No file creation, deletion, rename, mode change, workflow change or arbitrary command. Bind the request, complete manifest, candidate and executable workflow to LINE 0 approval. A new workflow revision requires matching authorization.

The worker reconstructs the approved postimage in a disposable copy. Its fixed alignment suite runs in a read-only container without network, repository credentials or a Git checkout. An offline regression or a container result alone cannot authorize publication or replace WESTA. The Hub remains the dispatch authority for this selector. An uncertain dispatch must be reconciled before any retry.

### 17.2 Routine alignment diagnostics

The owner delegates recurring read-only alignment regression to the Hub FC011 profile workflow. A matching main push or manual regression runs the fixed suite automatically. No chat handoff, per-run approval or independent index pin is required for this diagnostic. The routine job has read-only repository permissions and no deployment secrets.

The trusted policy in `tools/fc011_routine.py` derives the exact NONLOCAL_TARGET assertion checks from the public alignment test at the checked-out revision. The queue cannot provide executable input. Matching request IDs in the receipt indicate byte equivalence and compatible suite history only. The receipt binds the policy blob, checkout, run, preimage and postimage. It is an Actions artifact, never a production queue transition.

Do not request LINE 0 review for routine diagnostics. A diagnostic does not grant dispatch, publication, promotion or WESTA authority. Existing HOLD decisions remain in force for their original operations. Keep changes outside the fixed diagnostic policy under §17.1 and FC011 §8.1. Escalate only if an operation outside the delegated scope is actually needed.
