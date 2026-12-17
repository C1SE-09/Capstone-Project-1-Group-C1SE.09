"""backend/app/services/stt_service.py
Service quản lý mô hình Speech-to-Text PhoWhisper (Fast-Whisper / CTranslate2).
Tự động chọn GPU CUDA hoặc CPU fallback, hỗ trợ Singleton Lazy-Loading.
"""

import array
import logging
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import wave
from collections import Counter
from collections.abc import Iterable
from pathlib import Path
from typing import Any, Literal

import ctranslate2
from faster_whisper import WhisperModel

logger = logging.getLogger(__name__)

# --- Cấu hình DLL / thư viện NVIDIA trên Windows và Linux (Docker) ---
if sys.platform == "win32":
    try:
        import site

        for sp in site.getsitepackages():
            nvidia_dir = os.path.join(sp, "nvidia")
            if os.path.isdir(nvidia_dir):
                for sub in os.listdir(nvidia_dir):
                    bin_dir = os.path.join(nvidia_dir, sub, "bin")
                    if os.path.isdir(bin_dir):
                        try:
                            os.add_dll_directory(bin_dir)
                        except (AttributeError, OSError):
                            pass
                        if bin_dir not in os.environ.get("PATH", ""):
                            os.environ["PATH"] = (
                                bin_dir + os.path.pathsep + os.environ.get("PATH", "")
                            )
    except (AttributeError, ImportError, OSError):
        pass
else:
    # Linux / Docker container: nạp đường dẫn cublas và cudnn từ pip package
    try:
        import ctypes
        import site

        extra_paths = []
        for sp in site.getsitepackages():
            for pkg in ("cublas", "cudnn"):
                lib_dir = os.path.join(sp, "nvidia", pkg, "lib")
                if os.path.isdir(lib_dir):
                    extra_paths.append(lib_dir)

        if extra_paths:
            cur_ld = os.environ.get("LD_LIBRARY_PATH", "")
            os.environ["LD_LIBRARY_PATH"] = ":".join(extra_paths) + (
                (":" + cur_ld) if cur_ld else ""
            )
            # Preload shared libraries để dlopen trong ctranslate2 tìm thấy
            for p in extra_paths:
                for f in sorted(os.listdir(p)):
                    if f.endswith(".so") or ".so." in f:
                        try:
                            ctypes.CDLL(os.path.join(p, f))
                        except OSError:
                            pass
    except (AttributeError, ImportError, OSError):
        pass

_DEFAULT_REPO_ID = "vudang449/PhoWhisper-large-ct2"
_LOCAL_MODEL_PATH = (
    Path(__file__).resolve().parent.parent.parent / "models" / "PhoWhisper-large-ct2"
)

_ENV_MODEL = os.getenv("PHOWHISPER_MODEL_ID", "")
if _ENV_MODEL and _ENV_MODEL != _DEFAULT_REPO_ID:
    MODEL_ID = _ENV_MODEL
elif (_LOCAL_MODEL_PATH / "model.bin").is_file():
    MODEL_ID = str(_LOCAL_MODEL_PATH)
else:
    MODEL_ID = _ENV_MODEL or _DEFAULT_REPO_ID


def cuda_available() -> bool:
    """Kiểm tra GPU CUDA khả dụng cho CTranslate2."""
    try:
        return ctranslate2.get_cuda_device_count() > 0
    except (RuntimeError, AttributeError, ValueError):
        return False


def _ffmpeg_available() -> bool:
    """Kiểm tra ffmpeg có sẵn trên hệ thống."""
    return shutil.which("ffmpeg") is not None


def _detect_audio_volume(path: str) -> dict[str, float]:
    """Kiểm tra max_volume và mean_volume của file audio bằng ffmpeg."""
    if not _ffmpeg_available():
        return {}
    try:
        res = subprocess.run(
            ["ffmpeg", "-hide_banner", "-i", path, "-af", "volumedetect", "-f", "null", "-"],
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
        vol_info = {}
        for line in res.stderr.splitlines():
            if "max_volume:" in line:
                val = line.split("max_volume:")[1].replace("dB", "").strip()
                vol_info["max_volume"] = float(val)
            elif "mean_volume:" in line:
                val = line.split("mean_volume:")[1].replace("dB", "").strip()
                vol_info["mean_volume"] = float(val)
        return vol_info
    except (subprocess.SubprocessError, OSError):
        return {}


def _convert_to_wav(src_path: str) -> str | None:
    """
    Chuyển audio (.m4a/.mp3/.webm/...) sang WAV 16kHz mono bằng ffmpeg.

    Trả về đường dẫn file WAV mới, hoặc None nếu không chuyển được.
    """
    if not _ffmpeg_available():
        return None

    dst_fd, dst_path = tempfile.mkstemp(suffix=".wav")
    os.close(dst_fd)
    try:
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                src_path,
                "-ac",
                "1",
                "-ar",
                "16000",
                "-f",
                "wav",
                dst_path,
            ],
            check=True,
            capture_output=True,
            timeout=300,
        )
        if os.path.getsize(dst_path) == 0:
            os.remove(dst_path)
            return None
        return dst_path
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError) as exc:
        logger.warning("[STT] Không chuyển được audio sang WAV: %s", exc)
        if os.path.exists(dst_path):
            try:
                os.remove(dst_path)
            except OSError:
                pass
        return None


_NO_SPEECH_THRESHOLD = 0.6
_LOG_PROB_THRESHOLD = -1.0
_COMPRESSION_RATIO_THRESHOLD = 2.4
_MIN_AUDIO_DURATION_SEC = 0.35
_MIN_WAV_RMS_DB = -50.0

_HALLUCINATION_PHRASES: tuple[str, ...] = (
    "hãy subscribe cho kênh",
    "subscribe cho kênh",
    "đăng ký kênh",
    "bấm chuông",
    "cảm ơn các bạn đã theo dõi",
    "cảm ơn các bạn đã xem",
    "cảm ơn đã theo dõi",
    "cảm ơn đã xem",
    "ghiền mì gõ",
    "la la school",
    "hẹn gặp lại các bạn",
    "chào mừng các bạn đến với kênh",
    "phụ đề được thực hiện bởi",
    "subtitles by",
    "thank you for watching",
    "thanks for watching",
)


def _is_hallucination_text(text: str) -> bool:
    """Nhận diện câu ảo giác hoặc chuỗi lặp từ vô nghĩa khi bản ghi không có tiếng nói."""
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    if not cleaned or not re.search(r"[^\W_]", cleaned):
        return True

    lowered = cleaned.lower()
    if any(phrase in lowered for phrase in _HALLUCINATION_PHRASES):
        return True

    tokens = re.findall(r"[^\W_]+", lowered)
    if not tokens:
        return True

    consecutive = 1
    for i in range(1, len(tokens)):
        if tokens[i] == tokens[i - 1]:
            consecutive += 1
            if consecutive >= 4:
                return True
        else:
            consecutive = 1

    if len(tokens) >= 6:
        top_count = Counter(tokens).most_common(1)[0][1]
        if top_count / len(tokens) >= 0.6:
            return True

    return False


def _filter_reliable_segments(segments: Iterable[Any]) -> str:
    """Lọc bỏ các segment không đáng tin cậy hoặc mang dấu hiệu ảo giác."""
    kept: list[str] = []
    for seg in segments:
        if getattr(seg, "no_speech_prob", 0.0) > _NO_SPEECH_THRESHOLD:
            continue
        if getattr(seg, "avg_logprob", 0.0) < _LOG_PROB_THRESHOLD:
            continue
        if getattr(seg, "compression_ratio", 0.0) > _COMPRESSION_RATIO_THRESHOLD:
            continue
        seg_text = re.sub(r"\s+", " ", (getattr(seg, "text", "") or "").strip())
        if not seg_text or _is_hallucination_text(seg_text):
            continue
        kept.append(seg_text)

    joined = re.sub(r"\s+", " ", " ".join(kept)).strip()
    if not joined or _is_hallucination_text(joined):
        return ""
    return joined


def _inspect_wav_energy(path: str) -> tuple[float, float] | None:
    """Đọc nhanh thời lượng (giây) và mức năng lượng RMS (dB) của file WAV PCM 16-bit."""
    if not path.lower().endswith(".wav") or not os.path.isfile(path):
        return None
    try:
        with wave.open(path, "rb") as wf:
            sampwidth = wf.getsampwidth()
            framerate = wf.getframerate()
            nframes = wf.getnframes()
            if sampwidth != 2 or framerate <= 0:
                return None
            duration_sec = nframes / float(framerate)
            raw = wf.readframes(nframes)
    except (wave.Error, OSError):
        return None

    samples = array.array("h")
    samples.frombytes(raw)
    if sys.byteorder == "big":
        samples.byteswap()
    if not samples:
        return duration_sec, -120.0

    mean_sq = sum(s * s for s in samples) / len(samples)
    rms = math.sqrt(mean_sq) / 32768.0
    rms_db = 20.0 * math.log10(rms) if rms > 0.0 else -120.0
    return duration_sec, rms_db


class STTService:
    """Lớp dịch vụ nạp model PhoWhisper và nhận dạng giọng nói."""

    def __init__(
        self,
        model_id: str = MODEL_ID,
        device: Literal["auto", "cuda", "cpu"] = "auto",
    ) -> None:
        self.model_id = model_id
        self.device, self.model = self._load_model(device)

    def _load_model(self, requested_device: str) -> tuple[str, WhisperModel]:
        use_cuda = requested_device in {"auto", "cuda"} and cuda_available()
        if use_cuda:
            try:
                logger.info("[STT] Nạp mô hình PhoWhisper trên GPU (CUDA)")
                return "cuda", WhisperModel(
                    self.model_id, device="cuda", compute_type="float16", num_workers=1
                )
            except (RuntimeError, ValueError, OSError) as exc:
                logger.warning("[STT] CUDA error: %s. Fallback sang CPU", exc)

        logger.info("[STT] Nạp mô hình PhoWhisper trên CPU")
        return "cpu", WhisperModel(
            self.model_id,
            device="cpu",
            compute_type="int8",
            cpu_threads=0,
            num_workers=1,
        )

    def transcribe(self, audio_path: str) -> str:
        """Nhận dạng âm thanh từ file thành văn bản tiếng Việt."""
        if not os.path.isfile(audio_path):
            raise FileNotFoundError(f"Không tìm thấy file: {audio_path}")
        if os.path.getsize(audio_path) == 0:
            raise ValueError(f"File audio rỗng: {audio_path}")

        # Chuẩn hoá sang WAV trước khi nhận dạng để hỗ trợ .m4a/.mp3/.webm...
        normalized_path = None
        target_path = audio_path
        if not audio_path.lower().endswith(".wav"):
            normalized_path = _convert_to_wav(audio_path)
            if normalized_path:
                target_path = normalized_path

        try:
            return self._transcribe_path(target_path)
        finally:
            if normalized_path and os.path.exists(normalized_path):
                try:
                    os.remove(normalized_path)
                except OSError:
                    pass

    def _transcribe_path(self, audio_path: str) -> str:
        """Chạy model PhoWhisper trên một file audio đã đọc được."""
        wav_stats = _inspect_wav_energy(audio_path)
        if wav_stats is not None:
            duration_sec, rms_db = wav_stats
            if duration_sec < _MIN_AUDIO_DURATION_SEC:
                logger.warning(
                    "[STT] Bản ghi âm quá ngắn (%.2fs < %.2fs): %s",
                    duration_sec,
                    _MIN_AUDIO_DURATION_SEC,
                    audio_path,
                )
                raise ValueError(
                    "Bản ghi âm quá ngắn hoặc không có tiếng nói. "
                    "Vui lòng nói to, rõ ràng hơn và thử lại."
                )
            if rms_db < _MIN_WAV_RMS_DB:
                logger.warning(
                    "[STT] Năng lượng WAV quá thấp (rms=%.1fdB < %.1fdB): %s",
                    rms_db,
                    _MIN_WAV_RMS_DB,
                    audio_path,
                )
                raise ValueError(
                    "Micro không thu được âm thanh (bị tắt tiếng hoặc quá nhỏ). "
                    "Vui lòng kiểm tra lại micro trong Cài đặt và nói to rõ ràng hơn."
                )

        vol = _detect_audio_volume(audio_path)
        if vol:
            max_v = vol.get("max_volume", 0.0)
            mean_v = vol.get("mean_volume", 0.0)
            if max_v < -36.0 or mean_v < -65.0:
                logger.warning(
                    "[STT] Âm thanh quá nhỏ / không có tiếng nói: max_volume=%.1fdB, mean_volume=%.1fdB",
                    max_v,
                    mean_v,
                )
                raise ValueError(
                    "Micro không thu được âm thanh (bị tắt tiếng hoặc quá nhỏ). "
                    "Vui lòng kiểm tra lại micro trong Cài đặt và nói to rõ ràng hơn."
                )

        try:
            segments, _ = self.model.transcribe(
                audio_path,
                language="vi",
                vad_filter=True,
                vad_parameters={
                    "min_silence_duration_ms": 500,
                    "min_speech_duration_ms": 250,
                    "speech_pad_ms": 200,
                    "threshold": 0.5,
                },
                no_speech_threshold=_NO_SPEECH_THRESHOLD,
                log_prob_threshold=_LOG_PROB_THRESHOLD,
                compression_ratio_threshold=_COMPRESSION_RATIO_THRESHOLD,
                temperature=0.0,
                repetition_penalty=1.1,
                no_repeat_ngram_size=3,
                beam_size=2 if self.device == "cuda" else 1,
                condition_on_previous_text=False,
            )
            transcript = _filter_reliable_segments(segments)
            if not transcript:
                raise ValueError(
                    "Không phát hiện giọng nói trong bản ghi âm. "
                    "Vui lòng nói to, rõ ràng hơn và thử lại."
                )
            return transcript
        except RuntimeError as exc:
            if self.device == "cuda":
                logger.warning(
                    "[STT] Lỗi GPU trong lúc transcribe: %s. Fallback sang CPU...",
                    exc,
                )
                self.device = "cpu"
                self.model = WhisperModel(
                    self.model_id, device="cpu", compute_type="int8", cpu_threads=0
                )
                return self._transcribe_path(audio_path)
            raise


# --- Singleton & Lazy Loading ---
_instance: STTService | None = None
_lock = threading.Lock()


def get_stt_service() -> STTService:
    """Trả về Singleton STTService instance."""
    global _instance
    if _instance is None:
        with _lock:
            if _instance is None:
                _instance = STTService()
    return _instance


class _LazySTTService:
    def transcribe(self, audio_path: str) -> str:
        return get_stt_service().transcribe(audio_path)

    @property
    def device(self) -> str:
        return get_stt_service().device


stt_service = _LazySTTService()
