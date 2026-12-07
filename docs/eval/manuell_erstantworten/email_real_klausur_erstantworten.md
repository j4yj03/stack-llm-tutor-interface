# Email draft (EN) — real_klausur_erstantworten workbook

Subject: Real exam workbook "real_klausur_erstantworten" — tutor answers and LLM ratings

Hey,
thanks for taking the time to have a look at the old spreadsheet. 
I created a new one `real_klausur_erstantworten.xlsx` that contains the 33 real student attempts from the exam question on the chain rule (f(x) = cos(x^2+1)), with one sheet per student answer.
For every answer I created a script that sent the answer to the LLM tutor (qwen3.8-27b) for each hint level 0–4 
(the quality on level 0 was usually pretty poor) and automatically wrote the generated tutor responses into the column. Hint levels are described on a seperate page.
Each tutor response was then rated by a second, independent model (glm-5.3-flash), which recorded the 0–5 rating in the new columns "LLM Bewertung" and "LLM Begründung". 
The LLM rating was derived from the anchors of our first manual evaluation round.

Kind regards,
Sidney
