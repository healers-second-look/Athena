"""Review transcribe route tests (ffmpeg + FakeSpeechModel)."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from secondlook.api.app import create_app
from secondlook.api.db import get_session
from secondlook.api.deps import get_speech_model_for_task, get_store
from secondlook.api.principal import get_staff_store
from secondlook.case.intake_store import IntakeStore
from secondlook.case.models import Base
from secondlook.case.store import CaseStore
from secondlook.llm.speech import Transcript
from secondlook.llm.testing import FakeSpeechModel

DATABASE_URL = "postgresql+psycopg://athena:athena@localhost:5433/athena"
TRANSCRIPT_MARKER = "TRANSCRIBE_NEVER_LOG_OR_STORE_XYZ"


@pytest.fixture
def pg_session():
    pytest.importorskip("sqlalchemy")
    from sqlalchemy import create_engine
    from sqlalchemy.exc import OperationalError
    from sqlalchemy.orm import Session

    engine = create_engine(DATABASE_URL)
    try:
        with engine.connect():
            pass
    except OperationalError:
        pytest.skip("Postgres not reachable")
    Base.metadata.create_all(engine)
    with Session(engine) as db_session:
        yield db_session
        db_session.rollback()
    Base.metadata.drop_all(engine)


@pytest.fixture
def transcribe_client(pg_session, monkeypatch):
    monkeypatch.setenv("ATHENA_API_AUTH_DISABLED", "true")
    app = create_app()
    store = CaseStore(pg_session)

    def session_dep():
        yield pg_session
        pg_session.commit()

    from .fakes_staff import FakeStaffStore

    app.dependency_overrides[get_session] = session_dep
    app.dependency_overrides[get_store] = lambda: store
    app.dependency_overrides[get_staff_store] = lambda: FakeStaffStore()
    case = store.create_case(label="Audio", cancer_type="NSCLC")
    return TestClient(app), store, pg_session, case


def _ffmpeg_exists() -> bool:
    return shutil.which("ffmpeg") is not None


def _make_webm(path: Path) -> None:
    subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=1",
            "-c:a",
            "libopus",
            str(path),
        ],
        check=True,
        timeout=30,
    )


def _make_wav(path: Path) -> None:
    subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=1",
            "-ac",
            "1",
            "-ar",
            "16000",
            str(path),
        ],
        check=True,
        timeout=30,
    )


def _make_long_wav(path: Path, seconds: int) -> None:
    subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"anullsrc=r=16000:cl=mono:d={seconds}",
            str(path),
        ],
        check=True,
        timeout=120,
    )


@pytest.mark.integration
@pytest.mark.skipif(not _ffmpeg_exists(), reason="ffmpeg not available")
def test_transcribe_webm_transcodes_to_16k_mono_wav(transcribe_client, caplog):
    client, store, pg_session, case = transcribe_client
    intake = IntakeStore(pg_session, store)
    n_docs_before = len(intake.list_documents(case.id))

    def _script(audio: bytes, *, media_type, language=None, prompt=None):
        assert media_type == "audio/wav"
        assert audio[:4] == b"RIFF"
        assert audio[8:12] == b"WAVE"
        rate = int.from_bytes(audio[24:28], "little")
        assert rate == 16000
        return Transcript(text=TRANSCRIPT_MARKER, language=language or "en", duration_s=1.0)

    speech = FakeSpeechModel([_script])
    client.app.dependency_overrides[get_speech_model_for_task] = lambda: speech

    with tempfile.TemporaryDirectory() as tmp:
        webm = Path(tmp) / "clip.webm"
        _make_webm(webm)
        audio_bytes = webm.read_bytes()

        with caplog.at_level("INFO"):
            resp = client.post(
                f"/api/cases/{case.id}/review/transcribe",
                files={"file": ("clip.webm", audio_bytes, "audio/webm")},
            )
        assert resp.status_code == 200
        assert resp.json()["text"] == TRANSCRIPT_MARKER
        assert TRANSCRIPT_MARKER not in caplog.text
        assert audio_bytes[:32].decode("latin-1", errors="ignore") not in caplog.text
        assert len(intake.list_documents(case.id)) == n_docs_before


@pytest.mark.integration
@pytest.mark.skipif(not _ffmpeg_exists(), reason="ffmpeg not available")
def test_transcribe_wav_passes_through(transcribe_client):
    client, _, _, case = transcribe_client
    observed: dict[str, object] = {}

    def _script(audio: bytes, *, media_type, language=None, prompt=None):
        observed["wav"] = audio
        observed["media_type"] = media_type
        return Transcript(text="ok", language=language or "en", duration_s=1.0)

    client.app.dependency_overrides[get_speech_model_for_task] = lambda: FakeSpeechModel([_script])
    with tempfile.TemporaryDirectory() as tmp:
        wav_path = Path(tmp) / "clip.wav"
        _make_wav(wav_path)
        raw = wav_path.read_bytes()
        resp = client.post(
            f"/api/cases/{case.id}/review/transcribe",
            files={"file": ("clip.wav", raw, "audio/wav")},
        )
        assert resp.status_code == 200
        assert observed["media_type"] == "audio/wav"
        assert observed["wav"] == raw


@pytest.mark.integration
@pytest.mark.skipif(not _ffmpeg_exists(), reason="ffmpeg not available")
def test_transcribe_too_long_audio_rejected(transcribe_client):
    client, _, _, case = transcribe_client
    client.app.dependency_overrides[get_speech_model_for_task] = lambda: FakeSpeechModel(
        [Transcript(text="x", language="en")]
    )
    with tempfile.TemporaryDirectory() as tmp:
        wav_path = Path(tmp) / "long.wav"
        _make_long_wav(wav_path, 121)
        resp = client.post(
            f"/api/cases/{case.id}/review/transcribe",
            files={"file": ("long.wav", wav_path.read_bytes(), "audio/wav")},
        )
        assert resp.status_code == 413


def test_transcribe_oversized_bytes_413(transcribe_client):
    client, _, _, case = transcribe_client
    client.app.dependency_overrides[get_speech_model_for_task] = lambda: FakeSpeechModel(
        [Transcript(text="x", language="en")]
    )
    resp = client.post(
        f"/api/cases/{case.id}/review/transcribe",
        files={"file": ("huge.wav", b"x" * (10 * 1024 * 1024 + 1), "audio/wav")},
    )
    assert resp.status_code == 413


def test_transcribe_no_stt_route_503(transcribe_client):
    client, _, _, case = transcribe_client

    def boom():
        raise HTTPException(status_code=503, detail="no route for task 'stt'")

    client.app.dependency_overrides[get_speech_model_for_task] = boom
    resp = client.post(
        f"/api/cases/{case.id}/review/transcribe",
        files={"file": ("t.wav", b"RIFF" + b"\x00" * 64, "audio/wav")},
    )
    assert resp.status_code == 503


@pytest.mark.integration
def test_transcribe_missing_ffmpeg_503(transcribe_client, monkeypatch):
    client, _, _, case = transcribe_client
    monkeypatch.setattr("secondlook.api.audio_prep.shutil.which", lambda _name: None)
    client.app.dependency_overrides[get_speech_model_for_task] = lambda: FakeSpeechModel(
        [Transcript(text="never called", language="en")]
    )
    resp = client.post(
        f"/api/cases/{case.id}/review/transcribe",
        files={"file": ("clip.webm", b"\x1a\x45\xdf\xa3" + b"\x00" * 32, "audio/webm")},
    )
    assert resp.status_code == 503
