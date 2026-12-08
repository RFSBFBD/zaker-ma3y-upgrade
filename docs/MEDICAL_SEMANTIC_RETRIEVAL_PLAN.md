# Semantic retrieval for the sourced answer: plan, costs, and what it changes

Status: **(أ), (ب), (ج) implemented on `feat/medical-knowledge-layer`; (د) behind a switch, off by default.**
Written 8 Dec 2026 after live testing found that the sourced answer misses sentences that are literally in the lecture.

## 0. What was measured, and what was not

`backend/eval/o2` now carries 29 questions (the original 26 plus three built from the live failures) and a fourth fictional
lecture `lec4.txt` that holds the target sentences. Run from `backend/`: `PYTHONPATH=. python eval/o2/run.py --before` for the
old behaviour, `python eval/o2/run.py` for the new one.

| run | top 1 | top 3 | top 5 |
|---|---|---|---|
| **before**: old tokenizer, words only | 18/29 | 23/29 | 24/29 |
| **after**: new tokenizer, words only | 19/29 | 24/29 | 25/29 |
| with the embedding ranking | *not measured tonight* | | |

The one question the word-level fix moves is «بتنشأ إمتى؟» — the dialect form that failed live now finds «تنشأ» in the lecture.
**The embedding column is not measured**: it needs the Cloudflare Workers AI token, and the vault refuses to release it into
this sandbox without Mohamed's approval (two approval links were raised, one per field). Either he taps them, or the run
happens on a machine where the token is already configured. Do not read this table as the full result: the paraphrase case
(«What number should anticoagulation aim for in a replaced valve?») is a question with no shared words, and only the embedding
row can show whether it is fixed.

## 1. What is actually broken (not a rewrite)

Semantic retrieval **already ships** in this repo for the plain `answer` goal: `app/orchestration/embed.py` merges the word
ranking with a `@cf/baai/bge-m3` embedding ranking by reciprocal rank fusion, and `agent.py` calls it for a normal
single-lecture question. It is measured in `docs/O2_RETRIEVAL.md`: top-5 hit rate 22/26 before, 26/26 after, on 26
hand-written questions. The vectors live in `lectures.seg_vecs` (migration `0033_seg_vecs`).

The **sourced** path does not use it. `app/orchestration/sourced.py::t_retrieve_sourced` searches the student's own
lecture with `study.lecture_retrieve` only, which is word-based. The library side of the same step (`knowledge.retrieve.hybrid`)
is already hybrid. So the three live failures are one missing call, not a missing capability:

| live failure | cause |
|---|---|
| «بتنشأ» instead of «تنشأ» | `study.tokenize` strips `ال/بال/وال/كال…` but not a bare `ب`, so the two forms never match |
| «What is the usual target INR…?» fails while the sentence is in the lecture | paraphrase: no shared words with the segment, and the sourced path has no embedding ranking |
| a concept visible in the content map abstains when asked by name | the concept heading is not necessarily worded in its own segment |

## 2. The four changes, smallest first

**A. Wire the shipped hybrid ranking into the sourced path (~15 lines).**
In `t_retrieve_sourced`, after the word ranking:

```python
hits = lecture_retrieve(c.segs, q, k)
hy = embed.hybrid_hits(c.db, c.lecture, c.segs, q, hits, k)   # None when embeddings are unavailable
for s in (hy or hits):
    ...
```

Exactly the call shape already used by the plain answer path. Nothing else in the sourced pipeline moves: the prompt, the
per-sentence gate, the abstain text, and the rendered references stay as they are.

**B. The Arabic prefix gap (free, no model).**
`study.tokenize` already normalises أإآ→ا, ى→ي, ة→ه and strips `ال`-family prefixes. It does not strip a bare `ب`/`ل`/`ف`/`ك`,
which is why «بتنشأ» never meets «تنشأ». Fix by indexing and querying both the token and its prefix-stripped variant (no
stemmer, no risk of merging distinct terms, since both forms are kept). Deterministic, zero cost, and it also helps the
library chunks, which use the same tokenizer.

**C. Ask for a concept by name (free, deterministic).**
The content map already carries heading → segment numbers (`pack.explanation[].cites`). Add one lookup before retrieval: when
the question matches a heading (normalised token overlap ≥ 0.6), offer that section's segments in addition to the ranked
hits. This is the "concept is visibly in the map but it abstains" case, and it needs no embeddings.

**D. Cross-language questions (product decision, not required for the live failures).**
bge-m3 is multilingual, so an English question finds Arabic segments. The **support gate** is word-based, so an English
answer citing an Arabic segment scores ~0 and is dropped — which is the correct behaviour, not a bug: nothing gets shown on
the strength of nothing. Two options, for Mohamed to pick:

- **D1 (recommended first):** the answer comes back in the lecture's language. The gate works unchanged, no extra call, no extra cost.
- **D2:** allow a cross-language answer and check it with the existing cross-language judge (`learning/xcheck`, the
  `verify_cross_language` tool that already exists). Costs one extra model call per cross-language answer.

Note that the English failure in the live test was a **paraphrase** failure ("usual target INR" vs the lecture's wording), so A
fixes it; D only matters when the question's language differs from the lecture's.

## 3. Where the vectors live, and the provider

- **Storage:** `lectures.seg_vecs` — one `LargeBinary` blob of float32 per lecture, plus `seg_vecs_sha` so it is recomputed only
  when the segments change. Already in the schema (migration `0033_seg_vecs`), already written by the plain answer path.
  **No new table, no new migration.**
- **Size:** bge-m3 emits 1024 floats = 4 KB per segment. A 30k-character lecture is ~85 segments of 350 characters ≈ **340 KB**;
  the hard cap in the code is 400 segments ≈ 1.6 MB.
- **Provider:** Cloudflare Workers AI, model `@cf/baai/bge-m3` (MIT, multilingual). Credentials come from the enabled
  `ai_providers` row of kind `cloudflare` (or `CLOUDFLARE_ACCOUNT_ID`/`CLOUDFLARE_API_TOKEN`). **No new vendor, no new key.**
  Nothing runs in the container: a local embedding model needs ~760 MB RAM, which is why it was rejected before.

## 4. What it costs

Read from Cloudflare's pricing page on 8 Dec 2026 (https://developers.cloudflare.com/workers-ai/platform/pricing/):
bge-m3 is **$0.012 per 1M input tokens** = 1,075 Neurons per M tokens. Free allocation **10,000 Neurons/day**
(≈ 9.3M tokens/day); beyond that $0.011 per 1,000 Neurons.

| item | tokens | cost |
|---|---|---|
| one lecture, embedded once (~30k chars) | ~10k | ~11 Neurons ≈ **$0.00012** |
| 1,000 lectures, one-time | ~10M | ~$0.12 (about one day's free allowance) |
| one question (query embedding) | ~20 | ~0.02 Neurons ≈ $0.0000002 |
| 10,000 questions in a day | ~200k | ~$0.002 |

Realistic volume sits inside the free daily allowance. The marginal cost of the feature is a fraction of a cent per thousand
lectures; there is no per-lecture charge worth modelling.

## 5. When the provider is down, or a lecture has no vectors yet

- `embed.embed`, `embed.credentials`, `lecture_vectors` and `hybrid_hits` all return `None` on any failure (no key, 401,
  quota, network, corrupt cache). The caller then keeps the word ranking, so the sourced answer behaves **exactly as it does
  today**. There is no new failure mode for the student, and no answer ever depends on an embedding.
- **Backfill: not needed.** Vectors are computed lazily on the first sourced question for a lecture and cached. A lecture
  with no vectors pays one embedding call on that first question: 85 segments in batches of 20 = 5 HTTP requests, roughly
  1–2 seconds, once. If that call fails, the lecture stays word-only until the next question tries again.
- Optional (not required): a background pre-warm when a lecture becomes `ready`, so the first question after a deploy is not
  the one that pays the 1–2 seconds. Cost for N lectures = N × ~11 Neurons.
- `MIN_SEMANTIC = 0.40` stays: when the word search finds nothing, a question only proceeds if its best segment scores at
  least 0.40 (off-topic questions measured 0.26–0.36). Embeddings must not turn "not in your content" into an answer.

## 6. Why the citation rules are untouched

Retrieval decides **which segments are offered**; it never decides what a sentence may claim. Every sentence still has to
name an offered label, and still passes `grounding.check_sentence`:

1. the label must be one that was actually offered;
2. every number in the sentence must appear in the cited text (`xcheck.unanchored`);
3. at least 35% of the sentence's content words must appear in the cited text.

A segment that is retrieved but does not contain the claim cannot support it, so a better recall number cannot produce a
worse citation. The abstain text is unchanged.

## 7. Rollout and how we would know it worked

- Behind a settings flag (`retrieval_semantic`), default on for the sourced path after the eval, so it can be switched off
  without a deploy.
- Regression set: add the three live failures to `backend/eval/o2` (dialect form, English paraphrase, concept by name) and run
  the existing harness before/after. The harness prints top-1/3/5 hit rates, so the claim stays measured, not asserted.
- Unit tests: hybrid used when embeddings are available; word ranking used when `embed` returns `None`; the concept→segment
  lookup; the prefix-variant tokenizer.

## 8. Effort, and what is needed from Mohamed

- Effort: ~1 day of code (A–C) plus half a day of tests and the eval run. D is a separate small change if he picks D2.
- From Mohamed: **no key, no spend.** Two things only:
  1. confirm the Cloudflare provider row is enabled in production (one check, no cost) — if it is not, the whole plan needs
     that credential and nothing works without it;
  2. pick D1 or D2 for questions asked in a different language from the lecture.
