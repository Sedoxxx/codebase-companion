# Human review of M3 answers (blind)

12 answers (3 per variant, seed 2026), 50 checklist items. The variant name and the judge verdicts are
hidden. **Do not open `key.json`, `../judgments.jsonl`, the assistant label files or their agreement
reports until both human CSV files are filled in.** If you already inspected those verdicts, ask an
unexposed team member to label this packet and disclose the review conditions.

For guided terminal entry, run from the repository root:

```bash
python scripts/human_review.py review results/m3-replication
```

The command displays one blinded answer at a time and asks for the same labels described below.
Check the linked source against the frozen files in `data/snapshots/<repository>/` before answering.
It reads only the blind sheet and human CSV files, without loading the sample key, judge verdicts or
assistant labels. Every entered label is saved atomically; `q`, Ctrl-C or end-of-input pauses, and the
same command resumes without replacing completed labels. To correct a label or add a rationale, edit
the CSV directly. Do not regenerate the existing sample: `sample` refuses to overwrite a packet.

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
It refuses incomplete, duplicate or unexpected sample/item rows and changed sampled attempts.
No API calls are needed for review or agreement. Record the human reviewer, review date and any prior
exposure alongside the final results. The software cannot verify that a person supplied labels or
that the person remained blind. Human labeling is optional under the requester-approved source-review scope recorded in
[the M3 closeout](../../../docs/M3-closeout.md). Keep #43 open until the follow-up PR has passed the
required review/checks and merged. Merely implementing the workflow is not evidence of calibration.

## Assistant labels (already done)

`items.assistant.csv` and `answers.assistant.csv` hold labels produced blind by an AI assistant,
before `key.json` or the judgments were opened. They are not human labels. Their
agreement with the judge is in `agreement.assistant.md`
(`python scripts/human_review.py agreement results/m3-replication --labels assistant`). The human
files above stay blank until a team member fills them.

## Source-based follow-up (19 November 2026)

[review.validator.md](review.validator.md) records a second review of all 12 answers and 50 items,
with source-based rationales in `items.validator.csv` and `answers.validator.csv`. Reviewer identity,
prior exposure and label hashes are in `provenance.validator.json`; agreement is in
`agreement.validator.md`.
