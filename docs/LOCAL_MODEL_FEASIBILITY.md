# Local model and embeddings: honest feasibility note (P6)

Status: measurement and analysis only. Nothing here changes student answers. The external APIs stay the answer source.

## 1. Free local embeddings (measured in this sandbox: 1 CPU core, 2 GB RAM)
Model tried: `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (Apache-2.0, 384 dim, ONNX via fastembed, Apache-2.0).
`multilingual-e5-small` (MIT) is not in fastembed's list, so it would need a manual ONNX export; not measured. `multilingual-e5-large` (MIT, 2.2 GB) and `bge-m3` are too big for a free host.
- Load time 3.9 s. Peak process memory about 760 MB (includes Python, numpy and the backend imports). Index cost about 60 ms per 350-character segment. Query embedding about 10 ms.
- Fit: NOT comfortable in a 512 MB API container. It would need its own worker with 1 GB or more, or a model download per start. The real free host's limits are unknown, so this is not a claim that it fits.
- Quality on our fixed fictional set (10 answerable questions, 13 segments, invented Arabic terms): the fact was in the top 5 for lexical search 8 of 10, embeddings alone 1 of 10, a lexical+embedding union 3 of 10 (the union keeps only 3 from each side, so it is a weak test). The set uses made-up names, which embeddings cannot know, so this set favours lexical search. It is not evidence that embeddings are bad on real lectures. A fair test needs about 30 questions on real open-licence lecture text.
- Recommendation: do not ship embeddings now. Lexical search with IDF, Arabic normalisation and the near-match cache gives the measured results already reported. Revisit when the host is known and a real-text eval set exists.

## 2. Admin export for training a local model
`GET /api/admin/export/qa.jsonl` (admin only, audit-logged). Only published shared answers: question, answer, faculties, licence, attribution, source URL. No user ids, no lecture ids, no student text. Admin page link: Q&A review.
Size reality: the set only grows as the admin reviews and publishes items, so expect hundreds, not tens of thousands.

## 3. Can a model be built from scratch that grows?
Short answer: a tiny from-scratch model cannot answer medical questions usefully. It will not match the APIs.
- From scratch (random weights): a few million parameters trained on a few hundred or thousand Q&A pairs learns style and some word patterns, not facts or reasoning. It will produce fluent wrong text. Medical wrongness is unsafe. Useful pretraining needs billions of tokens and GPU time; free CPU hosting cannot do it.
- Fine-tuning a small open model offline (for example a 0.5 to 3 billion parameter model with LoRA): realistic, but needs a GPU for hours (free notebooks have limits), the licence of the base model must allow commercial use, and the result must be evaluated. With about 1,000 clean pairs it can learn the format and tone of our answers; facts still come from the lecture text given to it (retrieval), not from its memory.
- Running it for students: a 0.5 to 3B model on a free CPU host is slow (several seconds per answer at best) and memory heavy (about 1 to 4 GB quantised). Not feasible on a 512 MB container.
- Data volume: for style tuning, about 1,000 to 5,000 clean pairs. For factual reliability, more data does not fix it; grounding in the lecture does.
- Safe incremental path: (1) keep collecting reviewed, licensed Q&A through the existing admin flow; (2) freeze a fixed eval set (the 16-question set today, grow it to 100 or more real-style questions); (3) offline, fine-tune a small open model on the export; (4) run it in shadow mode only (answers logged, never shown) and compare with the API answers on the eval set for citation precision and abstain correctness; (5) only if it beats or equals the APIs on the fixed set, route a small share of traffic to it, with the API as fallback and an instant switch-off. Student answers never degrade because the API stays the source until step 5 is proven.
- Admin-controlled, no cross-user learning: the export contains only admin-reviewed open-licence items, so no student content enters training.
