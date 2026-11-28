# Real AI test (2026-11-28)
Provider: Gemini API, model gemini-3.1-flash-lite, free tier, key from the vault (never stored in the repo).
Content: a fictional kidney-physiology lecture written for the test. No student or patient data.
Run in real Chrome (390px) against a fresh DB with the real worker.

| Step | Result |
|---|---|
| Upload, pack build by the worker | ready in 3 to 13 s, 5 to 6 summary points, each with a citation to a real segment |
| AI summary (UI button) | returned a numbered summary with [n] citations; accepted by the grounding gate |
| Q&A in-lecture (GFR normal value) | answered, cited segment [2] |
| Q&A out of lecture | gate abstained ("not in the lecture, I will not guess"), nothing charged |
| External answer button | answered, labelled "from outside the lecture", no citations |
| Quiz (1 MCQ, answered in UI) | question from the lecture, answer marked correct |
| AI cards (concept from the content map) | 2 cards saved, source=ai, text matches the lecture |

Bug found and fixed: an abstained answer returned cites=null, so the page failed to draw the "ask from general knowledge" button.
The API now returns [] (test_abstained_answers_always_carry_a_cites_list).
Not proven: reliability (a few calls only), other models, rate limits at scale, quality on real lectures.
Harness note: tests/demo harness passes the real provider only when MSP_GEMINI_API_KEY is set.
