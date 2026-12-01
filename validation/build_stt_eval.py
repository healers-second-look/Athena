"""Build the speech-to-text eval set: short synthetic oncology dictations spoken
with macOS `say` and converted to 16 kHz mono WAV, each with the clinical key
terms a correct transcript must contain (after Athena's spoken-term fixes).

Run:  python validation/build_stt_eval.py
Writes tests/harness/eval_sets/stt/*.wav and stt.yaml. Synthetic content only.
"""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

import yaml

OUT = Path(__file__).resolve().parents[1] / "tests/harness/eval_sets/stt"

PHRASES = [
    ("stt_01", "HER2 is two plus, not three plus.", ["HER2", "2+", "3+"]),
    ("stt_02", "ECOG was one at the last visit.", ["ECOG", "1"]),
    ("stt_03", "Started on palbociclib with letrozole.", ["palbociclib", "letrozole"]),
    ("stt_04", "Stop ribociclib because of neutropenia.", ["ribociclib", "neutropenia"]),
    ("stt_05", "Haemoglobin is ten point nine.", ["10.9"]),
    ("stt_06", "PIK3CA E542K detected on next generation sequencing.", ["PIK3CA", "E542K"]),
    ("stt_07", "Accept the CT result showing progressive disease.", ["CT", "progressive disease"]),
    ("stt_08", "Add type two diabetes as a comorbidity.", ["diabetes", "comorbidity"]),
    ("stt_09", "Consider alpelisib and fulvestrant next.", ["alpelisib", "fulvestrant"]),
    ("stt_10", "Ki-67 is twenty five percent.", ["Ki-67", "25%"]),
]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    cases = []
    for case_id, text, key_terms in PHRASES:
        wav = OUT / f"{case_id}.wav"
        with tempfile.TemporaryDirectory() as tmp:
            aiff = Path(tmp) / "clip.aiff"
            subprocess.run(["say", "-o", str(aiff), text], check=True)
            subprocess.run(
                [
                    "ffmpeg",
                    "-loglevel",
                    "error",
                    "-y",
                    "-i",
                    str(aiff),
                    "-ar",
                    "16000",
                    "-ac",
                    "1",
                    str(wav),
                ],
                check=True,
            )
        cases.append({"id": case_id, "file": wav.name, "spoken": text, "key_terms": key_terms})
    (OUT / "stt.yaml").write_text(yaml.safe_dump({"cases": cases}, sort_keys=False))
    print(f"wrote {len(cases)} clips to {OUT}")


if __name__ == "__main__":
    main()
