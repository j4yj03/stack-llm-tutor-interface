# Email draft (EN) — real_klausur_erstantworten workbook

Subject: Real exam workbook "real_klausur_erstantworten" — tutor answers and LLM ratings

Dear colleagues,

The attached workbook `real_klausur_erstantworten.xlsx` contains the 33 real student attempts from the CE11 Mathematik 1 (SL) exam question on the chain rule (f(x) = cos(x^2+1)), with one sheet per attempt holding the instantiated task, the answer in CAS notation, the observed context flags and the level-0 system prompt. For every sendable answer (31 of 33; the two empty attempts are kept as clearly marked warning sheets) the notebook `manuelle_runde.ipynb` sent the answer to the tutor API for each hint level 0–4 and automatically wrote the generated tutor responses into column C. Each tutor response was then rated by a second, independent model (glm-5.3-flash, deliberately different from the generator model qwen3.8-27b) through the protected `/api/evaluation/manual-judge` endpoint, which recorded the 0–5 rating and its justification in the new columns "LLM Bewertung" and "LLM Begründung". The LLM rating was derived from the anchors of our first manual evaluation round (correct-answer recognition, error-location match, syntax handling and over-disclosure), taking the real STACK result of the exam as authoritative correctness evidence while treating the error hypotheses as unverified. The human rating columns (D/E) are intentionally still empty for the follow-up manual round, and the full distributions, the judge log and the truncation incident are documented in `auswertung_llm_bewertung_realrunde.md`.

Best regards
