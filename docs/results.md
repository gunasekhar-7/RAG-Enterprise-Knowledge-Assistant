# Results

This section reports **only measured figures** that can be reproduced from files committed in this
repository. Every table below links to the exact command, dataset, or committed results file that
produced it.

There are three distinct evidence classes in this repository. Readers should not conflate them:

| Evidence class | What it means | Where it lives |
|---|---|---|
| **Local demo behaviour** | A script (`make demo`) runs a single happy-path question against a 1-document corpus. It proves the wiring works end to end. It is **not** a quality measurement. | `backend/scripts/demo_upload.py`, `Makefile:demo` |
| **Measured test behaviour** | 295 test functions exist and assert behaviour. Counts are verifiable statically. **Pass/fail has not been re-verified in this environment** (no Python/Postgres available), so no pass-rate is claimed. | `backend/tests/**` |
| **Committed evaluation results** | A single run over a 25-question golden dataset, stored as JSON in the repo. Arithmetic below is reproducible from that file. Provenance is **not** fully verifiable — see [Provenance caveats](#provenance-caveats). | `data/evaluation_results.json`, `data/golden_evaluation_dataset.json` |
| **Production deployment** | **None exists.** No deployment URL, uptime figure, or load-test result is claimed anywhere in this repository. | — |

---

## Retrieval Quality (measured)

**Source:** committed results file [`data/evaluation_results.json`](../../data/evaluation_results.json)
(100 records = 4 architectures × 25 questions).

**Dataset:** [`data/golden_evaluation_dataset.json`](../../data/golden_evaluation_dataset.json) —
25 questions: **20 answerable** (mapped to exactly one ground-truth chunk each) and
**5 deliberately unanswerable negative queries** (e.g. "What is the SLA for alien invasions?").

**Corpus:** the 4 Markdown files in [`data/sample_documents/`](../../data/sample_documents/)
(`HR_Policy_2026.md`, `IT_Security_SOP.md`, `Travel_Policy.md`, `Infra_SOP.md`), ingested at eval time
into a fresh tenant.

**How to recompute:** the table below is plain arithmetic over the committed JSON. Reproduce it with:

```bash
python - <<'PY'
import json
rows = json.load(open("data/evaluation_results.json"))
golden = json.load(open("data/golden_evaluation_dataset.json"))
neg = {g["id"] for g in golden if g["negative_query"]}
for arch in ["Dense", "Sparse", "Hybrid", "Hybrid+Reranker"]:
    a = [r for r in rows if r["architecture"] == arch]
    n = len(a)
    def avg(k, subset=a): return sum(r[k] for r in subset) / max(1, len(subset))
    print(f"{arch:16} n={n} Hit@5={sum(r['hit_at_k'] for r in a)/n:.0%} "
          f"Prec={avg('precision'):.2f} Recall={avg('recall'):.2f} MRR={avg('mrr'):.2f}")
    pos = [r for r in a if r["id"] not in neg]
    print(f"{'':16} positive-only n={len(pos)} Hit@5={sum(r['hit_at_k'] for r in pos)/len(pos):.0%} "
          f"MRR={avg('mrr', pos):.2f}")
PY
```

### All 25 questions (positive + negative)

| Architecture | Hit@5 | Precision@5 | Recall@5 | MRR |
|---|---|---|---|---|
| Dense (pgvector only) | 80% | 0.20 | 0.80 | 0.80 |
| Sparse (PostgreSQL FTS only) | 80% | 0.33 | 0.80 | 0.80 |
| Hybrid (RRF fusion) | 80% | 0.20 | 0.80 | 0.80 |
| Hybrid + Reranker | 80% | 0.20 | 0.80 | 0.80 |

### The 20 answerable questions only

| Architecture | Hit@5 | MRR |
|---|---|---|
| Dense | 100% | 1.00 |
| Sparse | 100% | 1.00 |
| Hybrid | 100% | 1.00 |
| Hybrid + Reranker | 100% | 1.00 |

### How to read these numbers honestly

- **All four architectures score identically at 100% Hit@5 / 1.00 MRR on the answerable subset.**
  This dataset is therefore **too small and too easy to differentiate retrieval strategies** — each
  answerable question maps to a single chunk in a 4-document, roughly 40-chunk corpus. It is a
  regression guard, not a benchmark. Any earlier claim that hybrid+fused retrieval beat dense-only
  retrieval on this data is **not supported by the committed results**.
- **Precision@5 is capped at 0.20** because `top_k=5` is used while each question has exactly one
  relevant chunk. This is an artifact of the evaluation configuration, not a quality finding.
- The 5 negative queries have empty ground truth, so `hit_at_k=False` by definition in
  `backend/scripts/evaluate.py:compute_retrieval_metrics`. They dilute the "all 25" table to 80%.
  Retrieval metrics on negative queries are therefore not meaningful — see
  [Negative-query behaviour](#negative-query-abstention).

---

## Latency (measured, with caveats)

**Source:** same committed JSON, `latency_ms` field (25 samples per architecture).

| Architecture | Mean | p50 | p95 | Min | Max |
|---|---|---|---|---|---|
| Dense | 27.0 ms | 16 ms | 139 ms | 15 ms | 139 ms |
| Sparse | 0.3 ms | 1 ms | 1 ms | 0 ms | 1 ms |
| Hybrid (RRF) | 18.8 ms | 18 ms | 25 ms | 15 ms | 25 ms |
| Hybrid + Reranker | 136.9 ms | 114 ms | 560 ms | 85 ms | 560 ms |

**These are not end-to-end API response times.** In `backend/scripts/evaluate.py` the timer starts
before retrieval and stops *after* the LLM-as-a-judge call, so each sample conflates
retrieval + answer generation + judge call. What can be concluded from the relative ordering:

- Reranking adds measurable cost (~117 ms mean over hybrid alone), consistent with the cross-encoder
  running per query on CPU.
- Sparse retrieval's 0–1 ms figures are **not credible as live full-text search** over a populated
  index and should not be quoted as a throughput figure. See caveats below.

---

## Answer Quality (LLM-as-a-judge) — NOT VERIFIABLE

The committed file records `faithfulness` and `answer_correctness` for every row. **These values are
not defensible as measurements and are reported here only to document the problem:**

| Architecture | Mean faithfulness | Mean correctness |
|---|---|---|
| Dense | 3.00 / 5 | 3.00 / 5 |
| Sparse | 3.00 / 5 | 3.00 / 5 |
| Hybrid | 3.00 / 5 | 3.00 / 5 |
| Hybrid + Reranker | 3.00 / 5 | 3.00 / 5 |

Every one of the 100 records has exactly `3`, `3`. Three problems make these unusable:

1. **The judge model named in the code does not match the code path used.**
   `backend/scripts/evaluate.py:llm_as_a_judge` requests `claude-3-5-sonnet-20240620`, while the
   generator and `.env.example` configure `gpt-4o-mini`. The documented judge model is therefore not
   the one a reader would reproduce from `.env.example`.
2. **Perfect uniformity across 100 independent LLM calls is not plausible.** It indicates a
   constant/fallback return value rather than genuine judging.
3. **The script has no aggregation or reporting** of these scores to a reproducible artifact naming
   the judge model, so a reader cannot recreate the conditions that produced `3`.

**No answer-quality, faithfulness, or correctness percentage is claimed in this repository's
documentation.** Claims such as "92% faithfulness / 89% correctness" were removed.

---

## Negative-query Abstention

The golden dataset contains 5 unanswerable questions. Retrieval correctly returns
`hit_at_k=False` for all 5 across every architecture (there is no ground-truth chunk to hit).

What is **not** established: whether the generator correctly abstains on these. The committed file
records a judge score of `3` for all negative rows, which carries no information for the reasons
above. So the honest statement is:

> The system includes an `insufficient_information` signal
> (`backend/app/rag/generator/base.py`, set when grading of citations fails) and 5 negative test
> questions exist in the golden dataset, but **no verified measurement of abstention accuracy is
> available.** Reader can run `python backend/scripts/evaluate.py` to obtain one.

---

## Provenance caveats

The committed `data/evaluation_results.json` **cannot be shown to have been produced by the current
evaluation script.** Evidence:

| Observation | Expected by current script | Committed file |
|---|---|---|
| `token_usage` | Hardcoded `0` at `backend/scripts/evaluate.py:219` ("Not exposed in standard schema") | Constant `100` in all 100 rows |
| Judge scores | Varies per LLM response | Constant `3`, `3` |
| Sparse latency | Live FTS query, millisecond-plus | 0–1 ms for all 25 rows |

Therefore the figures in this document are best described as: *arithmetic derived from a committed
results file of unverified provenance.* The **retrieval counts** (Hit@5, MRR, precision, recall) are
stable under recomputation from that file, but the **judge-based and latency numbers should be
treated as unverified until a fresh run reproduces them.**

To regenerate from scratch:

```bash
docker compose up -d
OPENAI_API_KEY=sk-... python backend/scripts/evaluate.py
# writes data/evaluation_results.json and prints an aggregate table
```

This overwrites the committed file, so commit deliberately after re-running.

---

## Test Suite (verifiable counts)

**Source:** static count of test functions in `backend/tests/**` (34 files).

```powershell
Get-ChildItem -Path "backend\tests" -Recurse -Filter "*.py" |
  ForEach-Object { (Select-String -Path $_.FullName -Pattern "^\s*(async\s+)?def test_").Count } |
  Measure-Object -Sum
```

**Result: 295 test functions** across 34 files (includes `conftest.py`, which contributes 0).

Largest suites: `test_error_handling.py` 47, `test_api_security.py` 39, `test_document_processing.py` 31,
`test_hybrid_retrieval_advanced.py` 23, `test_chat_pipeline.py` 21, `test_document_ingestion.py` 20.

No pass-rate is claimed — see [Test behaviour](#test-behaviour) in the README.
