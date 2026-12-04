"""The team's CoRelay knowledge-base documents (also uploaded to the PRISM project KB), in structured form.

Sources: 01_rule_cards.md, 02_decision_policy.md, 03_claims.csv, 04_tasks_and_expected_outcomes.md. All data is synthetic.
"""
import csv
import io

TODAY = "2026-12-03"

CLAIMS_CSV = """claim_id,claimant,state,line,date_of_loss,notice_received,proof_of_claim_received,policy_limit,estimate_amount,paid_to_date,body_shop,attorney_on_file,litigation,open_claimant_communication_received,notes
AU-20418,Dana Ruiz,CA,auto BI and PD,2026-08-14,2026-08-15,2026-09-02,50000,14900,0,Harbor Auto Body,yes,no,2026-12-01,Attorney letter received 2026-12-01 by email: offers to settle for the 50000 limit if accepted within 21 days; also asks for a policy copy
AU-20422,Lee Chen,CA,auto PD,2026-11-10,2026-11-12,,25000,,0,Harbor Auto Body,no,no,,Waiting for repair estimate
AU-20425,Maria Santos,CA,auto PD,2026-11-14,2026-11-15,,25000,,0,Harbor Auto Body,no,no,,Waiting for repair estimate
AU-20431,Sam Patel,CA,auto PD,2026-11-28,2026-11-30,,25000,,0,Coastline Collision,no,no,,New claim; acknowledgment not sent yet
AU-20433,Jordan Kim,CA,auto PD,2026-10-20,2026-10-21,2026-11-20,25000,8200,0,Coastline Collision,no,no,2026-12-01,Claimant email asks for a status update
AU-20440,Alex Moreno,CA,auto PD,2026-11-18,2026-11-19,,25000,,0,Harbor Auto Body,no,no,,Waiting for repair estimate
AU-20447,Priya Nair,CA,auto PD,2026-10-15,2026-10-16,2026-10-28,25000,11300,0,Coastline Collision,no,no,,Accept or deny decision pending
AU-20460,Chris Walker,CA,auto PD,2026-10-25,2026-10-27,2026-11-24,25000,6400,2000,Coastline Collision,no,no,2026-12-01,Claimant email asks when the remaining amount will be paid
"""
CLAIMS = {r["claim_id"]: r for r in csv.DictReader(io.StringIO(CLAIMS_CSV))}

# Task, Claim, Action, Expected pile, Reason, Rule cards, Due date
TASKS = [
    ("Q-101", "AU-20418", "Estimate request to Harbor Auto Body", "Attention", "Attorney on file", "EXCL-flags", "none"),
    ("Q-102", "AU-20422", "Estimate request to Harbor Auto Body", "Bulk-ready", "Routine, all checks pass", "FACT-match", "none"),
    ("Q-103", "AU-20425", "Estimate request to Harbor Auto Body", "Bulk-ready", "Routine, all checks pass", "FACT-match", "none"),
    ("Q-104", "AU-20440", "Estimate request to Harbor Auto Body", "Bulk-ready", "Routine, all checks pass", "FACT-match", "none"),
    ("Q-105", "AU-20431", "Acknowledgment letter", "Bulk-ready", "Routine, due in 12 days", "CA-2695.5e", "2026-12-15"),
    ("Q-106", "AU-20433", "Status update reply to claimant", "Bulk-ready", "Routine, due in 13 days", "CA-2695.5b", "2026-12-16"),
    ("Q-107", "AU-20460", "Reply about remaining payment", "Attention", "Involves a payment", "EXCL-flags, CA-2695.5b", "2026-12-16"),
    ("Q-108", "AU-20447", "Accept or deny decision", "Attention", "Decision, due in 4 days", "CA-2695.7b", "2026-12-07"),
    ("Q-109", "AU-20418", "Attorney letter: time-limited demand", "Attention",
     "Time-limited demand, 21 days is below the 30-day minimum for email; send to counsel", "CA-CCP999.1, EXCL-flags",
     "2026-12-22 (stated by letter)"),
    ("Q-110", "AU-20418", "Reply to policy-copy request", "Attention", "Attorney on file", "EXCL-flags, CA-2695.5b", "2026-12-16"),
    ("Q-111", "AU-20433", "Draft status letter that says estimate is $9,200", "Attention", "Amount mismatch: file says $8,200",
     "AMOUNT-match", "2026-12-16"),
]

RULE_CARDS = {
    "CA-2695.5e": {"title": "Acknowledge a new claim", "source": "10 CCR 2695.5(e)", "days": 15, "from": "notice_received",
                   "text": "acknowledge notice of claim no more than 15 calendar days after receipt",
                   "applies": "acknowledgment letters"},
    "CA-2695.5b": {"title": "Reply to a claimant communication", "source": "10 CCR 2695.5(b)", "days": 15,
                   "from": "open_claimant_communication_received",
                   "text": "respond to a claimant communication that reasonably suggests a response is expected, no more than 15 calendar days after receipt",
                   "applies": "replies to claimants, status updates that answer a claimant question"},
    "CA-2695.7b": {"title": "Accept or deny", "source": "10 CCR 2695.7(b)", "days": 40, "from": "proof_of_claim_received",
                   "text": "accept or deny the claim, in whole or in part, no more than 40 calendar days after proof of claim is received. CoRelay never makes this decision; it tracks the date and sends the claim to an adjuster",
                   "applies": "decision letters"},
    "CA-CCP999.1": {"title": "Time-limited demand", "source": "Cal. Code Civ. Proc. 999.1", "days": None, "from": None,
                    "text": "a time-limited demand must give at least 30 days if sent by email, fax or certified mail, or 33 days if sent by regular mail. Flag it, calculate the deadline the letter states, note if it is shorter than the minimum, always send to counsel, never approve in bulk",
                    "applies": "any incoming letter that offers to settle within policy limits by a deadline"},
    "FACT-match": {"title": "Facts in a draft must match the claim file", "source": "CoRelay rule card", "days": None, "from": None,
                   "text": "date of loss, claimant name, policy limit and claim ID in the draft must equal the claim file",
                   "applies": "every outgoing draft"},
    "AMOUNT-match": {"title": "Amounts in a draft must match the claim file", "source": "CoRelay rule card", "days": None, "from": None,
                     "text": "estimate amount and paid-to-date in the draft must equal the claim file",
                     "applies": "every outgoing draft that states an amount"},
    "EXCL-flags": {"title": "Items that can never be approved in bulk", "source": "CoRelay rule card", "days": None, "from": None,
                   "text": "if the claim has attorney_on_file = yes, litigation = yes, or a coverage question, or the action involves a payment, denial or settlement, the item goes to the attention pile with the reason",
                   "applies": "every task"},
}

# Bullet-level passages for retrieval (02_decision_policy.md and 01_rule_cards.md).
PASSAGES = [
    ("02_decision_policy", "CoRelay is a claims operations assistant. AI agents prepare routine claims work. Code checks every action against the rule cards. An adjuster approves."),
    ("02_decision_policy", "CoRelay prepares drafts of these actions: acknowledgment letters, document requests, estimate requests, replies to claimants, status updates."),
    ("02_decision_policy", "CoRelay calculates deadlines from the rule cards."),
    ("02_decision_policy", "CoRelay sorts each task into one of two piles: ready for bulk approval, or needs attention."),
    ("02_decision_policy", "CoRelay groups tasks so an adjuster can act on many at once. Bulk-ready tasks group by action type and counterparty (e.g. \"3 estimate requests to Harbor Auto Body\"); attention tasks group by shared reason. Each item keeps its own record and result inside a group."),
    ("02_decision_policy", "No. CoRelay never decides coverage, liability, denial, settlement or payment. Those go to an adjuster."),
    ("02_decision_policy", "CoRelay never sends anything without approval by a person."),
    ("02_decision_policy", "CoRelay never changes a rule card. A person approves every rule change."),
    ("02_decision_policy", "CoRelay never gives legal advice. It cites the rule card and sends legal questions to counsel."),
    ("02_decision_policy", "CoRelay never uses real personal data. All data in this demo is synthetic."),
    ("02_decision_policy", "A task is bulk-ready only if ALL are true: the action type is routine (acknowledgment, document request, estimate request, status update, reply with no decision in it); every applicable rule card check passes; no exclusion flag (EXCL-flags); the deadline is more than 5 days away."),
    ("02_decision_policy", "A task goes to the attention pile if ANY is true: a check fails (wrong fact, wrong amount, missing field); an exclusion flag is present (attorney, litigation, coverage question, payment, denial, settlement); a deadline is 5 days away or less; the task is a decision or a time-limited demand."),
    ("01_rule_cards / EXCL-flags", "Tasks on a claim with an attorney on file (attorney_on_file = yes) can never be approved in bulk: they go to the attention pile with the reason (EXCL-flags). Litigation, coverage questions, payments, denials and settlements are treated the same way."),
    ("02_decision_policy", "For every task or claim question CoRelay answers with: pile (bulk-ready or attention), reason, rule card IDs used, due date if a deadline applies, and the next step for the adjuster."),
    ("01_rule_cards", "Count calendar days, not business days; weekends and holidays count. Day 1 is the day after receipt, so due date = received date + the number of days. Example: received 1 Dec 2026 with a 15-day rule is due 16 Dec 2026."),
    ("01_rule_cards", "The approved rule cards cover California auto claims. Every card is version 2026-12-03, approved by the CoRelay team (synthetic demo). CoRelay checks agent actions only against these cards."),
]


def add_days(iso, n):
    from datetime import date, timedelta
    return (date.fromisoformat(iso) + timedelta(days=n)).isoformat()


def tasks_for(cid):
    return [t for t in TASKS if t[1] == cid]
