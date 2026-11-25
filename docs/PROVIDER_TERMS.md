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

## Alternatives checked from official pages (2026-11-25). No live calls, no signups.
| Provider | Verified facts | Problems / not verified |
|---|---|---|
| Cloudflare Workers AI | Data page (https://developers.cloudflare.com/workers-ai/platform/data-usage/): zero data retention for standard inference, "No training" on customer content, metadata retained. Pricing page (https://developers.cloudflare.com/workers-ai/platform/pricing/): free allocation 10,000 Neurons per day on Workers Free, then $0.011 per 1,000 Neurons on Workers Paid. Examples with input/output per M tokens: @cf/openai/gpt-oss-120b $0.350 / $0.750 (31,818 / 68,182 neurons per M); @cf/google/gemma-4-26b-a4b-it $0.100 / $0.300; @cf/openai/gpt-oss-20b $0.200 / $0.300. Some models need a paid plan (listed on that page; the three above are not in that list). Self-Serve agreement (https://www.cloudflare.com/terms/, last updated Sept 12, 2025) forbids using the Services to store or transmit protected health information without written consent. | No-card signup, age rule, per-model text-generation rate limits and Arabic quality NOT verified. Real patient data must be banned from uploads (PHI clause). |
| Groq | Data page (https://console.groq.com/docs/your-data): inference data not retained by default, up to 30 days only for troubleshooting or abuse investigation. Plans page shows a $0 Free plan. Agreement (https://console.groq.com/docs/legal/services-agreement/): account holder must be 18+. Rate limits page (https://console.groq.com/docs/rate-limits) shows for openai/gpt-oss-120b: 30 RPM, 1K RPD, 8K TPM, 200K TPD, stated as Developer-plan base limits; free-plan limits not separately stated. | 8K tokens per minute cannot take a long lecture in one pack call. Free-plan limits and card requirement not verified. |
| Cohere | Trial keys limited to 1,000 API calls a month (https://docs.cohere.com/docs/rate-limits). | Too small, and trial/evaluation keys are not for production. Terms not read. |
| Mistral | Free consumer-product plans train on input by default unless opted out (https://help.mistral.ai/en/articles/347617-do-you-use-my-user-data-to-train-your-artificial-intelligence-models). | API free tier and API terms not verified. |
| OpenRouter | Does not store prompts by default (https://openrouter.ai/docs/guides/privacy/data-collection). | Requests go to third-party model providers with their own policies; free-model limits not extracted. |
Consent does not override a provider's own prohibition: a provider that bars sensitive, personal or confidential input (Google's unpaid tier) is not made acceptable by a student ticking a box.

### Cloudflare Workers AI: verification pass (2026-11-25)
Verified from official pages:
- Account: https://developers.cloudflare.com/fundamentals/account/create-account/ lists email + password and an email-verification step for a Free account. It shows no payment step. That is NOT a guarantee that no card is ever asked; confirm on the real signup screen, and if a card is requested, stop.
- Run API: https://developers.cloudflare.com/workers-ai/get-started/rest-api/ : POST https://api.cloudflare.com/client/v4/accounts/{ACCOUNT_ID}/ai/run/{model} with a Bearer API token (a Workers AI token template exists). OpenAI-compatible chat: https://developers.cloudflare.com/workers-ai/configuration/open-ai-compatibility/ , base URL https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/v1 , /chat/completions.
- Models: https://developers.cloudflare.com/workers-ai/models/gpt-oss-120b/ context window 128,000 tokens, $0.35 / $0.75 per M input / output; https://developers.cloudflare.com/workers-ai/models/gemma-4-26b-a4b-it/ context window 256,000 tokens, $0.10 / $0.30; both list a response_format parameter.
- Limits: https://developers.cloudflare.com/workers-ai/platform/limits/ : Text Generation 300 requests per minute unless the model requires the Workers Paid plan (those get 20 per minute). Free allocation 10,000 Neurons per day.
- Data: zero retention, no training (data-usage page). Self-serve terms forbid protected health information without written consent.
NOT verified: Arabic or Egyptian-Arabic quality, whether response_format actually yields valid JSON for these models, the exact response JSON shape on the chat endpoint (the adapter assumes the OpenAI shape the compatibility page describes), model-level licences, and card requirement in practice.
Adapter: CloudflareProvider in app/orchestration/provider.py, tested on a mocked transport only (tests/test_cloudflare_adapter.py). Selected only when AI_PROVIDER=cloudflare and both a token and an account id are set; otherwise "AI not connected". No call has ever been made.
(An earlier "packs per day" estimate was removed: it lacked stated workload assumptions.)

## Cloudflare diagnostic call (2026-11-25, one call, fictional text)
- Free-plan account created with email and password only; no card or phone step. Email verification gated API-token creation.
- One call to @cf/openai/gpt-oss-120b via /ai/v1/chat/completions with response_format json_object: HTTP 200 in ~2.3 s, valid JSON with the two requested keys, Egyptian-Arabic summary with English terms kept. Usage ~16.4 Neurons (of 10,000/day Free).
- Observed shape: choices[0].message.content (string), finish_reason, usage.prompt_tokens/completion_tokens plus usage.neurons; message also carries reasoning fields. The adapter reads only message.content and fails closed on finish_reason "length" or empty content.
- This is ONE sample. Not verified: reliability of JSON on real lectures, Arabic medical-term quality, 429 behaviour, free-allocation cutoff, concurrency. Real student content must not be sent while the provider terms question (no PHI) is open.
