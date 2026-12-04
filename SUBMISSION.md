# Agents of Risk: submission (copy and paste)

**Project name:** CoRelay (ClaimRelay): Personal AI Operations Team for Claims

**Live app (HTTPS):** https://insureai-ak8m.onrender.com
**Agent endpoint (used by PRISM Test your AI):** https://insureai-ak8m.onrender.com/api/agent
**GitHub:** https://github.com/researchproject099-lgtm/InsureAI

**One-liner:** Three peer AI agents (Atlas, Sentinel and Relay) clear a claims adjuster's routine backlog. Every action is checked against shared, versioned rule cards, and only the decisions that need a human are escalated.

## Insurance problem
Claims adjusters at carriers and third-party administrators (TPAs) handle repetitive admin work: missing estimates, acknowledgment letters, claimant replies, and regulatory deadlines such as CA 10 CCR 2695, NY Reg 64 and TX Ch. 542. AI that drafts this work usually adds a second job, checking the AI. CoRelay drafts the work and verifies it, then hands the adjuster only the exceptions.

## Working agent
- **Atlas** investigates claims, groups tasks into "pockets" and prepares settlement calculations.
- **Sentinel** validates every output against an Assurance Registry of 8 versioned checks (QA-001 to QA-008) and the approved rule cards.
- **Relay** drafts requests and runs simulated customer calls. New evidence sends the claim back for re-evaluation.
- **No supervisor.** The agents coordinate through a shared event router, not a central LLM.
- **Human approval required** for coverage, liability, denial, settlement and payment.

## Proven reliability (PRISM)
- Every agent step is traced in PRISM (`trace_llm`), and every claim run is submitted as a trajectory that includes a knowledge-base retrieval step.
- **Runtime failure caught:** Atlas v1 left prior payments out of the remaining settlement. Sentinel's QA-003 check caught it, Atlas corrected it, and the retest passed ($5,700 → $4,500). A second failure: a message template exposed the full policy number; QA-007 caught it and Relay masked the number.
- **Golden benchmark** (all three runs are PRISM trajectories):

  | Configuration | Pass rate |
  |---|---|
  | Before: Atlas v1 alone | 30% |
  | Atlas v1 + Sentinel loop | 100% |
  | Fixed release | 100% |

- **PRISM "Test your AI" before/after:**
  - The first run failed 32 of 50 replies: answers invented outside the documents, plus wrong dates and numbers.
  - We grounded the agent in the knowledge base (rule cards, claims file, decision policy) and made it answer "I don't have that information" otherwise.
  - All 32 failures became regression tests. They now pass 39/39 against the live deployment, and they run in GitHub CI.
- **Knowledge base (public data):** paraphrased NY 11 NYCRR 216, CA 10 CCR 2695, TX Ins. Code Ch. 542 and NAIC Model Reg #902, uploaded to the PRISM KB, plus the team's CA rule cards.

## Path to buyers
- **First buyer:** head of claims operations at a P&C carrier or TPA.
- **Value:** less adjuster touch time and QA time per claim, fewer missed regulatory deadlines, and an audit trail for every AI action.
- **Pricing (proposed):** subscription per claim volume plus integration fees.
- **Expansion:** underwriting, policy servicing and billing, all reusing the same Assurance Registry.
- **To get in:** a pilot on one claims queue alongside Guidewire ClaimCenter, measuring touch time and error-escape rate against a manual baseline.

## Sponsor tools
- **PRISM (Block Convey):** tracing, trajectories, knowledge base, Test your AI.
- **Merget:** semantic merge queue on the GitHub repo, with CI running the regression tests on every PR.
- **Render:** hosting (HTTPS).
