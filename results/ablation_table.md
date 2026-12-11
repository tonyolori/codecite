| chunker | retriever | R@5 identifier | R@5 conceptual | R@5 config | R@10 all | MRR@10 all | p95 ms |
|---|---|---|---|---|---|---|---|
| structural | bm25 | 0.98 | 0.52 | 0.94 | 0.87 | 0.69 | 1 |
| structural | bm25_nosplit | 0.94 | 0.25 | 0.69 | 0.72 | 0.54 | 0 |
| structural | dense | 1.00 | 0.80 | 0.84 | 0.93 | 0.74 | 13 |
| structural | hybrid | 1.00 | 0.77 | 0.91 | 0.94 | 0.79 | 17 |
| structural | hybrid_rerank | 0.96 | 0.57 | 0.91 | 0.90 | 0.71 | 174 |
| fixed | bm25 | 0.98 | 0.57 | 0.97 | 0.90 | 0.70 | 1 |
| fixed | bm25_nosplit | 0.86 | 0.36 | 0.69 | 0.76 | 0.55 | 0 |
| fixed | dense | 0.92 | 0.80 | 0.84 | 0.91 | 0.69 | 13 |
| fixed | hybrid | 0.96 | 0.80 | 0.91 | 0.95 | 0.77 | 11 |
| fixed | hybrid_rerank | 0.98 | 0.73 | 0.94 | 0.93 | 0.72 | 171 |

Per-slice recall@10 and MRR@10:

| chunker | retriever | R@10 id | MRR id | R@10 concept | MRR concept | R@10 config | MRR config |
|---|---|---|---|---|---|---|---|
| structural | bm25 | 1.00 | 0.90 | 0.64 | 0.34 | 0.97 | 0.82 |
| structural | bm25_nosplit | 1.00 | 0.80 | 0.34 | 0.21 | 0.78 | 0.58 |
| structural | dense | 1.00 | 0.89 | 0.89 | 0.61 | 0.88 | 0.69 |
| structural | hybrid | 1.00 | 0.96 | 0.86 | 0.57 | 0.94 | 0.82 |
| structural | hybrid_rerank | 1.00 | 0.89 | 0.73 | 0.40 | 0.97 | 0.83 |
| fixed | bm25 | 0.98 | 0.84 | 0.75 | 0.42 | 0.97 | 0.85 |
| fixed | bm25_nosplit | 0.98 | 0.76 | 0.46 | 0.28 | 0.84 | 0.57 |
| fixed | dense | 0.96 | 0.75 | 0.86 | 0.58 | 0.88 | 0.73 |
| fixed | hybrid | 1.00 | 0.89 | 0.89 | 0.60 | 0.97 | 0.82 |
| fixed | hybrid_rerank | 0.98 | 0.83 | 0.82 | 0.52 | 1.00 | 0.82 |
