"""
voice.py — Speech-to-text for the AI Planner's Voice Message feature.

Uses SpeechRecognition with Google's free public Web Speech endpoint.
No API key required.

Audio format produced by the patched recorder:
  - 16 kHz sample rate (forced in browser bundle)
  - Mono (1 channel, forced in browser bundle)
  - 16-bit PCM WAV
  - Max 30 seconds (hard-capped in browser bundle)
  → worst-case WAV: 30 s × 32 KB/s = ~960 KB → ~3.7 MB JSON → well under 25 MB
"""

import io
import wave
import speech_recognition as sr

# Reject anything over 5 MB on the Python side as a safety net.
# After the bundle fix, 10 s speech ≈ 320 KB WAV ≈ 1.2 MB JSON → never hits this.
MAX_BYTES = 5 * 1024 * 1024  # 5 MB


def wav_info(wav_bytes: bytes) -> dict:
    """Return basic WAV metadata without raising. Used for the debug panel."""
    try:
        with wave.open(io.BytesIO(wav_bytes)) as w:
            return {
                "channels": w.getnchannels(),
                "sample_rate": w.getframerate(),
                "frames": w.getnframes(),
                "duration_s": round(w.getnframes() / w.getframerate(), 1),
                "sample_width": w.getsampwidth(),
            }
    except Exception:
        return {}


class TranscriptionResult:
    """Simple wrapper: (text, error). Exactly one field is set."""

    def __init__(self, text: str = "", error: str = ""):
        self.text = text
        self.error = error
        self.success = bool(text) and not error


def transcribe_wav_bytes(wav_bytes: bytes) -> TranscriptionResult:
    """
    Transcribe in-memory WAV bytes to text.
    Returns a TranscriptionResult — never raises.
    """
    if not wav_bytes or len(wav_bytes) < 1000:
        return TranscriptionResult(
            error="The recording came back empty (< 1 KB). "
                  "The recorder may have stopped before capturing speech. "
                  "Click the mic icon, wait half a second, then speak — "
                  "or use the text input below."
        )

    if len(wav_bytes) > MAX_BYTES:
        mb = len(wav_bytes) / 1024 / 1024
        return TranscriptionResult(
            error=f"Recording is too large ({mb:.1f} MB). "
                  "Please keep recordings under 30 seconds. "
                  "The WebSocket limit is 25 MB — the recording was rejected "
                  "by the browser before it reached Python."
        )

    try:
        recognizer = sr.Recognizer()
        with sr.AudioFile(io.BytesIO(wav_bytes)) as source:
            audio_data = recognizer.record(source)
    except Exception as e:
        return TranscriptionResult(
            error=f"Could not decode the recording ({e}). "
                  "Try again or use the text input below."
        )

    try:
        text = recognizer.recognize_google(audio_data)
        if text and text.strip():
            return TranscriptionResult(text=text.strip())
        return TranscriptionResult(
            error="No speech was detected. Speak a little louder "
                  "or closer to the microphone and try again."
        )
    except sr.UnknownValueError:
        return TranscriptionResult(
            error="Speech could not be understood. "
                  "Speak clearly in a quiet environment, or use the text input."
        )
    except sr.RequestError as e:
        return TranscriptionResult(
            error=f"Speech recognition service unreachable ({e}). "
                  "Check your internet connection, or use the text input."
        )
    except Exception as e:
        return TranscriptionResult(
            error=f"Transcription error: {e}. The text input still works."
        )
