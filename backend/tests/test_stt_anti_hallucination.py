from __future__ import annotations

import array
import math
import wave
from types import SimpleNamespace

import pytest
import torch

from app.services import extraction_service, stt_service
from app.services.stt_service import (
    STTService,
    _filter_reliable_segments,
    _inspect_wav_energy,
    _is_hallucination_text,
)


def _write_test_wav(path, *, duration_sec: float, amplitude: int, sample_rate: int = 16000):
    nframes = int(duration_sec * sample_rate)
    samples = array.array(
        "h",
        (
            int(amplitude * math.sin(2.0 * math.pi * 440.0 * i / sample_rate))
            for i in range(nframes)
        ),
    )
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(samples.tobytes())


def test_is_hallucination_text_rejects_known_phrases_and_loops():
    assert _is_hallucination_text(
        "Hãy subscribe cho kênh Ghiền Mì Gõ để không bỏ lỡ những video hấp dẫn"
    )
    assert _is_hallucination_text("Cảm ơn các bạn đã theo dõi.")
    assert _is_hallucination_text("... --- !!!")
    assert _is_hallucination_text("à à à à à")
    assert _is_hallucination_text("bé bé bé bé bé bé ăn")


def test_is_hallucination_text_accepts_real_kindergarten_speech():
    assert not _is_hallucination_text(
        "Bé An hôm nay ăn hết cơm, ngủ trưa ngoan, chiều chơi vui vẻ."
    )
    assert not _is_hallucination_text("Cô ơi bé hơi sốt nhẹ 37.5 độ.")


def test_filter_reliable_segments_drops_low_confidence_and_hallucinations():
    segments = [
        SimpleNamespace(
            text="Cảm ơn các bạn đã theo dõi",
            no_speech_prob=0.1,
            avg_logprob=-0.2,
            compression_ratio=1.1,
        ),
        SimpleNamespace(
            text="tiếng ồn nền",
            no_speech_prob=0.85,
            avg_logprob=-0.2,
            compression_ratio=1.1,
        ),
        SimpleNamespace(
            text="đoạn không rõ",
            no_speech_prob=0.1,
            avg_logprob=-1.5,
            compression_ratio=1.1,
        ),
        SimpleNamespace(
            text="lặp bất thường",
            no_speech_prob=0.1,
            avg_logprob=-0.3,
            compression_ratio=3.0,
        ),
        SimpleNamespace(
            text="Bé Bống hôm nay ăn hết suất cơm trưa.",
            no_speech_prob=0.1,
            avg_logprob=-0.3,
            compression_ratio=1.2,
        ),
    ]
    assert _filter_reliable_segments(segments) == "Bé Bống hôm nay ăn hết suất cơm trưa."


def test_inspect_wav_energy_rejects_short_and_silent_audio(tmp_path):
    short_wav = tmp_path / "short.wav"
    silent_wav = tmp_path / "silent.wav"
    speech_wav = tmp_path / "speech.wav"
    _write_test_wav(short_wav, duration_sec=0.2, amplitude=5000)
    _write_test_wav(silent_wav, duration_sec=1.0, amplitude=0)
    _write_test_wav(speech_wav, duration_sec=1.0, amplitude=5000)

    short_dur, _ = _inspect_wav_energy(str(short_wav))
    silent_dur, silent_rms = _inspect_wav_energy(str(silent_wav))
    speech_dur, speech_rms = _inspect_wav_energy(str(speech_wav))
    assert short_dur < 0.35
    assert silent_dur >= 0.99 and silent_rms < -50.0
    assert speech_dur >= 0.99 and speech_rms > -30.0

    svc = object.__new__(STTService)
    svc.device = "cpu"
    svc.model_id = "fake"
    svc.model = SimpleNamespace(transcribe=lambda *a, **kw: pytest.fail("Should not call model"))

    with pytest.raises(ValueError, match="quá ngắn"):
        svc._transcribe_path(str(short_wav))
    with pytest.raises(ValueError, match="Micro không thu được âm thanh"):
        svc._transcribe_path(str(silent_wav))


def test_transcribe_path_passes_hardened_decoder_params_and_no_fallback(monkeypatch):
    recorded_kwargs: list[dict] = []

    class _FakeModel:
        def transcribe(self, audio_path, **kwargs):
            recorded_kwargs.append(kwargs)
            return iter([]), None

    monkeypatch.setattr(
        stt_service,
        "_detect_audio_volume",
        lambda _p: {"max_volume": -20.0, "mean_volume": -40.0},
    )
    svc = object.__new__(STTService)
    svc.device = "cpu"
    svc.model_id = "fake"
    svc.model = _FakeModel()

    with pytest.raises(ValueError, match="Không phát hiện giọng nói trong bản ghi âm"):
        svc._transcribe_path("silence.mp3")

    assert len(recorded_kwargs) == 1
    kw = recorded_kwargs[0]
    assert kw["vad_filter"] is True
    assert kw["vad_parameters"]["min_speech_duration_ms"] == 250
    assert kw["temperature"] == 0.0
    assert kw["repetition_penalty"] == 1.1
    assert kw["no_repeat_ngram_size"] == 3
    assert kw["beam_size"] == 1

    svc.device = "cuda"
    recorded_kwargs.clear()
    with pytest.raises(ValueError):
        svc._transcribe_path("silence.mp3")
    assert recorded_kwargs[0]["beam_size"] == 2


def test_decode_bio_predictions_filters_low_confidence_non_o(monkeypatch):
    monkeypatch.setattr(
        extraction_service,
        "_id_to_label",
        {0: "O", 1: "B-MEAL", 2: "B-HEALTH"},
    )
    logits = torch.tensor([[[0.0, 2.5, 0.0], [0.4, 0.5, 0.7]]])
    labels = extraction_service._decode_bio_predictions(logits, 2)
    assert labels == ["B-MEAL", "O"]
