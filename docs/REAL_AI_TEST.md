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

## Second round (same day)
- YouTube lecture (link + pasted fictional timestamped transcript): real AI pack built; Q&A answer showed a timestamp link. The link opens at the start of the cited segment (segments hold up to about 350 characters), so it is not always the exact minute.
- Quiz via UI: first MCQ answered correct; a second concept was refused by the gate ("could not make a supported question"). Gate abstain, not a crash.
- Progress page with the real answers: streak 1, readiness 6%, coverage 25%. One answer only, so this proves plumbing, not estimate quality.
- AI cards through the UI button: in the last run the gate refused the concept and the page showed the refusal message. An earlier API call with the same concept saved 2 cards. No successful UI click was recorded.
- Admin "Test connection" in Chrome with the real key: "connection works". The key did not appear in the page DOM.
- Audio transcription with a real model: NOT tested (no text-to-speech tool here to make fictional speech).
- Total real calls: roughly 60 (estimate, several reruns).

## Fixes after the real runs (phases 1, 3 and 4)
- Gemini prompt: the base policy told the model to stay clearly an AI and to adapt to the student's faculty, so it wrote "I am an AI" at the start of answers, quiz questions and explanations, and once "for dental students". The policy now says the interface shows that, and forbids self-introduction and naming the faculty. Quiz MCQ pass rate with the real model went from 2/6 to 5/6 in a small probe, mostly because that sentence made outputs invalid.
- Support check: question words and joined prefixes (و, ب, ف, ال) no longer count as content, so a correct paraphrase is not refused for them. Unrelated claims still fail (tests).
- Grouping nodes of the content map (no words of their own) now retrieve through their child nodes.
- Case questions are checked on the correct option plus the explanation (the scenario is invented by design). Real probe: case 4/6; the two refusals were "challenge" level questions that infer beyond the lecture text, which the gate cannot verify.
- Video links: a timed line now starts its own segment, so the link for the GFR answer opens at 2:10 (&t=130s) and not 0:00. Checked in Chrome with the real AI.
- AI cards through the UI in Chrome: 3 cards saved. Quiz in Chrome: case (challenge and auto) answered; true/false once refused by the gate in that run.
Probe script: backend/tests/real_probe_manual.py (not part of the suite).
