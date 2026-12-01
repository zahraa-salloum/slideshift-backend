"""The voice of a chapter video (video.py): one speak() for every voice.

  edge     Microsoft Edge's online voices through the edge-tts package, the free voice Papermorph
           uses. It gives a timing for every word. The narration text is sent to Microsoft.
  windows  the voice built into Windows (System.Speech), through PowerShell. Offline, for a lab
           machine. The synthesizer reports word starts on its audio clock.
  mock     silent audio with evenly spaced words. For tests.

A finished clip is cached by voice and text (data/tts), as Papermorph does, so a chapter made
again only speaks the beats that changed. The text spoken is narration that passed the checks
(checks/narration.py). It reaches PowerShell through a file, never the command line.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import subprocess
import tempfile
import time
import wave
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from . import config

# Use the English editions of the natural voices so a math clip cannot switch languages.
VOICES = ("edge", "edge_ava", "edge_emma", "edge_brian", "windows", "mock")
# The natural voices: Edge's multilingual Ava and Emma, which also give a timing for each word. Andrew and Brian sounded
# robotic (Razan, 1 December 2026); an older project that chose them is spoken by Ava or Emma.
EDGE_VOICES = {"edge": "en-US-AvaMultilingualNeural", "edge_ava": "en-US-AvaMultilingualNeural",
               "edge_emma": "en-US-EmmaMultilingualNeural", "edge_brian": "en-US-EmmaMultilingualNeural"}
RETRY_WAITS = (2, 5, 10, None)     # seconds between tries of an Edge voice; None: the last try
MOCK_SECONDS_PER_WORD = 0.38       # about 160 words a minute, a calm lecture pace
MOCK_RATE = 8000
WORD = re.compile(r"\S+")


class VoiceError(RuntimeError):
    """The voice could not be made. The message is shown to the lecturer."""


@dataclass
class Speech:
    audio: bytes
    extension: str                                   # "wav" or "mp3"
    duration: float                                  # seconds
    words: list[tuple[str, float, float]] = field(default_factory=list)   # (word, start, end)
    estimated_timing: bool = False


def silent_wav(seconds: float, rate: int = MOCK_RATE) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(b"\x00\x00" * int(seconds * rate))
    return buffer.getvalue()


def wav_seconds(data: bytes) -> float:
    with wave.open(io.BytesIO(data), "rb") as audio:
        return audio.getnframes() / float(audio.getframerate() or 1)


def spread(text: str, duration: float, lead: float = 0.0) -> list[tuple[str, float, float]]:
    """Word timings when the voice gives none: each word gets time in proportion to its length."""
    words = WORD.findall(text)
    if not words:
        return []
    weights = [len(word) + 2 for word in words]          # the +2 stands for the pause between words
    unit = max(duration - lead, 0.0) / sum(weights)
    timings, at = [], lead
    for word, weight in zip(words, weights):
        timings.append((word, round(at, 3), round(at + weight * unit, 3)))
        at += weight * unit
    return timings


def _mock(text: str) -> Speech:
    count = max(1, len(WORD.findall(text)))
    duration = round(count * MOCK_SECONDS_PER_WORD + 0.4, 3)
    return Speech(silent_wav(duration), "wav", duration, spread(text, duration - 0.2, 0.2), estimated_timing=True)


_WINDOWS_SCRIPT = r"""
param([string]$In, [string]$Out)
Add-Type -AssemblyName System.Speech
$ErrorActionPreference = 'Stop'
$source = @'
using System;
using System.Globalization;
using System.Speech.Synthesis;

public static class SlideShiftVoice {
    public static void Speak(string text, string path) {
        using (var voice = new SpeechSynthesizer()) {
            voice.SpeakProgress += (sender, e) => Console.WriteLine(
                "{0} {1} {2}", e.CharacterPosition, e.CharacterCount,
                e.AudioPosition.TotalSeconds.ToString("R", CultureInfo.InvariantCulture));
            // SAPI word positions returned by System.Speech use a 16 kHz timebase.
            var format = new System.Speech.AudioFormat.SpeechAudioFormatInfo(16000,
                System.Speech.AudioFormat.AudioBitsPerSample.Sixteen,
                System.Speech.AudioFormat.AudioChannel.Mono);
            voice.SetOutputToWaveFile(path, format);
            voice.Speak(text);
        }
    }
}
'@
Add-Type -TypeDefinition $source -ReferencedAssemblies ([System.Speech.Synthesis.SpeechSynthesizer].Assembly.Location)
[SlideShiftVoice]::Speak([System.IO.File]::ReadAllText($In, [System.Text.Encoding]::UTF8), $Out)
"""


def _windows(text: str) -> Speech:
    if os.name != "nt":
        raise VoiceError("The Windows voice only works on Windows. Choose another voice.")
    with tempfile.TemporaryDirectory() as folder:
        script, source, target = (os.path.join(folder, name) for name in ("say.ps1", "text.txt", "voice.wav"))
        with open(script, "w", encoding="utf-8") as handle:
            handle.write(_WINDOWS_SCRIPT)
        with open(source, "w", encoding="utf-8") as handle:
            handle.write(text)
        try:
            result = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                            "-File", script, "-In", source, "-Out", target],
                           check=True, capture_output=True, timeout=180)
            with open(target, "rb") as handle:
                audio = handle.read()
        except (OSError, subprocess.SubprocessError) as error:
            raise VoiceError(f"The Windows voice could not speak ({type(error).__name__}).") from error
    duration = wav_seconds(audio)
    markers = [line.split() for line in result.stdout.decode("ascii").splitlines() if line.strip()]
    encoded = text.encode("utf-16-le")  # System.Speech positions index UTF-16 code units.
    starts = [(int(position), int(length), min(float(at), duration)) for position, length, at in markers]
    words = []
    for index, (position, length, at) in enumerate(starts):
        next_position, _, end = starts[index + 1] if index + 1 < len(starts) else (len(encoded) // 2, 0, duration)
        word = encoded[2 * position : 2 * max(position + length, next_position)].decode("utf-16-le").strip()
        if word and end > at:
            words.append((word, round(at, 3), round(end, 3)))
    return Speech(audio, "wav", duration, words or spread(text, duration), estimated_timing=not words)


def _edge(text: str, voice: str) -> Speech:
    try:
        import edge_tts
    except ImportError:
        raise VoiceError("The Edge voice needs the edge-tts package on the worker.") from None
    import asyncio

    async def collect() -> tuple[bytes, list[tuple[str, float, float]]]:
        try:
            talk = edge_tts.Communicate(text, voice, boundary="WordBoundary")
        except TypeError:                                   # versions before 7 always send word timings
            talk = edge_tts.Communicate(text, voice)
        audio, words = bytearray(), []
        async for chunk in talk.stream():
            if chunk["type"] == "audio":
                audio += chunk["data"]
            elif chunk["type"] == "WordBoundary":
                start = chunk["offset"] / 1e7                # 100 nanosecond units
                words.append((chunk["text"], round(start, 3), round(start + chunk["duration"] / 1e7, 3)))
        return bytes(audio), words

    def collect_sync() -> tuple[bytes, list[tuple[str, float, float]]]:
        return asyncio.run(collect())

    try:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            audio, words = collect_sync()
        else:
            # Playwright's sync browser owns an event loop on this thread.
            with ThreadPoolExecutor(max_workers=1) as executor:
                audio, words = executor.submit(collect_sync).result()
    except Exception as error:  # noqa: BLE001 - no network, a refused request, a changed service
        raise VoiceError(f"The Edge voice could not be reached ({type(error).__name__}).") from error
    if not audio:
        raise VoiceError("The Edge voice sent no audio.")
    # Edge sends a constant bitrate MP3 stream without tags (48 kbps).
    duration = len(audio) * 8 / 48_000
    words = [(word, start, min(end, duration)) for word, start, end in words if start < duration]
    return Speech(audio, "mp3", round(duration, 3), words or spread(text, duration), estimated_timing=not words)


def _cache_paths(text: str, voice: str):
    profile = EDGE_VOICES.get(voice, voice)
    key = hashlib.sha1(f"word-timing-v3\n{profile}\n{text}".encode("utf-8")).hexdigest()
    folder = config.DATA_DIR / "tts"
    return folder, folder / f"{key}.json"


def fallback_voice(voice: str) -> str | None:
    """The voice a chapter uses when `voice` can not be reached: another natural Edge voice, never the Windows
    voice. Its robotic sound made a probability video unusable when Edge sent no audio (run d1cb809b6390, Razan,
    29 November 2026). None when there is no other natural voice."""
    if voice in EDGE_VOICES:
        return next(other for other in ("edge_ava", "edge_emma") if EDGE_VOICES[other] != EDGE_VOICES[voice])
    return None


def speak(text: str, voice: str) -> Speech:
    """The narration of one beat as audio, with a timing for each word. Raises VoiceError."""
    text = " ".join(str(text).split())
    if not text:
        raise VoiceError("There is nothing to say.")
    if voice not in VOICES:
        raise VoiceError(f"Unknown voice {voice!r}. Choose one of {', '.join(VOICES)}.")
    if voice == "mock":
        return _mock(text)
    folder, index = _cache_paths(text, voice)
    if index.exists():
        try:
            meta = json.loads(index.read_text(encoding="utf-8"))
            audio = (folder / meta["file"]).read_bytes()
            words = [tuple(w) for w in meta["words"]]
            return Speech(audio, meta["extension"], meta["duration"], words,
                          estimated_timing=meta.get("estimated_timing", words == spread(text, meta["duration"])))
        except (OSError, ValueError, KeyError):
            pass                                             # a broken cache entry is simply made again
    if voice == "windows":
        speech = _windows(text)
    else:
        speech = None
        for wait in RETRY_WAITS:                          # a short network drop or a busy Edge server (row R41)
            try:
                speech = _edge(text, EDGE_VOICES[voice])
                break
            except VoiceError:
                if wait is None:
                    raise
                time.sleep(wait)
    try:
        folder.mkdir(parents=True, exist_ok=True)
        name = index.stem + "." + speech.extension
        (folder / name).write_bytes(speech.audio)
        index.write_text(json.dumps({"file": name, "extension": speech.extension, "duration": speech.duration,
                                     "words": speech.words, "estimated_timing": speech.estimated_timing}),
                         encoding="utf-8")
    except OSError:
        pass                                                 # no cache is slower, not wrong
    return speech
