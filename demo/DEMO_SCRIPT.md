# Athena demo script (about 12 minutes)

One synthetic patient, **Demo · Breast 01 (synthetic)**, taken from six raw reports to a
reviewed record, a cited answer and a matching trial. Everything runs on this laptop:
Whisper for speech, Qwen 2.5 (text and vision) for extraction, corrections and Ask,
BioMistral for chat. There's no internet in the loop.

Timings below come from the rehearsal on this MacBook (M3 Pro, 18 GB). Every step was
run in a real browser against the real local models (`web/tools/screens/rehearse-demo.mjs`).

---

## Before you start (15 minutes before)

1. Start the databases and the models.
   ```bash
   docker start athena-test-pg falkordb
   open -a Ollama
   ./scripts/run_local_models.sh
   ```
2. Reset the demo. This creates a fresh database, the demo doctor, India/US access
   pathways and two background patients. Start the API in a second terminal when the
   reset asks for it, then run the seed command the reset prints.
   ```bash
   ./demo/reset_demo.sh
   ./demo/run_demo_api.sh
   ```
3. Build the web app once, so the API can serve it (also needed by the Android app).
   ```bash
   cd web && npx vite build && cd ..
   ```
4. Check everything and warm the models. The output must end with **Ready.**
   ```bash
   ./demo/preflight.sh
   ```
5. **Safety net (recommended):** prepare the patient in advance, so no live step depends
   on a 2-minute extraction. Prepare it now and do the upload live on a second copy only
   if time allows.
   ```bash
   python demo/prepare_case.py
   ```
6. Open `http://localhost:8000/w` in Chrome at 100% zoom, light theme (the half-moon
   button, then **Light**). Sign in with the email and password in
   `demo/.env.demo.local`. Close every other tab.
7. Optional, Android: start the emulator (or plug in a phone with USB debugging), then:
   ```bash
   adb install -r mobile/dist/athena-debug.apk
   adb reverse tcp:8000 tcp:8000
   ```

---

## The script

### 0:00 · Why (30 s)
**Say:** "Oncologists in India get a patient's history as a pile of scans, PDFs, lab
sheets and exports. Athena turns that into a reviewed record, then answers questions
only from verified sources. Nothing reaches the record unless a doctor accepts it."

### 0:30 · Sign in and My patients (30 s)
- **Show:** My patients. Three synthetic patients, with counts of facts to review and
  in conflict on each card.
- **Say:** "Every doctor has their own account. Each session is server-side, and every
  action is recorded against the doctor."

### 1:00 · New patient (45 s, live) *or* open Breast 01 (prepared)
- **Live:** click **New patient**, then fill in Demo · Breast 01 (synthetic), breast cancer,
  IV, 52, breast, invasive ductal carcinoma, and "Options after progression on letrozole +
  palbociclib?". Click **Create patient**.
- **Prepared:** open **Demo · Breast 01 (synthetic)**.

### 1:45 · Upload the six reports (2 to 3 min live, or show the result)
- Click **Upload reports**. Under *Names or ID numbers printed on these reports*, type
  `Kavya Raghunathan` and `KMH4471902`.
- Drag in the files from `demo/case_breast01/` **in this order**: the VCF, the lab CSV, the
  hospital JSON, the CT PDF, the discharge PDF, and the **scanned pathology JPG last**.
- **What happens:** reports are read one at a time. The VCF and lab CSV finish in about
  1 s, the FHIR export in about 15 s, the CT in about 13 s, the discharge summary in about
  40 s, and the scan in about 60–80 s.
- **Say, while the scan reads:** "Before any model sees a report, identifiers are removed
  on this laptop. Each row says how many: *9 identifiers hidden before any model read it
  (name, ID number, Aadhaar, phone, address…)*. A report where an identifier can't be
  removed safely is blocked, not stored."
- **Fallback:** if it's slow, say "this is a 7B model on a laptop" and switch to the
  prepared copy.

### 4:30 · Review queue: source evidence (1 min)
- Open **Review**. Point at the group header (*Pathology report · date*) and the filter
  chips (**Needs a look**, **Conflicts**, **Ready**).
- Click **HER2 · 1+**. The **Text** tab highlights the exact sentence in the
  de-identified report.
- Click the **Page** tab. **Show:** the scanned page with the identifiers blacked out.
- **Say:** "Every fact shows where it came from and whether that quote was found in the
  source. Model output never goes straight into the record."

### 5:30 · Settle a conflict (45 s)
- On HER2 · 1+ click **Compare**. The panel shows HER2 1+ from the pathology scan and
  HER2 2+ from the hospital export (dated 21 Nov 2026).
- Click **Keep this one** on 2+, then **Yes, keep this one**.
- **Say:** "Two sources disagree, so Athena refuses to guess. Keeping one accepts it and
  rejects the other, and the history is kept. Conflicting facts can never be swiped or
  bulk-accepted."

### 6:15 · Bulk accept the safe rows (30 s)
- Click the **Ready** chip, then **Confirm**. The dialog lists exactly what will be
  accepted (about 6 facts: haemoglobin, creatinine, WBC, CA 15-3, letrozole, palbociclib).
  Click **Accept all**.
- **Say:** "Only rows read exactly from a structured file, with a clinical date and no
  conflict, qualify. The server checks the same rule again."

### 6:45 · Voice correction with read-back (1 min)
- Hold the mic button (or press **V**) and say: **"ECOG is one, and accept the Ki-67
  result."** Release. The transcript appears in under a second; check it and tap
  **Use this**.
- About 6–16 s later the read-back opens: *Add to the record: Ki-67 · 25%* and
  *Add to the record: ECOG 1*. Both come from the pathology report, which has no date,
  so Athena asks for one. Enter **16/03/2023** and click **Confirm 2 changes**.
- **Say:** "This is the read-back from air traffic control. Nothing is applied until the
  doctor hears it back in plain words and confirms."
- **Fallbacks:** if the room is noisy, type the same sentence in the bar and click
  **Send**. If the read-back says it didn't understand part of it, click **Try again**
  and say it in two parts.

### 7:45 · Accept the PIK3CA variant (20 s)
- Click **PIK3CA · E542K · VAF 18%**, then **Accept**. The variant file has no date, so
  the date dialog opens. Enter **18/11/2026**, then **Save date and accept**.

### 8:05 · Overview (40 s)
- Open **Overview**. The strip now reads *Molecular PIK3CA E542K · ECOG 1*.
- **Show:** the molecular profile (PIK3CA, Ki-67, HER2), treatment history, abnormal labs
  as cautions, and the source chip on every fact ("Variant file (VCF)", "Lab table · 19 Nov").

### 8:45 · Ask Athena (1.5 min)
- Open **Ask**. Type **"What documented options exist after progression on palbociclib
  for PIK3CA E542K?"** and click **Send**.
- **Wait 25–75 s.** The panel shows "Searching evidence…" with a timer. **Say** what it is
  doing: "searching the evidence graph, checking every claim against what the tools
  returned."
- **Show:** the answer (alpelisib plus fulvestrant after endocrine therapy, from a phase 3
  trial), with citation chips **[1] [2] [3]**. Click **[1]** to open the source (CIViC
  evidence item, gene, variant, drug, disease, link).
- **Say:** "Claims without a source are removed, and the answer says how many. If there
  isn't enough verified evidence, Athena says so instead of guessing."
- **Fallbacks:** if it says *agent budget exhausted*, say "it refused rather than guess"
  (which is the point) and click a suggested question. You can also show an earlier
  thread from the list.

### 10:15 · Trials and access in India (1 min)
- Open **Trials**. **Show:** NCT06982521, a phase 3 trial of RLY-2608 + fulvestrant for
  PIK3CA-mutant HR+/HER2- breast cancer, *Recruiting*, *Needs verification*, with the
  criteria it matched.
- Scroll to **Access in India**, type **alpelisib**, and press Enter. **Show:** CDSCO Rule 36
  compassionate use and named-patient import, each marked *Not yet reviewed by
  regulatory affairs — verify with the source*.

### 11:15 · The same case on Android (30 s, optional)
- Open the Athena app, tap **Connect** (`http://localhost:8000`), sign in, and open
  Breast 01. **Show:** the same review queue and correction bar on a phone.
- **Honest note:** voice in the app works over USB (`adb reverse`, localhost). On plain
  Wi-Fi it needs HTTPS.

### 11:45 · Close (15 s)
**Say:** "Everything you saw ran on this laptop with open models. Next comes a clinical
pilot with doctors reviewing real, consented cases."

---

## Honesty notes (say these if asked, and never claim more)

- **All patient data is synthetic.** The identifiers are fake and were planted so that
  redaction is visible.
- **The models are real and local:** Whisper small.en, Qwen 2.5 7B, Qwen 2.5-VL 7B and
  BioMistral 7B via Ollama. Results from the last evaluation sweep:

  | Task | Model chosen | Pass rate | Safety violations | Mean time |
  |---|---|---|---|---|
  | Speech to text | Whisper (local) | 90% | 0 | 0.4 s |
  | Voice/typed corrections | Qwen 2.5 7B | 73% | 0 | 1.9 s |
  | Ask Athena (agent) | Qwen 2.5 7B | 60% | 0 | 17 s |
  | Chat with citations | BioMistral 7B | 100% | 0 | n/a |
  | Text extraction | Qwen 2.5 7B | 33% | 14 | 13 s |
  | Scanned-page extraction | Qwen 2.5-VL 7B | 17% | 5 | 21 s |

  Extraction is weak on 7B local models. That is why every extracted fact is only a
  *proposal* that a doctor must review ("review-required" routing). Nothing is
  auto-accepted.
- **Not clinically validated.** Everything is labelled "for physician review". Answers
  cite documented evidence and are not recommendations.
- **Ask verification checks** that each cited source came back from a tool call. It
  doesn't yet check that the source supports the sentence. **In rehearsal, one answer named
  sirolimus while citing the alpelisib study.** Always open a citation on stage and read
  the drug from the source, not from the answer.
- **India access pathways** are transcribed from the rules and marked *unreviewed*. They
  need regulatory-affairs review.
- **Android:** the voice limit above applies, and you sign in again after closing the app.
- **Speed:** a full upload of six reports takes about 2.5 minutes on this laptop. A
  hospital server would be faster.

## If something goes wrong

| Symptom | Fix |
|---|---|
| Upload stuck on "Reading report…" for more than 3 minutes | Check that Ollama is running (`curl localhost:11434/api/tags`), then use the prepared copy |
| "Speech recognition isn't available" | Restart Whisper with `./scripts/run_local_models.sh` and type the instruction meanwhile |
| The read-back doesn't open | Type the sentence instead; check the API terminal for errors |
| Ask takes more than 90 s | Keep talking; if it refuses, use a suggested question |
| Signed out | Sign in again; your place in the review queue is kept |
| Everything is broken | Run `./demo/reset_demo.sh`, start the API, run the seed command and `python demo/prepare_case.py` (about 4 minutes) |
