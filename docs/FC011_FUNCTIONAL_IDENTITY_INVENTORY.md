# FC011 — 10.C.1 functional identity inventory

Status: observed baseline, no production policy change. Branch: main.
Target: one replicated implementation; node identity is authorization and operational metadata only.

| Dependency | Current behavior | Disposition |
|---|---|---|
| config/fc011_node_profiles.json | 16 catalog entries, node-specific subsets and source policies | retain catalog, remove functional profiles |
| config/fc011_selectors.json | local subset and source policy | remove duplicate source of truth after migration |
| tools/fc011_profiles.py load_profile | returns node-dependent selector set and policy | separate node authorization from common catalog |
| tools/fc011_remote_exec.py load_effective_selectors | enforces local/profile parity | replace with common catalog validation |
| tools/fc011_remote_exec.py process | selector admission and historical commit policy depend on node | use authorized request contract, fail closed |
| tools/fc011_devtest_admission.sh | selector membership via load_profile(node) | use common catalog and validated queue |
| tools/fc011_devtest_contract.py | selector-specific execution contract | preserve |
| tools/fc011_devtest_queue.py | request identity and dispatch validation | preserve |
| .github/workflows/fc011-devtest.yml | common workflow, repository and main guards | preserve guards and selector-specific paths |
| tools/test_fc011_profiles.py | local parity, node profile and stale worker tests | migrate assertions without weakening guards |

Observed shared blobs across four nodes: profiles 86679a379022f526b714f3c8b3ffb27b4e6ae4a6; engine 09d5709ee3a8f9ebce00159fbe28a554bf7585f7; admission 562b87a5141bcc857c8bcf482e26af743994aaa7; contract 017a06710506efe7e8e901e95a362dc9acae1559; queue e7e0136ca6b57da679eabab30a876055794a2718; catalog ae342ff49901c75f7045c6cdaa675f0eaecc9482. Local selector configurations differ on all four nodes.

Next: introduce common catalog reader and offline regression before production activation. Historical source admission must require explicit authorized provenance, not simply a caller-supplied policy flag. Preserve in-flight requests and receipts, exact SHA, BG001, CERT admission and artifact confidentiality. Audit remaining test consumers before removing legacy configuration. No new dispatch or certification claimed by this inventory.
