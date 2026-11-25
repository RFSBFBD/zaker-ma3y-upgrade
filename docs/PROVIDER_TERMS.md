# Provider terms check (Gemini API), read 2026-11-25 from official pages

Sources read in full or in the quoted sections:
- https://ai.google.dev/gemini-api/terms  ("Gemini API Additional Terms of Service", "Effective March 23, 2026")
- https://ai.google.dev/gemini-api/docs/pricing
- https://ai.google.dev/gemini-api/docs/rate-limits

## What the terms say (quoted or closely paraphrased)
1. Age: "You must be 18 years of age or older to use the APIs. You also will not use the Services as part of a website, application, or other service ... directed towards or ... likely to be accessed by individuals under the age of 18."
   Impact: a medical-faculty platform with open signup is likely to be reached by some 17-year-old first-year students. Needs an 18+ gate at signup and a product decision. Not implemented.
2. Medical: "You may not use the Services in clinical practice, to provide medical advice, or in any manner that is overseen by or requires clearance or approval from a medical device regulatory agency." and "Don't rely on the Services for medical ... advice ... informational purposes only ...".
   Impact: a study aid that summarizes lecture text is educational, but any feature answering patient-style questions as advice is risky. The existing "clinical application" answer style must stay lecture-grounded and educational. No legal opinion; this is the plain text only.
3. Unpaid (free) quota: Google "uses the content you submit ... and any generated responses to provide, improve, and develop Google products and services and machine learning technologies"; "human reviewers may read, annotate, and process your API input and output ... Do not submit sensitive, confidential, or personal information to the Unpaid Services."
   Impact: uploads and pasted exams from real students would go to Google for product improvement and possible human review on the free tier.
4. Paid Services (billing account linked): "Google doesn't use your prompts ... or responses to improve our products", processed under Google's data processing terms.
5. EEA, Switzerland, UK: Paid Services only for API clients available there.

## Pricing facts from the official page (text models with a free tier)
Free of charge input on: Gemini 3.1 Flash-Lite, Gemini 3.5 Flash-Lite, Gemini 3.6/3.8 Flash. Paid input per 1M tokens: 3.1 Flash-Lite $0.25, 3.5 Flash-Lite $0.30, 3.6/3.8 Flash $0.75 until Dec 31, 2026 then $1.50. Output prices and exact free-tier request limits were not extracted: check AI Studio per project. Image generation models have no free tier. Prices change; recheck before any commitment.

## Options (no choice made)
A. Free tier + explicit in-product consent that content may be used by Google and read by reviewers, for non-sensitive study material only. Matches free-first, but is a privacy cost for students.
B. Paid tier (needs a billing account = spending authority of the owner): no use for improvement per the terms, small unit cost. Hard caps in the app already limit spend, but the Google billing cap is separate and must be checked.
C. Self-hosted open model: not researched, needs hardware and was not verified.
D. Other API providers: not researched from official sources yet.

## Recommendation
Do not connect real students' content to the free tier without option A's disclosure. For the first real-model quality test use only the owner's own non-sensitive lecture material, on whichever tier the owner chooses. Before public launch the owner decides A vs B, and whether the product enforces 18+. The 18+ gate and an "educational, not medical advice" footer already exist in spirit but the gate is not built.
