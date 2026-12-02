from secondlook.ingest.speech_terms import fix_clinical_terms


def test_ecog_mishearings_fixed_only_before_a_score():
    assert fix_clinical_terms("EKG was 1") == "ECOG was 1"
    assert fix_clinical_terms("Ekad is two") == "ECOG is two"
    assert fix_clinical_terms("e cog score 3") == "ECOG score 3"
    # Not a performance score context: leave alone.
    assert fix_clinical_terms("EKG shows sinus rhythm") == "EKG shows sinus rhythm"
    assert fix_clinical_terms("ECG was normal") == "ECG was normal"


def test_her2_spoken_forms():
    assert fix_clinical_terms("Her 2 is 2+") == "HER2 is 2+"
    assert fix_clinical_terms("her two is three plus") == "HER2 is three plus"
    assert fix_clinical_terms("other 2 things") == "other 2 things"
