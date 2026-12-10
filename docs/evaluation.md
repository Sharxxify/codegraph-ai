# CodeGraph AI — Retrieval & GraphRAG Evaluation

This document records actual measured results from running [scripts/evaluate_retrieval.py](../scripts/evaluate_retrieval.py). No numbers are extrapolated or fabricated.

---

## Test Environment

| Component | Observed Value |
|---|---|
| OS | Windows 10/11 (`Windows-10-10.0.22631-SP0`) |
| CPU | 12th Gen Intel Core i7-12700H (8 cores / 14 logical processors) |
| GPU | NVIDIA GeForce RTX 3060 Laptop GPU (plus Intel Iris Xe) |
| System RAM | 15.7 GB |
| Python | 3.11.9 |
| LLM Model | `qwen2.5-coder:7b` via local Ollama (`http://localhost:11434`) |
| Embedding Model | `nomic-embed-text` (`embedding_available: false` — not pulled on test host) |

---

## Evaluation Dataset & Procedure

- **Fixture Repository**: 6-module Python e-commerce sample (`auth.py`, `pricing.py`, `db_repo.py`, `orders.py`, `api.py`, `test_pricing.py`), containing **15 extracted symbols** and **40 graph edges** (`CONTAINS`, `IMPORTS`, `CALLS`, `TESTS`, `EXPORTS`).
- **Indexing time**: `4809.9 ms` (`4.81 s`).
- **Strategies Compared**:
  1. **Vector-only (`strict_vector_only`)**: Strict cosine similarity without lexical fallback. Marked `active: false` when `nomic-embed-text` is absent rather than substituting lexical scores.
  2. **Hybrid (`hybrid_search`, `top_k=5`)**: Vector + lexical TF matching (fell back to lexical TF because `nomic-embed-text` was not installed).
  3. **GraphRAG (`ask_question`, `top_k=5`, `graph_depth=1`)**: Hybrid retrieval + NetworkX caller/callee/import/test expansion + `qwen2.5-coder:7b` answer generation.

---

## Measured Results

| Case | Question | Vector-Only (`active`) | Hybrid File Recall | Hybrid Symbol Recall | Hybrid Latency (ms) | Hybrid Context (chars) | GraphRAG File Recall | GraphRAG Symbol Recall | GraphRAG Latency (ms) | GraphRAG Prompt (chars) | Citations Valid | Answer Correct |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `q1_auth` | Where is authentication implemented? | `false` (N/A) | `1.00` | `0.00` | `2337.80` | `331` | `1.00` | `0.00` | `11507.97` | `554` | Yes | Yes |
| `q2_callers_calc_price` | Which functions call `calculate_price`? | `false` (N/A) | `1.00` | `0.50` | `2243.81` | `1855` | `1.00` | `1.00` | `6423.90` | `2873` | Yes | Yes |
| `q3_tests_calc_price` | Which tests cover `calculate_price`? | `false` (N/A) | `1.00` | `1.00` | `2252.53` | `1855` | `1.00` | `1.00` | `6168.21` | `2867` | Yes | Yes |
| `q4_flow_endpoint_to_db` | Explain execution flow from `place_order_endpoint` to `save_order`. | `false` (N/A) | `1.00` | `1.00` | `2284.99` | `2082` | `1.00` | `1.00` | `15755.46` | `3259` | Yes | Yes |
| `q5_unanswerable` | How is Kubernetes autoscaling configured in this repository? | `false` (N/A) | `1.00` | `1.00` | `2294.07` | `0` | `1.00` | `1.00` | `5357.22` | `178` | Yes | Yes |

### Observations

1. **Graph Expansion Improves Caller Recall**: On `q2_callers_calc_price`, lexical/hybrid retrieval achieved `0.50` symbol recall in the top-5 chunks, whereas GraphRAG expanded `CALLS` edges to reach **`1.00` symbol recall** and identified both `checkout_order` (`orders.py`) and `test_calculate_price` (`test_pricing.py`).
2. **Module Context vs. Symbol ID Recall on `q1_auth`**: Hybrid search matched the `auth` module chunk (`auth.py:L1-L8`), which contains `verify_token` inline, so the LLM correctly identified `auth.py` and `verify_token`, even though the `verify_token` symbol ID itself was not directly matched by lexical tokenization on `"authentication"`. Pulling `nomic-embed-text` enables dense vector similarity for conceptual queries like `"authentication"`.
3. **Zero-Evidence Guardrail (`q5_unanswerable`)**: When no matching chunks existed (`context_chars: 0` in retrieval), GraphRAG returned `"The provided evidence does not contain enough information to answer this question..."` without hallucinating.
4. **Embedding Check Overhead When Unpulled**: Each query incurred ~`2.25s` waiting on the Ollama `/api/embeddings` 404 check on `localhost` before falling back to lexical search. Pulling `nomic-embed-text` (`ollama pull nomic-embed-text`) enables true vector + hybrid retrieval.
