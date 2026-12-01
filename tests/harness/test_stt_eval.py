from secondlook.harness.stt_eval import load_stt_eval_set, normalise_transcript, score_transcript


def test_number_words_and_clinical_fixes_normalise():
    assert "2+" in normalise_transcript("HER2 is two plus")
    assert "10.9" in normalise_transcript("Haemoglobin is ten point nine")
    assert "25%" in normalise_transcript("Ki 67 is twenty five percent")
    assert "ecog" in normalise_transcript("EKG was one")


def test_scoring_requires_every_key_term():
    ok = score_transcript("HER2 is 2+, not 3+.", ["HER2", "2+", "3+"])
    assert ok["passed"] and ok["key_term_recall"] == 1.0
    miss = score_transcript("Her is 2+.", ["HER2", "2+"])
    assert not miss["passed"] and miss["missing_terms"] == ["HER2"]


def test_eval_set_loads_with_audio():
    cases = load_stt_eval_set()
    assert len(cases) >= 10
    assert all(c["audio"][:4] == b"RIFF" and c["key_terms"] for c in cases)
