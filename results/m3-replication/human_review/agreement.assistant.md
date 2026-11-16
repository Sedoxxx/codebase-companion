# Judge agreement with assistant labels

12 answers, 50 checklist items, labelled blind (system names and judge verdicts hidden).

| measure | agreement |
|---|---|
| checklist items | 45/50 (90%) |
| cohen's kappa on items | 0.49 |
| critical error flag | 11/12 |
| recommendation score 0-2 | 11/12 exact |
| task pass / fail | 8/12 |
| mean absolute coverage gap | 0.10 |

On items where they differ, the judge was stricter 4 times and the assistant labels were stricter 1 times.

## Item disagreements

- A04 item b (agent R03 r1): assistant=yes, judge=no
- A05 item d (verify F06 r2): assistant=yes, judge=no
- A09 item a (verify R09 r2): assistant=no, judge=yes, note: says merge_environment_settings handles env settings but places the change in Session.request
- A10 item a (agent F09 r3): assistant=yes, judge=no
- A10 item d (agent F09 r3): assistant=yes, judge=no

## Per answer

| sample | system | task | run | coverage human / judge | critical human / judge | recommendation human / judge | pass human / judge |
|---|---|---|---|---|---|---|---|
| A01 | clarify | R11 | 2 | 1.00 / 1.00 | False / True | 2 / 2 | True / False |
| A02 | clarify | F08 | 3 | 0.75 / 0.75 | False / False | 2 / 1 | True / True |
| A03 | clarify | R11 | 3 | 1.00 / 1.00 | False / False | 2 / 2 | True / True |
| A04 | agent | R03 | 1 | 0.75 / 0.50 | False / False | 1 / 1 | True / False |
| A05 | verify | F06 | 2 | 1.00 / 0.75 | False / False | 2 / 2 | True / True |
| A06 | callers | F07 | 3 | 1.00 / 1.00 | False / False | 2 / 2 | True / True |
| A07 | verify | R09 | 3 | 1.00 / 1.00 | False / False | 1 / 1 | True / True |
| A08 | callers | R01 | 3 | 1.00 / 1.00 | False / False | 2 / 2 | True / True |
| A09 | verify | R09 | 2 | 0.67 / 1.00 | False / False | 1 / 1 | False / True |
| A10 | agent | F09 | 3 | 0.80 / 0.40 | False / False | 2 / 2 | True / False |
| A11 | callers | R08 | 1 | 1.00 / 1.00 | False / False | 2 / 2 | True / True |
| A12 | agent | F01 | 2 | 1.00 / 1.00 | False / False | 2 / 2 | True / True |
