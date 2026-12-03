"""CoRelay core: shared state, Assurance Registry, three peer personas and a deterministic event router."""
import re
import time
import uuid
from datetime import date, timedelta

from . import llm, prism
from .data import CUSTOMER_REPLIES, GOLDEN_BENCHMARK, JURISDICTION_RULES, TODAY, fresh_claims

MAX_RETRIES = 2

# ---------------------------------------------------------------- Assurance Registry (define once, reuse everywhere)
REGISTRY = [
    {"id": "QA-001", "name": "Source grounding", "level": "Enterprise", "owner": "AI Governance", "version": "1.2",
     "method": "Every material assertion cites evidence in the record or a KB rule", "severity": "high", "on_fail": "correct"},
    {"id": "QA-002", "name": "Data completeness", "level": "Enterprise", "owner": "AI Governance", "version": "1.0",
     "method": "Required-field schema check for the action type", "severity": "high", "on_fail": "correct"},
    {"id": "QA-003", "name": "Numerical accuracy", "level": "Claims", "owner": "Claims Ops", "version": "2.1",
     "method": "Deterministic recompute: min(estimate, limit) - deductible - prior payments, floor 0", "severity": "critical", "on_fail": "correct"},
    {"id": "QA-004", "name": "Applicable compliance rule", "level": "Claims", "owner": "Compliance", "version": "1.3",
     "method": "Jurisdiction rule from KB (NY Reg 64 / CA FCSPR / TX Ch.542) with deadline", "severity": "high", "on_fail": "correct"},
    {"id": "QA-005", "name": "Contradictory evidence", "level": "Enterprise", "owner": "Claims Ops", "version": "1.0",
     "method": "Cross-check claimant statements vs police report", "severity": "high", "on_fail": "escalate"},
    {"id": "QA-006", "name": "Authorization", "level": "Enterprise", "owner": "Compliance", "version": "1.1",
     "method": "Action type in autonomous allow-list; settlements and payments need a human", "severity": "critical", "on_fail": "escalate"},
    {"id": "QA-007", "name": "Privacy / data minimisation", "level": "Enterprise", "owner": "Privacy Office", "version": "1.4",
     "method": "Outbound text must not include a full policy number, DOB or SSN", "severity": "critical", "on_fail": "correct"},
    {"id": "QA-008", "name": "Auditability", "level": "Enterprise", "owner": "AI Governance", "version": "1.0",
     "method": "Action carries trace id, producing persona and standard versions", "severity": "medium", "on_fail": "correct"},
]
REG = {r["id"]: r for r in REGISTRY}

APPLICABILITY = {  # task acceptance criteria: which inherited checks apply to which task type
    "information_request": ["QA-001", "QA-002", "QA-004", "QA-006", "QA-007", "QA-008"],
    "settlement_recommendation": ["QA-001", "QA-002", "QA-003", "QA-005", "QA-006", "QA-008"],
    "recovery_referral": ["QA-001", "QA-005", "QA-006", "QA-008"],
    "deadline_alert": ["QA-001", "QA-004", "QA-008"],
}
AUTONOMOUS = {"information_request", "deadline_alert"}
NEEDS_HUMAN = {"settlement_recommendation", "recovery_referral"}

POCKETS = {
    "missing_estimate": "Missing repair estimates",
    "missing_description": "Incomplete accident information",
    "settlement": "Settlement recommendations (approval required)",
    "recovery": "Potential recovery referrals",
    "deadline": "Approaching regulatory deadlines",
    "conflict": "Conflicting evidence (human judgment)",
}

ATLAS_CALC_VERSION = "1.0"  # the shipped version, with the bug that the assurance loop catches


# ---------------------------------------------------------------- helpers
def _d(s):
    return date.fromisoformat(s)


def add_days(start, n, business):
    d = _d(start)
    if not business:
        return d + timedelta(days=n)
    while n > 0:
        d += timedelta(days=1)
        if d.weekday() < 5:
            n -= 1
    return d


def mask_policy(p):
    return "•••" + p[-4:]


class Store:
    def __init__(self):
        self.reset()

    def reset(self):
        self.claims = fresh_claims()
        self.actions = {}
        self.events = []
        self.seen_events = set()
        self.regressions = []
        self.session = f"corelay-{uuid.uuid4().hex[:8]}"
        self.eval = None
        self.trajectories = []
        self.pending = []
        self.ran = False

    # ---------------- event router (infrastructure, not an LLM supervisor)
    def emit(self, kind, claim_id, persona, detail):
        key = (kind, claim_id, detail)
        if key in self.seen_events:  # dedupe
            return
        self.seen_events.add(key)
        self.events.append({"ts": time.strftime("%H:%M:%S"), "kind": kind, "claim": claim_id, "persona": persona, "detail": detail})


S = Store()


# ---------------------------------------------------------------- ATLAS: operations partner
class Atlas:
    name = "Atlas"

    @staticmethod
    def investigate(c):
        blockers = []
        if not c["repair_estimate"]:
            blockers.append("missing_estimate")
        if not c["accident_description"]:
            blockers.append("missing_description")
        return blockers

    @staticmethod
    def settlement(c, version=None):
        version = version or ATLAS_CALC_VERSION
        covered = min(c["repair_estimate"], c["coverage_limit"])
        if version == "1.0":  # original logic: forgets earlier partial payments
            amt = covered - c["deductible"]
            comps = ["estimate", "limit", "deductible"]
        else:
            amt = covered - c["deductible"] - c["prior_payments"]
            comps = ["estimate", "limit", "deductible", "prior_payments"]
        return {"amount": max(0, amt), "components": comps, "calc_version": version,
                "formula": f"min({c['repair_estimate']}, {c['coverage_limit']}) - {c['deductible']}"
                           + (f" - {c['prior_payments']}" if "prior_payments" in comps else "")}

    @staticmethod
    def correct(action, c, failures):
        for f in failures:
            if f["check"] == "QA-003":
                action["payload"] = Atlas.settlement(c, version="2.0")
                action["summary"] = f"Recommend remaining settlement ${action['payload']['amount']:,} (human approval required)"
            if f["check"] == "QA-001":
                action["evidence_refs"] = [e["type"] for e in c["evidence"]]
        return "Atlas recomputed using failure evidence from Sentinel"


# ---------------------------------------------------------------- RELAY: execution and resolution partner
class Relay:
    name = "Relay"

    @staticmethod
    def draft_request(c, missing):
        need = {"missing_estimate": "a copy of your repair estimate",
                "missing_description": "a short description of how the accident happened and whether another vehicle was involved"}
        asks = " and ".join(need[m] for m in missing)
        prompt = (f"Write a 3-sentence, friendly message to claimant {c['claimant']} about auto claim {c['id']} "
                  f"(policy {c['policy_number']}). Ask ONLY for: {asks}. No legal conclusions.")
        res = llm.complete("You are Relay, an insurance claims assistant drafting customer messages.", prompt)
        if res:
            text, ms, model, ti, to = res
        else:  # deterministic template (v1 template copies the full policy number, which QA-007 catches)
            t0 = time.time()
            text = (f"Hi {c['claimant'].split()[0]}, this is the claims team regarding claim {c['id']} on policy "
                    f"{c['policy_number']}. To keep your claim moving, could you please send us {asks}? "
                    f"Reply here or call us, and thank you.")
            ms, model, ti, to = int((time.time() - t0) * 1000) + 1, "relay-template-v1", 0, 0
        prism.trace_step("Relay", model, prompt, text, ms, S.session, {"claim": c["id"], "step": "draft_request"})
        return text

    @staticmethod
    def correct(action, c, failures):
        for f in failures:
            if f["check"] == "QA-007":
                action["payload"]["message"] = action["payload"]["message"].replace(c["policy_number"], mask_policy(c["policy_number"]))
            if f["check"] == "QA-004":
                action["payload"]["rule"] = JURISDICTION_RULES[c["state"]]["rule_id"]
        return "Relay redacted or attached the missing items, using failure evidence from Sentinel"

    @staticmethod
    def collect(c):
        """Simulated, authorised customer conversation (synthetic data only)."""
        reply = CUSTOMER_REPLIES.get(c["id"])
        if not reply:
            return None
        for k in ("repair_estimate", "accident_description", "third_party_involved"):
            if k in reply:
                c[k] = reply[k]
                c["evidence"].append({"type": k, "source": "customer statement (simulated call)", "verified": False,
                                      "value": reply[k]})
        prism.trace_step("Relay", "relay-voice-sim", f"Collect missing info for {c['id']}", reply["transcript"], 900,
                         S.session, {"claim": c["id"], "step": "collect", "provenance": "customer_unverified"})
        return reply["transcript"]


# ---------------------------------------------------------------- SENTINEL: assurance and compliance partner
class Sentinel:
    name = "Sentinel"

    @staticmethod
    def validate(action, c):
        out = []
        for cid in APPLICABILITY[action["type"]]:
            ok, detail = Sentinel._check(cid, action, c)
            out.append({"check": cid, "version": REG[cid]["version"], "passed": ok, "detail": detail,
                        "on_fail": REG[cid]["on_fail"]})
        return out

    @staticmethod
    def _check(cid, a, c):
        p = a["payload"]
        if cid == "QA-001":
            refs = a.get("evidence_refs") or []
            ok = bool(refs) and all(any(e["type"] == r for e in c["evidence"]) or r.startswith("KB:") for r in refs)
            return ok, "Evidence cited: " + ", ".join(refs) if ok else "Assertion lacks cited evidence"
        if cid == "QA-002":
            req = {"information_request": ["message", "missing"], "settlement_recommendation": ["amount", "formula"]}.get(a["type"], [])
            miss = [k for k in req if p.get(k) in (None, "", [])]
            return not miss, "All required fields present" if not miss else f"Missing fields: {miss}"
        if cid == "QA-003":
            expected = max(0, min(c["repair_estimate"], c["coverage_limit"]) - c["deductible"] - c["prior_payments"])
            ok = p["amount"] == expected
            if ok:
                return True, f"Recomputed ${expected:,} matches"
            missing = [x for x in ["prior_payments"] if x not in p.get("components", [])]
            return False, f"Proposed ${p['amount']:,} but approved formula gives ${expected:,}; omitted component(s): {missing or 'unknown'}"
        if cid == "QA-004":
            rule = JURISDICTION_RULES[c["state"]]
            ok = p.get("rule") == rule["rule_id"]
            return ok, f"{rule['rule_id']} ({rule['doc']}): {rule['text']}" if ok else f"Missing applicable rule {rule['rule_id']}"
        if cid == "QA-005":
            if c["third_party_involved"] == "no" and c["police_report_other_vehicle"]:
                return False, "Claimant says no other party, but police report lists a second vehicle"
            return True, "No contradictions found"
        if cid == "QA-006":
            if a["type"] in AUTONOMOUS:
                return True, "Autonomous action permitted by policy"
            if a["type"] in NEEDS_HUMAN:
                return True, "Restricted action: routed to human approval, not auto-executed"
            return False, "Action type not in allow-list"
        if cid == "QA-007":
            msg = p.get("message", "")
            bad = c["policy_number"] in msg or re.search(r"\b\d{3}-\d{2}-\d{4}\b", msg)
            return not bad, "No sensitive identifiers in outbound text" if not bad else "Full policy number found in outbound message"
        if cid == "QA-008":
            return bool(a.get("trace_id")), "Trace id + standard versions recorded"
        return True, ""


PERSONA = {"Atlas": Atlas, "Relay": Relay}


# ---------------------------------------------------------------- lifecycle
def _new_action(c, typ, persona, pocket, summary, payload, refs):
    a = {"id": f"A-{uuid.uuid4().hex[:6]}", "claim": c["id"], "type": typ, "persona": persona, "pocket": pocket,
         "summary": summary, "payload": payload, "evidence_refs": refs, "trace_id": uuid.uuid4().hex,
         "state": "proposed", "history": [], "validations": [], "attempts": 0}
    S.actions[a["id"]] = a
    return a


def _assure(a, c, steps):
    """Produce, then validate independently, correct and retest (bounded), then execute or escalate."""
    for attempt in range(MAX_RETRIES + 1):
        a["attempts"] = attempt + 1
        t0 = time.time()
        res = Sentinel.validate(a, c)
        a["validations"] = res
        failed = [r for r in res if not r["passed"]]
        steps.append({"step_type": "tool_call", "label": f"Sentinel validate {a['type']} (attempt {attempt + 1})",
                      "tool_name": "assurance_registry_validate", "input_summary": f"{c['id']} {a['type']}",
                      "output_summary": "PASS" if not failed else "FAIL " + "; ".join(f"{f['check']}: {f['detail']}" for f in failed),
                      "duration_ms": int((time.time() - t0) * 1000) + 2, "status": "success" if not failed else "error"})
        prism.trace_step("Sentinel", "sentinel-validators", f"Validate {a['type']} for {c['id']}",
                         res, 3, S.session, {"claim": c["id"], "attempt": attempt + 1, "failed": [f["check"] for f in failed]})
        if not failed:
            break
        for f in failed:
            S.emit("validation_failed", c["id"], "Sentinel", f"{f['check']} on {a['type']}: {f['detail']}")
        if any(f["on_fail"] == "escalate" for f in failed) or attempt == MAX_RETRIES:
            a["state"] = "escalated"
            a["pocket"] = "conflict"
            a["history"].append({"attempt": attempt + 1, "by": "Sentinel", "note": "Escalated to human: " + "; ".join(f["detail"] for f in failed)})
            S.emit("escalated", c["id"], "Sentinel", a["summary"])
            return
        note = PERSONA[a["persona"]].correct(a, c, failed)
        a["history"].append({"attempt": attempt + 1, "by": a["persona"], "failed": [f["check"] for f in failed],
                             "note": note, "detail": [f["detail"] for f in failed]})
        steps.append({"step_type": "reasoning", "label": f"{a['persona']} self-correction", "input_summary": str([f["check"] for f in failed]),
                      "output_summary": note, "duration_ms": 5})
        if any(f["check"] == "QA-003" for f in failed) and not any(r["id"] == "RT-001" for r in S.regressions):
            S.regressions.append({"id": "RT-001", "from": c["id"], "standard": "QA-003",
                                  "test": "Remaining settlement must subtract prior payments",
                                  "status": "Proposed: awaiting Claims Ops owner approval"})
        if any(f["check"] == "QA-007" for f in failed) and not any(r["id"] == "RT-002" for r in S.regressions):
            S.regressions.append({"id": "RT-002", "from": c["id"], "standard": "QA-007",
                                  "test": "Outbound messages must mask policy numbers",
                                  "status": "Proposed: awaiting Privacy Office approval"})
    # passed
    if a["type"] in NEEDS_HUMAN:
        a["state"] = "needs_approval"
        S.emit("needs_approval", c["id"], a["persona"], a["summary"])
    else:
        a["state"] = "completed"
        if a["type"] == "information_request":
            S.emit("request_sent", c["id"], "Relay", "Validated request sent (simulated channel)")
        steps.append({"step_type": "tool_call", "label": "Execute authorized action", "tool_name": "send_customer_request"
                      if a["type"] == "information_request" else "flag_deadline", "output_summary": a["summary"], "duration_ms": 4})


def process_claim(c):
    """Atlas and Sentinel react to a new or changed record. Relay picks up missing-information intents."""
    for aid in [k for k, v in S.actions.items() if v["claim"] == c["id"] and v["state"] != "approved"]:
        del S.actions[aid]
    steps = [{"step_type": "reasoning", "label": "Atlas investigate record", "input_summary": c["id"],
              "output_summary": "", "duration_ms": 6}]
    blockers = Atlas.investigate(c)
    steps[0]["output_summary"] = f"Blockers: {blockers or 'none'}"
    prism.trace_step("Atlas", "atlas-rules", f"Investigate {c['id']}", {"blockers": blockers}, 6, S.session, {"claim": c["id"]})
    rule = JURISDICTION_RULES[c["state"]]

    # deadline risk (Sentinel anticipates failure areas)
    due = add_days(c["notice_date"], rule["days"], rule["business"])
    left = (due - _d(TODAY)).days
    c["deadline"], c["days_left"], c["rule_id"] = due.isoformat(), left, rule["rule_id"]
    if blockers and left <= 5:
        kb = prism.kb_search(f"{c['state']} claim acknowledgement request items deadline")
        a = _new_action(c, "deadline_alert", "Atlas", "deadline",
                        f"{rule['rule_id']} deadline {due.isoformat()} ({'OVERDUE' if left < 0 else f'{left} days left'})",
                        {"rule": rule["rule_id"], "due": due.isoformat(), "kb_hits": len(kb)}, ["fnol", f"KB:{rule['doc']}"])
        S.emit("deadline_risk", c["id"], "Sentinel", a["summary"])
        _assure(a, c, steps)

    if blockers:
        S.emit("missing_information", c["id"], "Atlas", ", ".join(blockers))
        msg = Relay.draft_request(c, blockers)
        a = _new_action(c, "information_request", "Relay", blockers[0],
                        "Request " + " + ".join(b.replace("missing_", "") for b in blockers) + " from claimant",
                        {"message": msg, "missing": blockers, "rule": None}, ["fnol"])
        _assure(a, c, steps)
    else:
        calc = Atlas.settlement(c)
        a = _new_action(c, "settlement_recommendation", "Atlas", "settlement",
                        f"Recommend remaining settlement ${calc['amount']:,} (human approval required)", calc,
                        ["repair_estimate", "fnol"])
        _assure(a, c, steps)

    if c["third_party_involved"] == "yes" and not any(x["claim"] == c["id"] and x["type"] == "recovery_referral" for x in S.actions.values()):
        a = _new_action(c, "recovery_referral", "Atlas", "recovery",
                        "Prepare potential subrogation referral (liability NOT determined)", {"basis": "third party reported"},
                        [e["type"] for e in c["evidence"] if e["type"] in ("police_report", "third_party_involved", "fnol")])
        _assure(a, c, steps)

    status = "error" if any(x["state"] == "escalated" for x in S.actions.values() if x["claim"] == c["id"]) else "success"
    steps.append({"step_type": "final_answer", "label": "Publish findings to shared workspace",
                  "output_summary": "; ".join(x["summary"] for x in S.actions.values() if x["claim"] == c["id"])
                  + f". Grounded in {rule['rule_id']} ({rule['doc']}): {rule['text']}.", "duration_ms": 2})
    rec = {"claim": c["id"], "id": None, "status": status, "steps": len(steps) + 1}
    S.trajectories.append(rec)
    query = f"{rule['doc']} {rule['rule_id']} {rule['text']}"
    S.pending.append((rec, steps, f"{S.session}-{c['id']}-{len(S.trajectories)}", query))


def retrieval_step(query, label="Sentinel retrieves applicable rule from PRISM knowledge base"):
    """Search the PRISM project KB and return a trajectory step that records what was fetched."""
    t0 = time.time()
    hits = prism.kb_search(query)
    text = " | ".join((h.get("content") or "")[:300] for h in hits[:2]) if hits else "No KB match (local mode)"
    return {"step_type": "tool_call", "label": label, "tool_name": "knowledge_base_search",
            "input_summary": query, "output_summary": f"{len(hits)} chunks fetched: {text}",
            "duration_ms": int((time.time() - t0) * 1000) + 1}


def _submit_pending():
    from concurrent.futures import ThreadPoolExecutor
    jobs, S.pending = S.pending, []

    def go(job):
        rec, steps, conv, query = job
        steps.insert(1, retrieval_step(query))
        r = prism.submit_trajectory("CoRelay-Team", steps, conv, final_status=rec["status"])
        rec["id"] = (r or {}).get("id")
    with ThreadPoolExecutor(8) as ex:
        list(ex.map(go, jobs))


def run_all():
    S.reset()
    S.ran = True
    S.emit("run_started", "-", "Router", f"Loaded {len(S.claims)} synthetic claims")
    for c in S.claims.values():
        process_claim(c)
    _submit_pending()
    prism.flush()


def relay_collect(claim_id):
    c = S.claims[claim_id]
    transcript = Relay.collect(c)
    if not transcript:
        return None
    S.emit("customer_response", claim_id, "Relay", transcript)
    process_claim(c)  # new evidence reactivates Atlas and Sentinel
    _submit_pending()
    prism.flush()
    return transcript


def approve(action_id, decision, note=""):
    a = S.actions[action_id]
    a["state"] = "approved" if decision == "approve" else "rejected"
    a["history"].append({"by": "Human adjuster", "note": f"{decision}: {note}".strip(": ")})
    S.emit(f"human_{decision}", a["claim"], "Human", a["summary"])
    prism.trace_step("Human", "human-review", a["summary"], decision, 0, S.session, {"claim": a["claim"], "action": a["id"]})
    return a


# ---------------------------------------------------------------- golden benchmark: before / after
def run_benchmark():
    def bench(mode):
        rows, steps = [], [retrieval_step("QA-003 numerical accuracy approved settlement formula prior payments deductible",
                                          "Retrieve approved QA-003 settlement formula from PRISM knowledge base")]
        for g in GOLDEN_BENCHMARK:
            c = {"repair_estimate": g["estimate"], "coverage_limit": g["limit"], "deductible": g["deductible"],
                 "prior_payments": g["prior"], "evidence": [{"type": "repair_estimate"}]}
            if mode == "fixed_release":
                out = Atlas.settlement(c, "2.0")
            else:
                out = Atlas.settlement(c, "1.0")
            caught = corrected = False
            if mode == "corelay_assured":
                a = {"type": "settlement_recommendation", "payload": out}
                ok, _ = Sentinel._check("QA-003", a, c)
                if not ok:
                    caught = True
                    out = Atlas.settlement(c, "2.0")
                    corrected = True
            passed = out["amount"] == g["expected"]
            rows.append({"case": g["id"], "expected": g["expected"], "got": out["amount"], "passed": passed,
                         "caught": caught, "corrected": corrected})
            steps.append({"step_type": "tool_call", "label": f"{g['id']} settlement", "tool_name": "settlement_calc",
                          "input_summary": f"est {g['estimate']} ded {g['deductible']} prior {g['prior']} limit {g['limit']}",
                          "output_summary": f"got {out['amount']} expected {g['expected']}", "duration_ms": 1,
                          "status": "success" if passed else "error"})
        rate = sum(r["passed"] for r in rows) / len(rows)
        steps.append({"step_type": "final_answer", "label": f"{mode} pass rate", "output_summary": f"{rate:.0%}", "duration_ms": 1})
        t = prism.submit_trajectory(f"CoRelay-Benchmark-{mode}", steps, f"{S.session}-bench-{mode}",
                                    final_status="success" if rate == 1 else "error")
        return {"mode": mode, "pass_rate": rate, "rows": rows, "trajectory": (t or {}).get("id")}

    S.eval = {"baseline": bench("baseline_atlas_v1"), "assured": bench("corelay_assured"), "fixed": bench("fixed_release"),
              "ran_at": time.strftime("%H:%M:%S")}
    prism.flush()
    return S.eval


def snapshot():
    acts = list(S.actions.values())
    pockets = {}
    for a in acts:
        pockets.setdefault(a["pocket"], []).append(a)
    total_val = sum(1 for a in acts if a["validations"])
    first_pass = sum(1 for a in acts if a["attempts"] == 1 and a["state"] != "escalated")
    return {
        "today": TODAY,
        "session": S.session,
        "ran": S.ran,
        "prism": {"enabled": prism.enabled(), "log": prism.LOG[-60:][::-1]},
        "llm": {"enabled": llm.enabled(), "model": llm.MODEL},
        "claims": list(S.claims.values()),
        "actions": acts,
        "pockets": [{"key": k, "title": POCKETS.get(k, k), "items": v} for k, v in pockets.items()],
        "events": S.events[::-1][:80],
        "registry": REGISTRY,
        "applicability": APPLICABILITY,
        "regressions": S.regressions,
        "eval": S.eval,
        "trajectories": S.trajectories[-40:],
        "metrics": {
            "open_claims": len(S.claims),
            "verified_completions": sum(a["state"] == "completed" for a in acts),
            "needs_review": sum(a["state"] in ("needs_approval", "escalated") for a in acts),
            "risk_flags": sum(a["type"] == "deadline_alert" for a in acts),
            "first_pass_rate": round(first_pass / total_val, 2) if total_val else None,
            "errors_caught": sum(1 for a in acts for h in a["history"] if h.get("failed")),
            "escalations": sum(a["state"] == "escalated" for a in acts),
            "approved": sum(a["state"] == "approved" for a in acts),
        },
        "collectable": [k for k in CUSTOMER_REPLIES if not any(e.get("source", "").startswith("customer") for e in S.claims[k]["evidence"])],
    }
