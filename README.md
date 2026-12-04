# CoRelay: Personal AI Operations Team (ClaimRelay for auto claims)

> Define once. Execute collaboratively. Verify continuously. Escalate selectively.

CoRelay gives each claims employee three peer AI personas that share one workspace:

| Persona | Role |
|---|---|
| **Atlas** (green) | Investigates the backlog, finds blockers, sorts work into task pockets, prepares settlement calculations |
| **Sentinel** (blue) | Validates every proposal against the shared **Assurance Registry** (QA-001 to QA-008), flags regulatory deadline risk, revalidates corrections |
| **Relay** (purple) | Drafts and sends authorised information requests and runs simulated customer calls. New evidence sends the claim back to Atlas and Sentinel. |

Coordination runs through a deterministic event router that dedupes events. No LLM supervisor sits above the personas. Settlements, recovery referrals and conflicting evidence always go to a human.

## Proven reliability (what to show judges)
1. **Genuine failure, caught at runtime.** Atlas's original calculation (v1) leaves prior partial payments out of the remaining settlement. Sentinel's deterministic check QA-003 catches it, Atlas corrects it, and Sentinel retests and passes it. Example: CLM-1001 went from $5,700 to $4,500.
2. **Privacy failure.** Relay's v1 message template copied the full policy number. QA-007 fails it, Relay masks the number, and the retest passes.
3. **Conflicting evidence** (CLM-1010). The claimant says no other party was involved, but the police report lists a second vehicle. QA-005 escalates the claim to a human; nobody auto-corrects it.
4. **Before/after golden benchmark** (Evaluation tab):

   | Configuration | Pass rate |
   |---|---|
   | Atlas v1 alone | 30% |
   | Atlas v1 + Sentinel loop | 100% |
   | Fixed release v2 | 100% |

   Each run is submitted to PRISM as a trajectory.
5. Failures are proposed as regression tests (RT-001, RT-002). An owner approves each before release.
6. **PRISM "Test your AI", before and after.** PRISM generated 50 test questions from the project knowledge base and sent them to `/api/agent`.

   | Run | Result | Main failure types |
   |---|---|---|
   | Before | 18/50 handled well | Invented answers (13), different meaning (6), wrong date (5), wrong number (5), left out the answer (3) |
   | After the grounding fix | 39/39 regression questions pass on the live site | none |

   The fix grounds answers in the rule cards, claims file and decision policy, computes due dates from the rule cards, and makes the agent say "I don't have that information" for anything else. Every failed question is now in `tests/test_chat.py`.

## PRISM integration (Block Convey PRISMtrace SDK)
- `trace_llm` for every persona step: Atlas investigation, Relay drafts and calls, Sentinel validations, human decisions. Each trace carries `agent_id`, `agent_name` and a session id.
- `submit_trajectory` per claim and per benchmark configuration. PRISM evaluates goal adherence, tool compliance and safety.
- `kb_upload`: the public regulation knowledge base (`kb/claims_regulations_public.md`) uploads to the PRISM project KB at startup. Sentinel queries it with `kb_search` when it flags a deadline risk.

## Public data in the knowledge base
Paraphrased summaries of public claims-handling regulations, each with its source URL:
- NY 11 NYCRR 216 (Regulation 64)
- CA 10 CCR 2695 (Fair Claims Settlement Practices Regulations)
- Texas Insurance Code Chapter 542 (Prompt Payment of Claims)
- NAIC Model Regulation #902

All claim records are synthetic.

## Merget
Merget's merge queue runs on `researchproject099-lgtm/InsureAI` (target branch `main`). Parallel PRs are mapped for relationships, ordered and checked against the work ahead of them before a person merges. CI (`.github/workflows/ci.yml`) runs the full regression suite, including the PRISM-derived cases, on every PR.

Development runs through GitHub with the **Merget** GitHub App installed on this repository. Merget is a semantic merge queue: parallel PRs (from teammates or coding agents) are ordered and conflict-checked before merging.

## Tests
```bash
python -m unittest discover -s tests -v
```
- `test_assurance.py`: runtime assurance loop, settlement regression RT-001, policy-number masking RT-002, human-approval boundary, benchmark before/after.
- `test_chat.py`: the questions PRISM "Test your AI" flagged, kept as regression cases.
- `test_api.py`: the HTTP contract of `/api/agent` (accepts message/input/prompt/query or OpenAI-style messages and returns `response` plus `choices`).

## Run locally
```bash
python -m venv .venv && .venv/Scripts/pip install -r requirements.txt
cp .env.example .env   # set PRISMTRACE_API_KEY, PRISMTRACE_PROJECT_ID (optional ANTHROPIC_API_KEY)
uvicorn app.main:app --port 8000
```

## Deploy (HTTPS)
Render: push the repo to GitHub, create a new Blueprint from `render.yaml`, then set the env vars. Any host that runs the `Procfile` also works.

## Buyer and business case
- **First buyer:** head of claims operations at a carrier or third-party administrator (TPA).
- **What they get:** less human touch time and QA time per claim, and fewer missed regulatory deadlines. Every automated action is audit-ready.
- **Pricing (proposed):** enterprise subscription priced by claim volume.
- **Expansion:** underwriting, policy servicing and billing, all reusing the same Assurance Registry.
