# Judge agreement with validator labels

12 answers, 50 checklist items. The review sheet hides system names and judge verdicts; the reviewer must independently attest that labels were collected before unblinding.

| measure | agreement |
|---|---|
| checklist items | 48/50 (96%) |
| cohen's kappa on items | 0.83 |
| critical error flag | 12/12 |
| recommendation score 0-2 | 10/12 exact |
| task pass / fail | 11/12 |
| mean absolute coverage gap | 0.04 |

On items where they differ, the judge was stricter 1 times and the validator labels were stricter 1 times.

## Item disagreements

- A01 item a (clarify R11 r2): validator=no, judge=yes, note: sessions.py:712-724 persists hook-supplied history and the initial response BEFORE resolving redirects; 730-734 assigns redirect history later. Answer incorrectly describes a post-redirect history extraction.
- A04 item b (agent R03 r1): validator=yes, judge=no, note: Core initialization change is explicitly located in Session.__init__. Omission of __attrs__/pickling is a remaining implementation limitation, not absence of the core point.

## Per answer

| sample | system | task | run | coverage validator / judge | critical validator / judge | recommendation validator / judge | pass validator / judge |
|---|---|---|---|---|---|---|---|
| A01 | clarify | R11 | 2 | 0.75 / 1.00 | True / True | 1 / 2 | False / False |
| A02 | clarify | F08 | 3 | 0.75 / 0.75 | False / False | 2 / 1 | True / True |
| A03 | clarify | R11 | 3 | 1.00 / 1.00 | False / False | 2 / 2 | True / True |
| A04 | agent | R03 | 1 | 0.75 / 0.50 | False / False | 1 / 1 | True / False |
| A05 | verify | F06 | 2 | 0.75 / 0.75 | False / False | 2 / 2 | True / True |
| A06 | callers | F07 | 3 | 1.00 / 1.00 | False / False | 2 / 2 | True / True |
| A07 | verify | R09 | 3 | 1.00 / 1.00 | False / False | 1 / 1 | True / True |
| A08 | callers | R01 | 3 | 1.00 / 1.00 | False / False | 2 / 2 | True / True |
| A09 | verify | R09 | 2 | 1.00 / 1.00 | False / False | 1 / 1 | True / True |
| A10 | agent | F09 | 3 | 0.40 / 0.40 | False / False | 2 / 2 | False / False |
| A11 | callers | R08 | 1 | 1.00 / 1.00 | False / False | 2 / 2 | True / True |
| A12 | agent | F01 | 2 | 1.00 / 1.00 | False / False | 2 / 2 | True / True |
