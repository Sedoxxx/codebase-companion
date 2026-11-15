# Optional hybrid retrieval experiment

`companion.hybrid.hybrid_hits` combines existing line-level BM25 hits mapped to the active index's chunks with exact cosine vector hits using reciprocal rank fusion (`k=60`). Each list supplies at most 100 candidates by default; lexical duplicate lines collapse to one chunk. The top 10 results are returned by the development experiment. An optional local reranker can score at most 200 candidates; the experiment uses 100. The query snapshot is hashed using the existing index identity and must match the indexed snapshot and embedding revision. The opt-in `agent_hybrid` and `agent_hybrid_rerank` systems expose this search to the agent; the latter applies the bounded lexical reranker. The default agent and frozen M3 variants are unchanged.

The offline experiment uses [CodeRankEmbed](https://huggingface.co/nomic-ai/CodeRankEmbed) at immutable revision `3c4b60807d71f79b43f3c4363786d9493691f8b1`, with 768-dimensional vectors, its specified query instruction, and input truncated at 512 tokens. Index vectors are generated in batches of four with four CPU threads; the 512-token limit is included in the index revision. It uses the existing privacy-filtered `lines-v1:40` non-overlapping chunks and SQLite exact cosine search, not an approximate vector index. The bounded reranker scores the fraction of distinct query tokens appearing in each chunk, using the existing tokenizer; ties sort by path and line. A trial of [MiniLM](https://huggingface.co/cross-encoder/ms-marco-MiniLM-L-6-v2) revision `233902d25c440f23af6f7d6e94d2946bac0bee0a` returned non-finite scores on all 100 D01 candidates and on simple text pairs with PyTorch 2.5.1 and 2.6.0; it was rejected rather than used. This does not establish the cause or model-wide behavior. Core and transitive package versions used for the local run are in `experiments/hybrid-requirements.txt`. Model loading executes the pinned CodeRankEmbed repository's custom Python code; inspect and trust it before running. Models are local, with no provider inference fee; compute/electricity costs are not measured.

`experiments/hybrid_dev.py` evaluates only D01–D03 of the separate development set, drawn from familiar Requests and Flask repositories. A checklist item counts as retrieved when any top-10 chunk overlaps its gold source span; this coarse overlap does not prove the relevant fact was found or an actionable answer can be produced. Timing includes repeated hybrid retrieval in the rerank path, index construction is reported separately, and CPU timings depend on concurrent load. Do not tune using holdout tasks. Real answer quality needs a separate, guarded, bounded agent comparison; offline retrieval or synthetic fixtures cannot substitute for it.

## Development retrieval result

The [recorded offline run](../results/hybrid-dev/retrieval.json) used runtime commit `74fa326`, macOS 26.2 arm64 CPU, four PyTorch threads, 512-token encoder truncation and 40-line chunks. Top-10 checklist-span overlap was:

| Task | Lexical | Hybrid | Hybrid + lexical rerank |
|---|---:|---:|---:|
| D01 | 3/3 | 3/3 | 0/3 |
| D02 | 2/2 | 2/2 | 1/2 |
| D03 | 0/3 | 0/3 | 3/3 |
| Total | 5/8 | 5/8 | 4/8 |

The hybrid did not improve this coarse overlap over lexical; reranking helped D03 but missed more on the other tasks. In particular, an overlap can touch an unrelated part of a long function or a part of a chunk beyond encoder truncation. These counts therefore overstate what can be concluded about retrieved evidence. In one warm run, lexical / hybrid / reranked latency was 0.221 / 1.274 / 1.288 s for D01, 0.365 / 0.757 / 0.707 s for D02, and 0.307 / 0.627 / 0.743 s for D03. Hybrid timings include a shared query-embedding measurement; reranking reruns the retrieval work. These single measurements are noisy, not a benchmark. The 479-chunk Flask cold index took about 453 s; the 289-chunk Requests cold time was not retained. Local inference incurred no API charge; hardware and electricity costs were not measured. Keep semantic search opt-in. The separate [answer-quality study](hybrid-answer-dev-results.md) records its independent agent assessment and retains the default agent.

To build the development indexes and run the retrieval-only comparison, install the pinned experiment requirements in an isolated environment and run from the repository root:

```sh
HF_HOME=/private/tmp/hf-coderank HF_HUB_DISABLE_XET=1 TOKENIZERS_PARALLELISM=false PYTHONPATH=. python experiments/hybrid_dev.py
```

The script downloads public model files if needed, writes local SQLite indexes and comparison JSON under `/private/tmp`, and makes no provider API calls. It uses cached vectors only after checking snapshot identity and index settings. Index building can take several minutes on CPU. Local model initialization executes the pinned upstream custom model code.

For the opt-in agent tools, set `COMPANION_HYBRID_INDEX_DIR` to the absolute directory containing those indexes and `HF_HOME` to the model cache. The search loads only cached model files; missing dependencies, model files, stale indexes or invalid scores return a tool error. Local model computation is not preemptible during a tool call; the tool enforces its observation size limit and only marks complete returned lines as observed evidence. Do not treat a chunk intersection as semantic proof. Existing literal search and source-reading tools remain available.
