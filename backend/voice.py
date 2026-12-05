import os
import shutil
import subprocess
import sys
import tempfile

import envfile  # noqa: F401  — picks up ARIA_WHISPER_PYTHON from the repo-root .env

TRANSCRIBE_SCRIPT = """
import sys
from faster_whisper import WhisperModel

audio_path = sys.argv[1]
model_name = sys.argv[2] if len(sys.argv) > 2 else "base"
model = WhisperModel(model_name, device="cpu", compute_type="int8")
segments, info = model.transcribe(audio_path, beam_size=5)
text = " ".join([segment.text for segment in segments]).strip()
print(text)
"""


def whisper_python() -> str:
    """Interpreter that has faster-whisper installed.

    ARIA_WHISPER_PYTHON overrides this. Otherwise use the current interpreter,
    then python3 on PATH. There is no machine-specific default path.
    """
    configured = os.environ.get("ARIA_WHISPER_PYTHON", "").strip()
    if configured:
        return configured
    return sys.executable or shutil.which("python3") or "python3"


def whisper_model() -> str:
    return os.environ.get("ARIA_WHISPER_MODEL", "").strip() or "base"


def transcribe_audio_file(audio_bytes: bytes, ext: str = "webm") -> str:
    """
    Saves audio bytes to a temp file and runs faster-whisper locally.
    Returns transcribed text, or an empty string when transcription is unavailable.
    """
    with tempfile.NamedTemporaryFile(suffix=f".{ext}", delete=False) as f:
        f.write(audio_bytes)
        temp_audio_path = f.name

    try:
        res = subprocess.run(
            [whisper_python(), "-c", TRANSCRIBE_SCRIPT, temp_audio_path, whisper_model()],
            capture_output=True,
            text=True,
            timeout=30,
        )
        if res.returncode == 0:
            return res.stdout.strip()
        print(f"Transcription error: {res.stderr}")
        return ""
    except Exception as e:
        print(f"Voice transcription exception: {e}")
        return ""
    finally:
        if os.path.exists(temp_audio_path):
            os.remove(temp_audio_path)
