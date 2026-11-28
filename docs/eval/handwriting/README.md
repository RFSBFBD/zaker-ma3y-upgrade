# Handwriting OCR check (fictional text only)

Samples are NOT real human handwriting. They are fictional sentences drawn with open-licence (SIL OFL) handwriting-style fonts
(Caveat, Kalam, Katibeh, Aref Ruqaa; Google Fonts), put on ruled paper with tilt, blur and shadow. The "h*" files add random per-letter
(English) or per-word (Arabic) rotation, offset and size, lighter pencil ink, more tilt and more blur.

Reader: the app's Gemini adapter (`ocr_image`), free tier, one request per image, about 1,200 tokens each.
Score: character error rate (CER) against the typed sentence, plus words wrong or missing.

| Sample | Language | Font style | CER | Words wrong / total |
|---|---|---|---|---|
| en1, en2, en3 | English | Caveat, Kalam | 0.0 | 0/21, 0/21, 0/23 |
| hen2, hen3 | English, messy | Kalam, Caveat | 0.0 | 0/21, 0/23 |
| ar1, ar3 | Arabic | Katibeh | 0.0 | 0/21, 0/19 |
| har3 | Arabic, messy | Katibeh | 0.0 | 0/19 |
| ar2 | Arabic | Aref Ruqaa (calligraphic) | 0.033 | 3/19 |
| har2 | Arabic, messy | Aref Ruqaa | 0.025 | 3/19 |

Errors seen (Arabic, Ruqaa style): "لما" read as "لا", "الإطلاق" read as "الإتلاف" (changes the meaning), one letter swapped inside "الكلورازيم".
10 samples (5 Arabic, 5 English). See result*.json for the raw text. This says nothing about real student handwriting (smudges, crossed-out words, mixed
pen pressure, bad phone photos). Treat as an upper bound.
