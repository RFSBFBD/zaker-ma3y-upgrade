# O2: hybrid retrieval (measured)

What it is: for a normal question on ONE lecture, the segment ranking from the word-based search (`study.retrieve`) is merged by reciprocal rank
fusion with an embedding ranking from `@cf/baai/bge-m3` (MIT licence, multilingual) on Cloudflare Workers AI's free allowance. Segment vectors are
computed on the first question and stored on the lecture (float32 bytes, recomputed only if the segments change). No model runs in the container.
Any failure (no key, quota, network) silently keeps the word-based result.

Measured on `backend/eval/o2` (3 fictional Egyptian-Arabic lectures, 26 questions written by hand, about half of them paraphrases).
Hit = the text holding the answer is inside the retrieved segments.

| method | top 1 | top 3 | top 5 |
|---|---|---|---|
| word-based (before) | 16/26 | 21/26 | 22/26 |
| embeddings only | 24/26 | 26/26 | 26/26 |
| hybrid (shipped) | 20/26 | 26/26 | 26/26 |

The app uses the top 5. Run it again: `CF_TOKEN_FILE=... CF_ACCOUNT_ID=... python eval/o2/run.py` from `backend/`.

Limits, stated plainly:
- Small, self-written, fictional set. It shows the direction, not a production recall number.
- Embedding similarity cannot tell an unanswerable question from an answerable one (near-topic unanswerable questions score 0.47-0.70, answerable ones 0.27-0.73).
  So when the word search finds nothing, a question is only passed on if its best segment scores at least 0.40 (off-topic questions scored 0.26-0.36).
  The answer gates still decide whether the model may answer. The effect on abstaining is checked in the real-model run, not here.
- Multi-lecture questions and the "list everything" questions keep the word-based search for now.
- Lecture text goes to Cloudflare for embedding, like the other providers the admin configures.
