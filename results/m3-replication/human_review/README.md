# Human review of M3 answers (blind)

12 answers (3 per variant, seed 2026), 50 checklist items. The variant name and the judge verdicts are
hidden. **Do not open `key.json` or `../judgments.jsonl` until both CSV files are filled in.**

Read each answer in [sheet.md](sheet.md), then fill:

1. **`items.csv`**: one row per checklist item. In `covered`, write `yes` if the answer states the core
   point of the fact correctly (paraphrase is fine; a citation without the fact is not enough; small
   details such as exact type names are not required). Otherwise write `no`. `note` is optional.
2. **`answers.csv`**: one row per answer.
   - `critical_error`: `yes` if the answer would materially mislead a developer (wrong execution path,
     wrong component, or a claim that contradicts the code), otherwise `no`.
   - `recommendation`: `0` = missing when needed, too vague, or contradicts the code; `1` = plausible
     location but misses an important dependency or part of the requirement; `2` = concrete locations,
     explains their role, covers essential dependencies and states remaining uncertainty. If the right
     conclusion is "no change needed", a clear explanation of that counts as 2.

This is the same rubric the judge uses (M1 section 4, `companion/judge.py`). Then run:

```bash
python scripts/human_review.py agreement results/m3-replication
```

The script writes `agreement.md` and `agreement.json`: item agreement, Cohen's kappa, critical-error and
recommendation agreement, and pass/fail agreement under the M2 pass rule.

## Assistant labels (already done)

`items.assistant.csv` and `answers.assistant.csv` hold labels produced blind by the Claude coding
assistant, before `key.json` or the judgments were opened. They are not human labels. Their
agreement with the judge is in `agreement.assistant.md`
(`python scripts/human_review.py agreement results/m3-replication --labels assistant`). The human
files above stay blank until a team member fills them.
