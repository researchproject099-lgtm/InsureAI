# Public claims-handling timeframes (knowledge base)

Summaries are paraphrased from publicly available regulations, for a hackathon prototype only.
They are not legal advice. Check the official source before relying on any of them.

## NY-REG64: New York, 11 NYCRR Part 216 (Insurance Regulation 64)
- Source: https://www.dfs.ny.gov/industry_guidance/regulations (11 NYCRR 216, "Unfair Claims Settlement Practices and Claim Cost Control Measures")
- Rule NY-216.4: the insurer acknowledges a claim notice within 15 business days.
- Rule NY-216.5: the insurer asks for any forms or items it needs within 15 business days of receiving notice of the claim.
- Rule NY-216.6: the insurer affirms or denies liability within 15 business days of receiving a properly executed proof of claim. If it needs more time, it tells the claimant in writing, and does so again every 30 calendar days.
- Rule NY-216.6-PAY: the insurer pays within 5 business days after the claim is settled.

## CA-FCSPR: California, 10 CCR §2695 (Fair Claims Settlement Practices Regulations)
- Source: https://www.insurance.ca.gov/01-consumers/130-laws-regs-hearings/ (10 CCR 2695.5 and 2695.7)
- Rule CA-2695.5(e): within 15 calendar days of notice, the insurer acknowledges the claim, gives the necessary forms and instructions, and starts the investigation.
- Rule CA-2695.7(b): the insurer accepts or denies the claim within 40 calendar days of receiving proof of claim. If it needs more time, it notifies the claimant in writing every 30 calendar days.
- Rule CA-2695.7(h): the insurer pays within 30 calendar days of accepting the claim.

## TX-542: Texas Insurance Code, Chapter 542, Subchapter B (Prompt Payment of Claims)
- Source: https://statutes.capitol.texas.gov/Docs/IN/htm/IN.542.htm
- Rule TX-542.055: within 15 days of notice (30 days for surplus lines), the insurer acknowledges the claim, starts its investigation, and asks for the items it reasonably needs from the claimant.
- Rule TX-542.056: the insurer accepts or rejects the claim within 15 business days of receiving all the items it requested.
- Rule TX-542.057: the insurer pays within 5 business days of notifying the claimant that the claim is accepted.

## NAIC-902: NAIC Unfair Property/Casualty Claims Settlement Practices Model Regulation (#902)
- Source: https://content.naic.org/model-laws (Model Regulation 902)
- Rule NAIC-902-ACK: the insurer acknowledges a claim within 15 days.
- Rule NAIC-902-INV: the insurer completes its investigation within 30 days of notice, unless the investigation cannot reasonably be completed in that time.
- Rule NAIC-902-DEC: the insurer accepts or denies within 21 days of receiving proof of loss.

## Operational principles used by CoRelay
- Ask the claimant only for information that is needed to move the claim forward (data minimisation).
- Never put a full policy number, a date of birth or a government ID in outbound messages.
- Coverage decisions, liability decisions, settlements and payments always go to a human adjuster.
