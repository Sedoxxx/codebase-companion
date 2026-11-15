# Hybrid search: bounded development answer comparison

Question: do the optional hybrid search tools improve source-grounded, actionable answers compared with the same agent on the same source and development tasks? This is separate from frozen M3 and is not a holdout evaluation. The three tasks use familiar Requests and Flask repositories, so even a positive result would not establish generalization.

After independent review and merge, compare `agent`, `agent_hybrid` and `agent_hybrid_rerank` on D01–D03, one attempt per system and task, with one worker, gpt-6-luna, low reasoning effort and no paid judge. All systems must use the same committed checkout, snapshot/task fingerprints, settings and sole shared ledger. Earlier D01–D03 baseline runs used a different source fingerprint and cannot be silently reused. Confirm the local model and indexes are available before dispatch; no call should build a new paid-provider integration. Record which answers actually used `hybrid_search`: a mode that never calls it cannot establish a search effect.

Before reviewing results, independently source-audit each answer against each checklist and cited lines. Record checklist coverage, location, citation validity and unsupported or contradictory claims, critical error, and the existing recommendation 0–2 rubric. Apply the M2 pass rule using these agent-assessed labels; label them as independent coding-agent assessment, not human agreement or paid-judge scores. Per task compare loss of checklist facts, critical errors and recommendation scores as well as actionability, token use, settled agent cost and latency. A new critical error, lower recommendation or missing baseline-covered necessary fact fails the quality gate for that pair. If no useful quality improvement emerges, or measurements are incomplete or inconsistent, retain the lexical/default system. A null or negative finding is a valid result.

Suggested upper study limit is $0.10 in newly settled charges, subject to the coordinating agent's approval and the unchanged $10 per-process default. The evaluator does not enforce this separate study cap, continues after errors and a failed API call can retain its full reservation. Monitor the ledger and stop on accounting errors or before starting a run that could exceed the remaining cap; never treat unknown charges as zero. No paid judge or broader sweep is authorized by this plan alone. Run status before and after, preserve launch and global spent/reserved/available, and use a new output directory.

After those checks and with the provider key obtained through the documented procedure, a coordinator can run:

```sh
cd <reviewed-checkout>
HF_HOME=/private/tmp/hf-coderank COMPANION_HYBRID_INDEX_DIR=/private/tmp \
COMPANION_BUDGET_DB=/Users/danielkonev/Documents/ChatGPT/agen/work/private-api-budget.sqlite3 \
python -m companion eval --out <new-output-directory> --systems agent agent_hybrid agent_hybrid_rerank \
  --tasks dev --only D01,D02,D03 --runs 1 --workers 1 --no-judge --model gpt-6-luna --effort low
```

Use the pinned model environment and verify `companion.__file__`, the Git commit, the snapshot-index IDs and the existing ledger path before launching. Model loading is local and can be slow. This command is a proposal, not a substitute for enforcing the cap or the normal review/checks gate.
