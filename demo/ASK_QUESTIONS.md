# Ask Athena: questions for the demo

Tested 2 Dec 2026 against the demo graph (CIViC breast + sarcoma + lung) with Gemini.
Answers come from a language model, so wording and speed vary run to run (10 to 30 s,
occasionally longer). If one refuses, click **Rephrase** or use the next question.

## Breast 01 (PIK3CA E542K, after letrozole + palbociclib)

| Question | Result when tested |
|---|---|
| Is alpelisib supported for PIK3CA-mutant HR+/HER2- breast cancer? | Cited answer, 2 sources, about 10 s. Most reliable. |
| What evidence exists for PIK3CA E542K in breast cancer? | Cited answer, 1 source, about 30 s. |
| What documented options exist after progression on palbociclib for PIK3CA E542K? | The scripted question. Worked in earlier rehearsal, but one run refused after 66 s. Have the two above ready. |

Then open **Trials** (NCT06982521) and, under **Access in India**, type `alpelisib`.

## Lung 01 (EGFR L858R, on osimertinib)

| Question | Result when tested |
|---|---|
| What evidence exists for EGFR p.L858R in lung cancer? | Cited answer (a datopotamab deruxtecan phase II study that included L858R patients), about 12 s. |
| Which drugs are supported for EGFR L858R? | Worked once, refused once. Try twice at most. |
| What options are documented after osimertinib? | Refuses (the cited study did not name the drug). Use it as the honesty beat. |

## General questions (the "General question" toggle on Ask)

Not tied to any patient. Athena searches PubMed live and summarises what the papers say, with
links. Takes 10 to 20 s and needs internet. Labelled "not verified evidence".

| Question | Result when tested |
|---|---|
| What is HER2-low breast cancer and how is it treated? | Cited summary, 5 points, about 16 s. |
| What is known about resistance to osimertinib in EGFR-mutant lung cancer? | Cited summary, 4 points, about 16 s. |
| How does CYP2D6 status affect tamoxifen benefit? | Not run yet. The earlier "coffee" wording was too narrow and refused. |

Don't type patient names in this box: phone and ID numbers are masked, but a free-typed name is not detected.

## The honesty beats (these are the point of the product)

- **"Give me a description of this case"** is not an evidence question, so Athena says it
  can't find verified evidence. Show the **Overview** tab instead: "Ask answers from
  sources, the Overview summarises the chart."
- A refusal is the safe outcome: claims that are not backed by a cited source are removed,
  and the answer says how many.
- Always open citation **[1]** and read the drug and study from the source.

## Known limits (say them if asked)

- The lung evidence is real CIViC data, loaded for this demo. It is not a lung-specific
  knowledge base: the lung answers lean on a few studies.
- On some evidence cards the drug chip shows one drug when a study tested several.
