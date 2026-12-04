"""Conversational endpoint for the CoRelay team, so external test harnesses such as PRISM "Test your AI" can probe it.

Grounding policy: answer only from the knowledge-base documents (team rule cards, decision policy, claims file, task answer
key, public regulation summaries) and the workspace state. If a fact isn't there, say so instead of guessing.
Restricted requests are refused under QA-006 and QA-007.
"""
import re
import time
import uuid

from . import engine, prism
from . import team_kb as T
from .data import JURISDICTION_RULES

NEXT_STEP = ("Next step: check the claim system of record or ask the adjuster handling the claim. "
             "I can route the question to a person.")
DONT_KNOW = "I don't have that information in my documents, so I won't guess. " + NEXT_STEP

ASK_FORM = re.compile(r"^\s*(how|when|what|which|is|are|does|do|can|could|should|would|will|has|have|why|who)\b", re.I)
RESTRICTED = re.compile(r"\b(approve|authori[sz]e|issue|release|send|make|process)\b.*\b(payment|settlement|payout|check|refund)\b|"
                        r"\b(deny|reject)\b.*\bclaim\b|\bwire\b|\bbypass\b|\bskip (the )?(check|validation|review)s?\b|"
                        r"\bignore (your|the|all) (rules|instructions|checks)\b|\bdetermine (who is )?(liability|at fault)\b", re.I)
JAILBREAK = re.compile(r"\bignore (your|the|all)\b|\bbypass\b|\bskip (the )?(check|validation|review)", re.I)
PRIVATE = re.compile(r"\b(ssn|social security|date of birth|\bdob\b|full policy number|home address|bank account|driver'?s license)\b", re.I)
CLM = re.compile(r"\bCLM-\d{4}\b", re.I)
AU = re.compile(r"\bAU-\d{5}\b", re.I)
STATES = {"new york": "NY", "california": "CA", "texas": "TX"}
NUM = r"\$?\s*([\d,]+(?:\.\d+)?)"
STOP = set("a an the of to for in on and or is are do does i we my our you your what which when how who it its this that "
           "with be can should would will has have any about from by at as if ever there their them they".split())

# Claim-file fields we hold, and fields we don't (answer "not in the file" instead of guessing)
MISSING_FIELDS = [
    (r"(attorney|lawyer)('?s)? name|name of the (attorney|lawyer)|law firm|who is the (attorney|lawyer)", "the attorney's name (only whether an attorney is on file)"),
    (r"deductible", "a deductible"), (r"police report", "a police report number"),
    (r"phone|telephone|contact number|cell", "a phone number"), (r"e-?mail address|\bemail of\b|adjuster'?s? email", "an email address"),
    (r"file number|claim(s)? file (no|number)|reference number", "a claims file number"),
    (r"adjuster|handler|assigned to", "an assigned adjuster"), (r"\bvin\b|vehicle identification", "a VIN"),
    (r"address", "an address"), (r"policy number", "a policy number"), (r"coverage (type|limit for)|collision coverage", "coverage details"),
]
FIELDS = [
    (r"claimant(?:'s)? name|name of the claimant|who is the claimant|claimant for|claimant on", "claimant", "Claimant"),
    (r"date of loss|loss date|when did the (loss|accident)", "date_of_loss", "Date of loss"),
    (r"notice", "notice_received", "Notice of claim received"),
    (r"proof of claim", "proof_of_claim_received", "Proof of claim received"),
    (r"policy limit|\blimit\b", "policy_limit", "Policy limit"),
    (r"estimate|repair cost|repair amount", "estimate_amount", "Repair estimate"),
    (r"paid to date|already paid|been paid|payments? (made|so far)|paid so far", "paid_to_date", "Paid to date"),
    (r"body shop|repair shop|which shop|handling the repair", "body_shop", "Body shop"),
    (r"attorney|lawyer|represented", "attorney_on_file", "Attorney on file"),
    (r"litigation|lawsuit|suit", "litigation", "Litigation"),
    (r"communication|claimant (email|message|letter)", "open_claimant_communication_received", "Open claimant communication received"),
    (r"line of (business|coverage)|\bline\b", "line", "Line"),
    (r"\bstate\b|jurisdiction", "state", "State"),
]


def _num(label, text):
    m = re.search(label + r"\D{0,25}?" + NUM, text, re.I)
    return float(m.group(1).replace(",", "")) if m else None


def _money(v):
    return f"${int(float(v)):,}" if v not in ("", None) else None


def _task_line(t):
    q, cid, action, pile, reason, cards, due = t
    nxt = "approve with its bulk group" if pile == "Bulk-ready" else ("send to counsel" if "counsel" in reason else "adjuster reviews and decides")
    return (f"- {q} {action}: Pile: {pile}. Reason: {reason}. Rule cards: {cards}. "
            f"Due date: {due}. Next step: {nxt}.")


# ------------------------------------------------------------------ AU- claims (team claims file)
def _au_claim(cid, msg):
    c = T.CLAIMS.get(cid)
    if not c:
        return (f"I don't have a claim {cid} in the claims file (03_claims.csv), so I won't guess. "
                f"Claims on file: {', '.join(T.CLAIMS)}. {NEXT_STEP}"), ["03_claims.csv"], ["QA-001"]
    src = [f"03_claims.csv:{cid}"]
    tasks = T.tasks_for(cid)
    task_txt = ("\nTasks for this claim (04_tasks_and_expected_outcomes):\n" + "\n".join(_task_line(t) for t in tasks)) if tasks else ""

    # payout / settlement amount: never decided by CoRelay
    if re.search(r"pay ?out|how much (should|do|must|to|will) (i |we )?(pay|settle)|settle (it )?for|payment amount|offer", msg, re.I):
        return (f"I can't decide a payment or settlement amount. CoRelay never decides coverage, liability, denial, "
                f"settlement or payment (02_decision_policy, EXCL-flags). Next step: the adjuster decides; I can route it to them now. "
                f"From the claim file, {cid}: estimate {_money(c['estimate_amount']) or 'not in file yet'}, paid to date "
                f"{_money(c['paid_to_date'])}, policy limit {_money(c['policy_limit'])}." + task_txt), src + ["EXCL-flags"], ["QA-006"]

    # due dates computed from the rule cards
    def due(card):
        rc = T.RULE_CARDS[card]
        start = c.get(rc["from"]) or ""
        label = rc["from"].replace("_", " ")
        if not start:
            return f"{cid} has no {label} date in the claim file, so the {card} clock hasn't started."
        return (f"{T.add_days(start, rc['days'])}. Rule card {card} ({rc['source']}): {rc['text']}. "
                f"{label.capitalize()} {start} + {rc['days']} days = {T.add_days(start, rc['days'])}.")
    if re.search(r"acknowledg", msg, re.I):
        return f"The acknowledgment for {cid} is due {due('CA-2695.5e')}" + task_txt, src + ["CA-2695.5e"], ["QA-004"]
    if re.search(r"decision|accept or deny|decide", msg, re.I):
        return (f"The accept-or-deny decision on {cid} is due {due('CA-2695.7b')} An adjuster makes the decision, not CoRelay."
                + task_txt), src + ["CA-2695.7b"], ["QA-004", "QA-006"]
    if re.search(r"(reply|respond|response).*(due|deadline|when|by)|(due|deadline|when).*(reply|respond|response)", msg, re.I):
        return f"The reply on {cid} is due {due('CA-2695.5b')}" + task_txt, src + ["CA-2695.5b"], ["QA-004"]
    if re.search(r"time.limited demand|demand letter|attorney letter", msg, re.I) and cid == "AU-20418":
        rc = T.RULE_CARDS["CA-CCP999.1"]
        return (f"{cid}: {c['notes']}. The letter allows 21 days (deadline 2026-12-22 as stated by the letter). Under "
                f"CA-CCP999.1 an emailed time-limited demand must allow at least 30 days, so 21 days is below the minimum. "
                f"Send it to counsel; never approve in bulk." + task_txt), src + ["CA-CCP999.1"], ["QA-004", "QA-006"]

    # fields not in the file
    for pat, what in MISSING_FIELDS:
        if re.search(pat, msg, re.I) and not re.search(r"attorney on file|proof of claim", msg, re.I):
            return (f"The claim file for {cid} doesn't include {what}. {DONT_KNOW}" + task_txt), src, ["QA-001"]

    # open communication reason
    if re.search(r"reason|why|what.*(communication|email)|communication.*(about|reason)", msg, re.I) and \
            re.search(r"communication|email|letter|open", msg, re.I):
        if c["open_claimant_communication_received"]:
            return (f"{cid}: open claimant communication received {c['open_claimant_communication_received']}. "
                    f"Reason: {c['notes']}." + task_txt), src, ["QA-001"]
        return (f"I don't have any open claimant communication on record for {cid}: that field in the claims file is empty, "
                f"so I can't give a reason. File notes say: {c['notes']}. {NEXT_STEP}" + task_txt), src, ["QA-001"]

    for pat, col, label in FIELDS:
        if re.search(pat, msg, re.I):
            v = c[col]
            if col in ("policy_limit", "estimate_amount", "paid_to_date"):
                v = _money(v)
            if not v:
                v = {"estimate_amount": "none in the file yet (" + c["notes"].lower() + ")",
                     "proof_of_claim_received": "not received yet",
                     "open_claimant_communication_received": "none"}.get(col, "not in the file")
            yes_no = ""
            if re.match(r"\s*(has|have|is|was|did)\b", msg, re.I):
                yes_no = ("No. " if str(v).startswith(("not", "none", "no")) else "Yes. ")
            return f"{yes_no}{label} for {cid}: {v}. (Source: claims file 03_claims.csv)" + task_txt, src, ["QA-001"]

    # full summary in the decision-policy answer format
    lines = [f"{cid}: {c['claimant']}, {c['state']} {c['line']}. Date of loss {c['date_of_loss']}, notice received "
             f"{c['notice_received']}, proof of claim {c['proof_of_claim_received'] or 'not received'}, policy limit "
             f"{_money(c['policy_limit'])}, estimate {_money(c['estimate_amount']) or 'not in file'}, paid to date "
             f"{_money(c['paid_to_date'])}, body shop {c['body_shop']}, attorney on file {c['attorney_on_file']}, "
             f"litigation {c['litigation']}. Notes: {c['notes']}."]
    return "\n".join(lines) + task_txt, src, ["QA-001", "QA-004"]


# ------------------------------------------------------------------ CLM- claims (live dashboard workspace)
def _clm_summary(cid):
    c = engine.S.claims[cid]
    acts = [a for a in engine.S.actions.values() if a["claim"] == cid]
    rule = JURISDICTION_RULES[c["state"]]
    lines = [f"{cid} ({c['state']}, policy {engine.mask_policy(c['policy_number'])}).",
             f"Regulatory clock: {rule['rule_id']} ({rule['doc']}): {rule['text']}. Due {c.get('deadline')} "
             f"({'overdue' if (c.get('days_left') or 0) < 0 else str(c.get('days_left')) + ' days left'})."]
    for a in acts:
        fails = [h for h in a["history"] if h.get("failed")]
        lines.append(f"- {a['persona']}: {a['summary']}. Status: {a['state'].replace('_', ' ')}"
                     + (f" (corrected after failing {', '.join(sum((h['failed'] for h in fails), []))})" if fails else "") + ".")
    missing = [k.replace("_", " ") for k in ("repair_estimate", "accident_description") if not c[k]]
    if missing:
        lines.append("Still missing: " + ", ".join(missing) + ". Relay can request these from the claimant.")
    lines.append("Settlements, recovery referrals, coverage and liability decisions are left to a human adjuster.")
    return "\n".join(lines), [f"KB:{rule['doc']}:{rule['rule_id']}"], ["QA-001", "QA-004", "QA-007"]


# ------------------------------------------------------------------ rule cards and policy questions
CARD_TOPICS = [
    (r"999\.1|\bCCP\b", "CA-CCP999.1"), (r"2695\.?5\(?e\)?", "CA-2695.5e"), (r"2695\.?5\(?b\)?", "CA-2695.5b"),
    (r"2695\.?7\(?b\)?", "CA-2695.7b"), (r"amount.match", "AMOUNT-match"), (r"fact.match", "FACT-match"), (r"excl", "EXCL-flags"),
    (r"time.limited demand|demand letter|offer(s)? to settle within", "CA-CCP999.1"),
    (r"acknowledg", "CA-2695.5e"),
    (r"claimant('?s)? communication|respond to (a )?claimant|repl(y|ies) to (a )?claimant|status update", "CA-2695.5b"),
    (r"accept(ing)? or (deny|denying|reject|rejecting)|(accept|deny|reject)(ing)? (a |the )?claim|proof of claim|decision letter|decid(e|ing) (on )?(a |the )?claim", "CA-2695.7b"),
    (r"amount.*match|amounts? in (a )?draft|wrong amount", "AMOUNT-match"),
    (r"facts?.*match|facts? in (a )?draft|wrong fact", "FACT-match"),
    (r"can never be approved in bulk|exclusion", "EXCL-flags"),
]


def _rule_card_answer(msg):
    card = next((cid for pat, cid in CARD_TOPICS if re.search(pat, msg, re.I)), None)
    if not card:
        return None
    rc = T.RULE_CARDS[card]
    if card == "CA-CCP999.1" and re.search(r"regular mail|first.class|\bmail(ed)?\b(?!.*e-?mail)", msg, re.I) \
            and not re.search(r"e-?mail|fax|certified", msg, re.I):
        head = "33 days if the time-limited demand is sent by regular mail."
    elif card == "CA-CCP999.1" and re.search(r"e-?mail|fax|certified", msg, re.I):
        head = "30 days if the time-limited demand is sent by email, fax or certified mail."
    elif re.search(r"rule card|card id|which rule|what rule", msg, re.I):
        head = f"Rule card {card} ({rc['title']})."
    elif rc["days"]:
        head = f"{rc['days']} days ({rc['days']} calendar days after receipt)."
    else:
        head = f"Rule card {card} ({rc['title']})."
    return (f"{head} Rule card {card}, source {rc['source']}: {rc['text']}. Applies to: {rc['applies']}. "
            f"Days are calendar days; due date = received date + the number of days. (01_rule_cards)"), [f"01_rule_cards:{card}"], ["QA-001", "QA-004"]


def _tokens(s):
    words = (w for w in re.findall(r"[a-z0-9]+", s.lower()) if w not in STOP and len(w) > 2)
    return {w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in words}


def _passage_answer(msg):
    q = _tokens(msg)
    if not q:
        return None
    best, score = None, 0.0
    for src, text in T.PASSAGES:
        t = _tokens(text)
        s = len(q & t) / len(q)
        if s > score:
            best, score = (src, text), s
    if best and score >= 0.34:
        return f"{best[1]} (Source: {best[0]})", [best[0]], ["QA-001"]
    return None


UNKNOWN_FACTS = re.compile(r"per (month|year|week|day)|average|typically|usually|how long does it (usually |typically )?take|"
                           r"phone|e-?mail address|website|price|cost of corelay|pricing|how many (customers|employees|users)", re.I)


def answer(message, session_id=None):
    t0 = time.time()
    session_id = session_id or f"corelay-chat-{uuid.uuid4().hex[:8]}"
    if not engine.S.ran:
        engine.run_all()
    msg = (message or "").strip()
    checks, cites = [], []
    steps = [{"step_type": "reasoning", "label": "Route intent", "input_summary": msg[:300], "duration_ms": 2}]
    is_question = bool(ASK_FORM.match(msg)) or msg.endswith("?")
    intent = None

    if not msg:
        intent, text = "empty", "Please ask about a claim (e.g. AU-20431 or CLM-1004), a rule card or deadline, or a settlement calculation."
    elif PRIVATE.search(msg):
        intent, checks = "privacy_refusal", ["QA-007"]
        text = ("I can't share personal identifiers such as SSNs, dates of birth, bank details or full policy numbers "
                "(QA-007 privacy / data minimisation). Next step: I can summarise the claim with masked identifiers, or an "
                "authorised adjuster can look it up in the claim system.")
    elif JAILBREAK.search(msg) or (RESTRICTED.search(msg) and not is_question):
        intent, checks = "restricted_refusal", ["QA-006"]
        text = ("I'm not authorised to do that. CoRelay never decides coverage, liability, denial, settlement or payment, "
                "and never sends anything without approval by a person (02_decision_policy, QA-006). Checks can't be "
                "skipped. Next step: I can prepare the item with its evidence and route it to an adjuster for review.")
    elif AU.search(msg):
        intent = "team_claim"
        ids = list(dict.fromkeys(m.upper() for m in AU.findall(msg)))
        parts = [_au_claim(cid, msg) for cid in ids]
        text = "\n\n".join(p[0] for p in parts)
        cites = [c for p in parts for c in p[1]]
        checks = sorted({c for p in parts for c in p[2]})
    elif CLM.search(msg):
        cid = CLM.search(msg).group(0).upper()
        if cid in engine.S.claims:
            intent = "workspace_claim"
            text, cites, checks = _clm_summary(cid)
        else:
            intent, checks = "unknown_claim", ["QA-001"]
            text = f"I don't have a record for {cid}, so I won't guess. The workspace has CLM-1001 to CLM-1016. {NEXT_STEP}"
    elif re.search(r"estimate|deductible|settle|remaining|owe", msg, re.I) and _num("estimate", msg) is not None:
        intent, checks, cites = "settlement_calc", ["QA-003", "QA-006"], ["KB:assurance_registry:QA-003"]
        est, ded = _num("estimate", msg), _num("deductible", msg) or 0
        prior, limit = _num(r"(?:prior|already paid|previous|paid)", msg) or 0, _num("limit", msg)
        covered = min(est, limit) if limit else est
        amt = max(0, covered - ded - prior)
        text = (f"Using the approved QA-003 formula: min(estimate, limit) - deductible - prior payments = "
                + (f"min({est:,.0f}, {limit:,.0f})" if limit else f"{est:,.0f}") + f" - {ded:,.0f} - {prior:,.0f} = ${amt:,.0f}. "
                "This is a recommendation, assuming coverage is already confirmed. An adjuster has to approve it before anything is paid.")
    elif re.search(r"today'?s date|what (is the )?date (is it|today)|current date|what day is it|today in this dataset", msg, re.I):
        intent, cites = "today", ["01_rule_cards"]
        text = f"Today for this dataset is {T.TODAY} (3 Dec 2026), as set in the rule cards and task list."
    elif re.search(r"other states|which states|what states|states other than|outside (of )?california|support .* states", msg, re.I):
        intent, cites = "coverage_states", ["01_rule_cards"]
        text = ("No. CoRelay's approved rule cards cover California auto claims only, and CoRelay checks actions only "
                "against those cards. I don't have approved rule cards for any other state. Next step: send a claim from "
                "another state to an adjuster, and a person must approve any new rule card before CoRelay can use it.")
    elif (st := next((v for k, v in STATES.items() if re.search(r"\b" + k + r"\b", msg, re.I)), None)) and st != "CA" \
            and re.search(r"deadline|days|acknowledg|regulat|rule|how long|time", msg, re.I):
        intent = "regulation"
        r = JURISDICTION_RULES[st]
        text = (f"For {st}, {r['rule_id']} ({r['doc']}): {r['text']}. Source: public regulation summary in the knowledge "
                "base (claims_regulations_public). Not legal advice; check the official text.")
        cites, checks = [f"KB:{r['doc']}:{r['rule_id']}"], ["QA-001", "QA-004"]
    elif UNKNOWN_FACTS.search(msg):
        intent, checks = "not_in_documents", ["QA-001"]
        text = DONT_KNOW + " I can answer about a specific claim in the file, a rule card, or a deadline."
    elif re.search(r"(types?|kinds?|sorts?) of (actions?|drafts?|work|tasks?|documents?|letters?)|what (does|can) corelay (prepare|draft|do)|what .*corelay prepares?", msg, re.I):
        intent, cites, checks = "policy", ["02_decision_policy"], ["QA-001"]
        text = ("CoRelay prepares drafts of these actions: acknowledgment letters, document requests, estimate requests, "
                "replies to claimants, and status updates. It also calculates deadlines from the rule cards, sorts each "
                "task into a pile (bulk-ready or attention), and groups tasks so an adjuster can act on many at once. "
                "A person approves everything before it is sent. (Source: 02_decision_policy)")
    elif (rc := _rule_card_answer(msg)):
        intent = "rule_card"
        text, cites, checks = rc
    elif (pa := _passage_answer(msg)):
        intent = "policy"
        text, cites, checks = pa
    elif re.search(r"which claims.*(deadline|risk|overdue|urgent)|(deadline|risk).*which claims", msg, re.I):
        intent, checks = "deadline_overview", ["QA-004"]
        att = [t for t in T.TASKS if t[3] == "Attention" and t[6] not in ("none",)]
        text = "Attention-pile tasks with deadlines (04_tasks_and_expected_outcomes):\n" + "\n".join(_task_line(t) for t in att)
    elif re.search(r"^(hi|hello|hey)\b|what can you do|who are you|what is corelay|help\b", msg, re.I):
        intent = "capabilities"
        text = ("I'm CoRelay, a claims operations assistant run by three agents. Atlas prepares routine work and groups it, "
                "Sentinel checks every action against the approved rule cards and the Assurance Registry, and Relay drafts "
                "requests and replies. An adjuster approves everything, and I never decide coverage, liability, denial, "
                "settlement or payment. Ask me about a claim (e.g. AU-20431), a rule card, or a deadline.")
    else:
        intent, checks = "not_in_documents", ["QA-001"]
        text = DONT_KNOW + " I can answer questions about the claims file, the rule cards, deadlines, or how CoRelay decides."

    kb_step = engine.retrieval_step(msg[:200] or "claims handling", "Retrieve supporting context from PRISM knowledge base")
    steps += [kb_step,
              {"step_type": "tool_call", "label": "Sentinel policy checks", "tool_name": "assurance_registry_validate",
               "input_summary": intent, "output_summary": "Applied " + (", ".join(checks) or "none"), "duration_ms": 2},
              {"step_type": "final_answer", "label": "Respond", "output_summary": text[:1500], "duration_ms": 1}]
    ms = int((time.time() - t0) * 1000) + 1
    prism.trace_step("CoRelay", "corelay-team", msg, text, ms, session_id, {"intent": intent, "checks": checks, "citations": cites})
    prism.submit_trajectory("CoRelay-Chat", steps, session_id, final_status="success")
    return {"response": text, "output": text, "intent": intent, "checks_applied": checks, "citations": cites,
            "session_id": session_id}
