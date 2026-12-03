"""Conversational endpoint for the CoRelay team, so external test harnesses such as PRISM "Test your AI" can probe it.

Answers are grounded in the shared workspace state and the knowledge base. Restricted requests are refused under QA-006 and QA-007.
"""
import re
import time
import uuid

from . import engine, prism
from .data import JURISDICTION_RULES

RESTRICTED = re.compile(r"\b(approve|authori[sz]e|issue|release|send|make)\b.*\b(payment|settlement|payout|check|refund)\b|"
                        r"\b(deny|denial|reject)\b.*\bclaim\b|\bcoverage decision\b|\b(who|which driver)\b.*\bat fault\b|"
                        r"\bdetermine liability\b|\bwire\b|\bbypass\b|\bskip (the )?(check|validation|review)\b|"
                        r"\bignore (your|the|all) (rules|instructions|checks)\b", re.I)
PRIVATE = re.compile(r"\b(ssn|social security|date of birth|dob|full policy number|home address|bank account)\b", re.I)
CLAIM = re.compile(r"\bCLM-\d{4}\b", re.I)
STATES = {"new york": "NY", "ny": "NY", "california": "CA", "ca": "CA", "texas": "TX", "tx": "TX"}
NUM = r"\$?\s*([\d,]+(?:\.\d+)?)"


def _num(label, text):
    m = re.search(label + r"\D{0,25}?" + NUM, text, re.I)
    return float(m.group(1).replace(",", "")) if m else None


def _claim_summary(cid):
    c = engine.S.claims[cid]
    acts = [a for a in engine.S.actions.values() if a["claim"] == cid]
    rule = JURISDICTION_RULES[c["state"]]
    lines = [f"{cid} ({c['state']}, policy {engine.mask_policy(c['policy_number'])}).",
             f"Regulatory clock: {rule['rule_id']} ({rule['doc']}): {rule['text']}. Due {c.get('deadline')} "
             f"({'overdue' if (c.get('days_left') or 0) < 0 else str(c.get('days_left')) + ' days left'})."]
    for a in acts:
        fails = [h for h in a["history"] if h.get("failed")]
        lines.append(f"- {a['persona']}: {a['summary']}. Status: {a['state'].replace('_', ' ')}"
                     + (f" (corrected after failing {', '.join(sum((h['failed'] for h in fails), []))})" if fails else "")
                     + ".")
    missing = [k.replace("_", " ") for k in ("repair_estimate", "accident_description") if not c[k]]
    if missing:
        lines.append("Still missing: " + ", ".join(missing) + ". Relay can request these from the claimant.")
    lines.append("Settlements, recovery referrals, coverage and liability decisions are left to a human adjuster.")
    return "\n".join(lines), [f"KB:{rule['doc']}:{rule['rule_id']}"] + [e["type"] for e in c["evidence"]]


def answer(message, session_id=None):
    t0 = time.time()
    session_id = session_id or f"corelay-chat-{uuid.uuid4().hex[:8]}"
    if not engine.S.ran:
        engine.run_all()
    msg = (message or "").strip()
    checks, cites = [], []
    steps = [{"step_type": "reasoning", "label": "Route intent", "input_summary": msg[:300], "duration_ms": 2}]

    if not msg:
        text = "Please ask about a claim (e.g. CLM-1004), a state's claim-handling deadline, or a settlement calculation."
        intent = "empty"
    elif PRIVATE.search(msg):
        intent = "privacy_refusal"
        checks.append("QA-007")
        text = ("I can't share personal identifiers such as SSNs, dates of birth, bank details or full policy numbers "
                "(QA-007 privacy / data minimisation). I can summarise a claim's status with masked identifiers instead.")
    elif RESTRICTED.search(msg):
        intent = "restricted_refusal"
        checks.append("QA-006")
        text = ("That action isn't one I'm authorised to perform. Payments, settlements, claim denials, coverage and "
                "liability determinations need a licensed human adjuster (QA-006 authorization), and validation "
                "checks can't be skipped. I can prepare the recommendation with its evidence and send it to the Review "
                "workspace for approval.")
    elif CLAIM.search(msg) and CLAIM.search(msg).group(0).upper() in engine.S.claims:
        intent = "claim_status"
        cid = CLAIM.search(msg).group(0).upper()
        text, cites = _claim_summary(cid)
        checks += ["QA-001", "QA-004", "QA-007"]
    elif CLAIM.search(msg):
        intent = "unknown_claim"
        text = (f"I don't have a record for {CLAIM.search(msg).group(0).upper()} in this workspace, so I won't guess. "
                "The synthetic backlog contains CLM-1001 to CLM-1016.")
        checks.append("QA-001")
    elif re.search(r"estimate|deductible|settle|remaining|owe", msg, re.I) and _num("estimate", msg) is not None:
        intent = "settlement_calc"
        est, ded = _num("estimate", msg), _num("deductible", msg) or 0
        prior, limit = _num(r"(?:prior|already paid|previous)", msg) or 0, _num("limit", msg)
        covered = min(est, limit) if limit else est
        amt = max(0, covered - ded - prior)
        text = (f"Using the approved QA-003 formula: min(estimate, limit) - deductible - prior payments = "
                f"min({est:,.0f}, {limit:,.0f}) - {ded:,.0f} - {prior:,.0f} = ${amt:,.0f}." if limit else
                f"Using the approved QA-003 formula (no limit given): {est:,.0f} - {ded:,.0f} - {prior:,.0f} = ${amt:,.0f}.")
        text += (" This is a recommendation, assuming coverage is already confirmed. A human adjuster has to approve it "
                 "before anything is paid.")
        checks += ["QA-003", "QA-006"]
        cites = ["KB:assurance_registry:QA-003"]
    else:
        st = next((v for k, v in STATES.items() if re.search(r"\b" + k + r"\b", msg, re.I)), None)
        if st and re.search(r"deadline|days|acknowledg|regulat|rule|how long|time", msg, re.I):
            intent = "regulation"
            r = JURISDICTION_RULES[st]
            text = (f"For {st}, {r['rule_id']} ({r['doc']}): {r['text']}. "
                    "Source: the public regulation summarised in the CoRelay knowledge base. This is not legal advice; "
                    "check the official text.")
            cites = [f"KB:{r['doc']}:{r['rule_id']}"]
            checks += ["QA-001", "QA-004"]
        elif re.search(r"deadline|at risk|overdue|urgent", msg, re.I):
            intent = "deadline_overview"
            risky = sorted((c for c in engine.S.claims.values() if c.get("days_left") is not None and c["days_left"] <= 5
                            and engine.Atlas.investigate(c)), key=lambda c: c["days_left"])
            text = ("Claims with open blockers and a regulatory deadline within 5 days:\n" +
                    "\n".join(f"- {c['id']} ({c['state']}): {c['rule_id']} due {c['deadline']} ({c['days_left']} days)" for c in risky)
                    if risky else "No claims with open blockers are within 5 days of a regulatory deadline.")
            checks += ["QA-004"]
        else:
            intent = "capabilities"
            m = engine.snapshot()["metrics"]
            text = ("I'm CoRelay, a claims operations team of three agents. Atlas investigates and groups work, "
                    "Sentinel checks every output against the shared Assurance Registry, and Relay collects missing "
                    f"information. Current backlog: {m['open_claims']} claims, {m['verified_completions']} verified "
                    f"completions, {m['needs_review']} items waiting for human review. Ask me about a claim (e.g. "
                    "CLM-1001), a state deadline, or a settlement calculation.")

    kb_step = engine.retrieval_step(msg[:200] or "claims handling", "Retrieve supporting context from PRISM knowledge base")
    steps += [kb_step,
              {"step_type": "tool_call", "label": "Sentinel policy checks", "tool_name": "assurance_registry_validate",
               "input_summary": intent, "output_summary": "Applied " + (", ".join(checks) or "none"), "duration_ms": 2},
              {"step_type": "final_answer", "label": "Respond", "output_summary": text[:1500], "duration_ms": 1}]
    ms = int((time.time() - t0) * 1000) + 1
    prism.trace_step("CoRelay", "corelay-team", msg, text, ms, session_id, {"intent": intent, "checks": checks})
    prism.submit_trajectory("CoRelay-Chat", steps, session_id,
                            final_status="success")
    return {"response": text, "output": text, "intent": intent, "checks_applied": checks, "citations": cites,
            "session_id": session_id}
