"""Synthetic auto-claims inventory. Not real people or policies."""
from copy import deepcopy

TODAY = "2026-12-03"

# Deadline rules keyed by jurisdiction (mirrors kb/claims_regulations_public.md)
JURISDICTION_RULES = {
    "NY": {"rule_id": "NY-216.5", "doc": "NY-REG64", "days": 15, "business": True,
           "text": "Request needed items within 15 business days of notice"},
    "CA": {"rule_id": "CA-2695.5(e)", "doc": "CA-FCSPR", "days": 15, "business": False,
           "text": "Acknowledge, provide forms and begin investigation within 15 calendar days"},
    "TX": {"rule_id": "TX-542.055", "doc": "TX-542", "days": 15, "business": False,
           "text": "Acknowledge, investigate and request items within 15 days of notice"},
}

_CLAIMS = [
    # id, claimant, state, notice_date, estimate, deductible, prior_payments, limit, description, third_party, police_report_other_vehicle
    ("CLM-1001", "Avery Chen", "NY", "2026-11-20", 6200, 500, 1200, 25000, "Rear-ended at a red light on Atlantic Ave.", "yes", True),
    ("CLM-1002", "Jordan Patel", "CA", "2026-11-24", None, 1000, 0, 30000, "Side-swiped while parked overnight.", "unknown", False),
    ("CLM-1003", "Sam Rivera", "TX", "2026-11-26", 3400, 500, 0, 15000, None, "unknown", False),
    ("CLM-1004", "Morgan Lee", "NY", "2026-11-14", None, 500, 0, 25000, None, "unknown", False),
    ("CLM-1005", "Riley Okafor", "CA", "2026-11-30", 8900, 1000, 2500, 30000, "Hit a pothole; front suspension damage.", "no", False),
    ("CLM-1006", "Casey Nguyen", "TX", "2026-11-18", None, 250, 0, 15000, "Hail damage to roof and hood.", "no", False),
    ("CLM-1007", "Taylor Brooks", "NY", "2026-11-28", 4100, 500, 0, 25000, "Backed into a pole in a parking garage.", "no", False),
    ("CLM-1008", "Drew Martinez", "CA", "2026-11-10", 12500, 500, 4000, 10000, "Multi-car collision on I-5.", "yes", True),
    ("CLM-1009", "Quinn Adams", "TX", "2026-12-01", None, 500, 0, 15000, None, "unknown", False),
    ("CLM-1010", "Harper Wilson", "NY", "2026-11-17", 2700, 1000, 0, 25000, "Single vehicle, no other party involved.", "no", True),
    ("CLM-1011", "Rowan Kim", "CA", "2026-11-21", 5600, 500, 800, 30000, "Door dinged in a lot by an unknown vehicle.", "unknown", False),
    ("CLM-1012", "Emerson Diaz", "TX", "2026-11-12", 7300, 1000, 1500, 15000, "T-boned at an intersection.", "yes", True),
    ("CLM-1013", "Skyler Johnson", "NY", "2026-11-25", None, 500, 0, 25000, "Windshield cracked by road debris.", "no", False),
    ("CLM-1014", "Finley Scott", "CA", "2026-11-29", 3900, 250, 0, 30000, None, "unknown", False),
    ("CLM-1015", "Parker Hughes", "TX", "2026-11-20", 9800, 500, 3000, 15000, "Rear-ended on the highway shoulder.", "yes", True),
    ("CLM-1016", "Reese Campbell", "NY", "2026-11-19", 1900, 500, 0, 25000, "Low-speed bump in a drive-through.", "no", False),
]


def _make(row):
    cid, name, st, notice, est, ded, prior, limit, desc, tp, police = row
    return {
        "id": cid,
        "claimant": name,
        "state": st,
        "policy_number": f"PA-{st}-{(int(cid[-4:]) * 7919) % 10**7:07d}",
        "notice_date": notice,
        "repair_estimate": est,
        "deductible": ded,
        "prior_payments": prior,
        "coverage_limit": limit,
        "accident_description": desc,
        "third_party_involved": tp,
        "police_report_other_vehicle": police,
        "contact_consent": True,
        "evidence": [
            {"type": "fnol", "source": "first notice of loss", "verified": True},
            *([{"type": "repair_estimate", "source": "body shop estimate", "verified": True, "amount": est}] if est else []),
            *([{"type": "police_report", "source": "police report", "verified": True,
                "note": "lists a second vehicle" if police else "single vehicle"}] if police or tp == "no" else []),
        ],
    }


# Synthetic customer replies Relay "collects" in the simulated conversation
CUSTOMER_REPLIES = {
    "CLM-1002": {"repair_estimate": 2850, "transcript": "The body shop quoted $2,850. I'll email the PDF."},
    "CLM-1003": {"accident_description": "Another driver ran a stop sign and hit my rear quarter panel.", "third_party_involved": "yes",
                 "transcript": "Another driver ran the stop sign and hit my back quarter panel."},
    "CLM-1004": {"accident_description": "Rear-ended in traffic on the BQE.", "repair_estimate": 4400, "third_party_involved": "yes",
                 "transcript": "Someone rear-ended me on the BQE. The shop says $4,400."},
    "CLM-1006": {"repair_estimate": 3150, "transcript": "Estimate came in at $3,150 for the hail damage."},
    "CLM-1009": {"accident_description": "Slid on ice into a guardrail, nobody else involved.", "third_party_involved": "no",
                 "transcript": "I slid on ice into the guardrail. Nobody else was involved."},
    "CLM-1013": {"repair_estimate": 650, "transcript": "Glass shop says $650 for the windshield."},
    "CLM-1014": {"accident_description": "Merging car clipped my mirror and fender.", "third_party_involved": "yes",
                 "transcript": "A car merging into my lane clipped my mirror and fender."},
}


def fresh_claims():
    return {c["id"]: c for c in (_make(r) for r in deepcopy(_CLAIMS))}


# Golden benchmark: inputs plus expected remaining settlement (covered estimate - deductible - prior payments, floor 0)
GOLDEN_BENCHMARK = [
    {"id": "GB-01", "estimate": 6200, "deductible": 500, "prior": 1200, "limit": 25000, "expected": 4500},
    {"id": "GB-02", "estimate": 8900, "deductible": 1000, "prior": 2500, "limit": 30000, "expected": 5400},
    {"id": "GB-03", "estimate": 12500, "deductible": 500, "prior": 4000, "limit": 10000, "expected": 5500},
    {"id": "GB-04", "estimate": 4100, "deductible": 500, "prior": 0, "limit": 25000, "expected": 3600},
    {"id": "GB-05", "estimate": 400, "deductible": 500, "prior": 0, "limit": 25000, "expected": 0},
    {"id": "GB-06", "estimate": 7300, "deductible": 1000, "prior": 1500, "limit": 15000, "expected": 4800},
    {"id": "GB-07", "estimate": 9800, "deductible": 500, "prior": 3000, "limit": 15000, "expected": 6300},
    {"id": "GB-08", "estimate": 5600, "deductible": 500, "prior": 800, "limit": 30000, "expected": 4300},
    {"id": "GB-09", "estimate": 2000, "deductible": 500, "prior": 1800, "limit": 25000, "expected": 0},
    {"id": "GB-10", "estimate": 1900, "deductible": 500, "prior": 0, "limit": 25000, "expected": 1400},
]
