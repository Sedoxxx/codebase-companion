# M4 review artifacts

This folder holds everything behind [../REVIEW.md](../REVIEW.md), our review of [lecture-notes-cub/lecture-notes](https://github.com/lecture-notes-cub/lecture-notes) at commit `73aebc0aa141125e002f84f3492ad96fe08e894e`.

| path | what is in it |
|---|---|
| [prompts/](prompts/) | the exact prompts we gave the two agents. Claude Code got three section prompts (`claude-1-m3-choice.md`, `claude-2-tools-decisions.md`, `claude-3-safety.md`). Codex got one full-review prompt (`codex-full-review.md`) |
| [raw-outputs/](raw-outputs/) | the agents' answers, unedited. `codex-findings-update.md` holds the three findings from Danil's later Codex run |
| [findings-table.md](findings-table.md) | every model finding marked confirmed, rejected or unclear, with how we checked it and whether the two models agreed |
| [evidence/](evidence/) | our own offline checks over their traces, no model calls. `verify.py` recomputes the tables, pass^3 and the transcript-copy control. `verify_claims.py` and `verify_m3_choice.py` test specific model claims. Their outputs (`*.csv`, `*_output.txt`) are saved next to them |
| [injection/](injection/) | our prompt-injection runs against their real agent (`qwen3:4b` via Ollama): script, payloads, notes, traces and a summary |
| [slides/](slides/) | `slides.pdf` and its source `slides.html` for 3 December. `poster-codex-draft.pdf` is Danil's first poster draft made with Codex |

How to rerun the offline checks, from an LF checkout of their repo:

```
python -X utf8 review/evidence/verify.py /path/to/lecture-notes
python -X utf8 review/evidence/verify_claims.py /path/to/lecture-notes
python -X utf8 review/evidence/verify_m3_choice.py /path/to/lecture-notes
```

The injection runs need Ollama with `qwen3:4b` and their package installed. See [injection/README.md](injection/README.md).
