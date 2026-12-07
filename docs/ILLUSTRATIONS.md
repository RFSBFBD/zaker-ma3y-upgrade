# Generated educational illustrations: contract and status

Scope: this file covers lecture illustrations, the paid Gemini route only. The separate library AI-drawn images (Cloudflare free allowance, `backend/app/core/aiimage.py`, Phase 17 in REQUIREMENTS_MATRIX.md) are built and are not covered here.

**Status: not available. No adapter exists, no image has ever been generated, no call was made.** The app reports `capabilities.illustrations = false` and the lecture "خريطة المحتوى" tab says generated illustrations are unavailable. The code-drawn SVG content map is a supplement, not a substitute for requested medical illustrations.

## What was researched (read 2026-11-25, no live calls)
- Gemini API image model `gemini-2.5-flash-image` ("Nano Banana"): free tier input and output "Not available"; paid tier text/image input $0.30 per 1M tokens, output $0.039 per image (up to 1024x1024, 1290 tokens). Free-tier usage is marked "Used to improve our products: Yes". Source: https://aistudio.google.com/docs/models/gemini-2.5-flash-image
- Imagen models are shut down in the Gemini API ("Use Nano Banana"). Source: https://aistudio.google.com/docs/imagen
- Gemini API Additional Terms (https://ai.google.dev/gemini-api/terms): unpaid quota content may be used to improve Google products and human reviewers may read inputs and outputs; EEA/Switzerland/UK get the paid-services data rules; paid services are not used for product improvement but are logged for a limited time for abuse detection. The terms also say the Services may not be used "in clinical practice, to provide medical advice" and to not rely on them for medical advice.
- Not verified: any watermarking/provenance obligations, image accuracy for anatomy or pathology, model deprecation dates for the image model, and whether study-aid use by medical students needs any additional review. None of these may be assumed.

## Consequence
Generated illustrations on this provider require the **paid tier**. That conflicts with the free-first constraint and with the "no new paid service" boundary, so nothing is built past the contract below until the owner decides to enable paid usage. No other provider has been evaluated.

## Contract an adapter must meet (`ImageProvider` in `backend/app/orchestration/provider.py`)
1. `estimate_cost()` before each call and `generate_image(prompt) -> (bytes, mime, cost_usd)` returning the real cost.
2. Runs only through the bounded agent: budget gate, daily cap and an admin approval per image until the owner relaxes it; kill switch applies.
3. Prompts are built from validated lecture concept labels only. Student-uploaded images are never sent.
4. Every shown image carries a visible label: AI-generated illustration, not medically accurate, check a reference. No claim of anatomical or pathological correctness.
5. Stored images count toward the student's quota and are deleted with the lecture and the account.
6. Failure leaves an honest "unavailable" state. Never fall back to presenting a code-drawn diagram as a generated illustration.
7. Output is untrusted: only image bytes of the expected MIME and size are stored; text returned alongside is discarded.

## Needed from the owner before building
Approval to use a paid provider tier (with a monthly cap), a key via the vault, and a review of the provider's data terms for this use.
