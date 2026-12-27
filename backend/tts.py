"""Offline macOS Chinese TTS synthesizer backed by /usr/bin/say.

Zero-dependency Python 3.9+ stdlib module.
Authoritative specification: docs/CONTRACT.md Section 1.3
"""

from __future__ import annotations

import asyncio
import os
import re
import subprocess
import tempfile
from collections import OrderedDict
from typing import Any, Dict, List, Optional, Tuple

SAY_BIN = "/usr/bin/say"
DEFAULT_VOICE = "Tingting"
DEFAULT_RATE = 185
MIN_RATE = 120
MAX_RATE = 260
MAX_TEXT_LENGTH = 240
CACHE_MAX_ENTRIES = 128

_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
_VOICE_LINE_RE = re.compile(r"^(.+?)\s+(zh_[A-Za-z]{2})\s+#")


class TTSError(Exception):
    """Error raised when TTS input is invalid or synthesis fails."""

    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


def _parse_zh_voices(raw_output: str) -> Tuple[List[str], List[str]]:
    """Parse `say -v '?'` output into (all_zh_voices, zh_cn_voices)."""
    all_voices: List[str] = []
    zh_cn_voices: List[str] = []
    seen = set()

    for line in raw_output.splitlines():
        match = _VOICE_LINE_RE.match(line.strip())
        if not match:
            continue
        raw_name = match.group(1).strip()
        locale = match.group(2)

        # Normalize macOS duplicate label e.g. "Tingting (中文（中国大陆）)" -> "Tingting"
        # while keeping distinct localized variants like "Eddy (中文（中国大陆）)".
        short_name = raw_name.split(" (", 1)[0].strip()
        voice_name = short_name if short_name in {"Tingting", "Meijia", "Sinji"} else raw_name

        if voice_name in seen:
            continue
        seen.add(voice_name)
        all_voices.append(voice_name)
        if locale.lower() == "zh_cn":
            zh_cn_voices.append(voice_name)

    return all_voices, zh_cn_voices


def sanitize_text(text: str) -> str:
    """Strip control characters, collapse whitespace, and enforce length cap."""
    if not isinstance(text, str):
        raise TTSError(400, "invalid_text", "text 参数必须为字符串")
    cleaned = _CTRL_RE.sub("", text).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    if not cleaned:
        raise TTSError(400, "empty_text", "text 参数不能为空")
    if len(cleaned) > MAX_TEXT_LENGTH:
        cleaned = cleaned[:MAX_TEXT_LENGTH]
    return cleaned


def clamp_rate(rate: Any) -> int:
    """Parse and clamp speech rate to 120..260 (default 185)."""
    if rate is None or rate == "":
        return DEFAULT_RATE
    try:
        value = int(rate)
    except (TypeError, ValueError) as exc:
        raise TTSError(400, "invalid_rate", "rate 参数必须为整数") from exc
    return max(MIN_RATE, min(MAX_RATE, value))


class MacOSTTS:
    """Async offline Chinese TTS service with in-memory LRU WAV caching."""

    def __init__(
        self,
        say_bin: str = SAY_BIN,
        cache_max_entries: int = CACHE_MAX_ENTRIES,
        discover: bool = True,
    ) -> None:
        self.say_bin = say_bin
        self.cache_max_entries = max(1, cache_max_entries)
        self.available = False
        self.voices: List[str] = []
        self.default_voice: Optional[str] = None
        self._voice_set: set = set()
        self._cache: "OrderedDict[Tuple[str, str, int], bytes]" = OrderedDict()
        self._synth_semaphore = asyncio.Semaphore(2)

        if discover:
            self.refresh_voices()

    def refresh_voices(self) -> None:
        """Discover installed zh_* voices from macOS `/usr/bin/say`."""
        if not (os.path.isfile(self.say_bin) and os.access(self.say_bin, os.X_OK)):
            self.available = False
            self.voices = []
            self.default_voice = None
            self._voice_set = set()
            return

        self.available = True
        try:
            proc = subprocess.run(
                [self.say_bin, "-v", "?"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=5,
                check=False,
            )
            all_zh, zh_cn = _parse_zh_voices(proc.stdout or "")
        except (OSError, subprocess.SubprocessError):
            all_zh, zh_cn = [], []

        self.voices = all_zh
        self._voice_set = set(all_zh)

        if DEFAULT_VOICE in self._voice_set:
            self.default_voice = DEFAULT_VOICE
        elif zh_cn:
            self.default_voice = zh_cn[0]
        elif all_zh:
            self.default_voice = all_zh[0]
        else:
            self.default_voice = None

        # Ensure default voice appears first for cleaner UI display
        if self.default_voice and self.default_voice in self.voices:
            self.voices.remove(self.default_voice)
            self.voices.insert(0, self.default_voice)

    def status(self) -> Dict[str, Any]:
        """Return TTS status matching CONTRACT.md Section 6.1."""
        return {
            "available": self.available,
            "engine": "macos_say" if self.available else "unavailable",
            "voice": self.default_voice or "",
            "voices": list(self.voices),
        }

    def resolve_voice(self, requested_voice: Optional[str]) -> Optional[str]:
        """Validate requested voice against allowlist; fall back to default."""
        if requested_voice is None or not str(requested_voice).strip():
            return self.default_voice
        candidate = _CTRL_RE.sub("", str(requested_voice)).strip()
        if candidate in self._voice_set:
            return candidate
        raise TTSError(400, "invalid_voice", f"不支持的语音: {candidate}")

    def _cache_get(self, key: Tuple[str, str, int]) -> Optional[bytes]:
        data = self._cache.get(key)
        if data is not None:
            self._cache.move_to_end(key)
        return data

    def _cache_put(self, key: Tuple[str, str, int], data: bytes) -> None:
        self._cache[key] = data
        self._cache.move_to_end(key)
        while len(self._cache) > self.cache_max_entries:
            self._cache.popitem(last=False)

    async def synthesize(
        self,
        text: str,
        voice: Optional[str] = None,
        rate: Any = None,
    ) -> bytes:
        """Synthesize text into LEI16@22050 WAV bytes."""
        if not self.available:
            raise TTSError(503, "tts_unavailable", "当前环境不支持服务端 macOS say 语音合成")

        cleaned_text = sanitize_text(text)
        clamped_rate = clamp_rate(rate)
        selected_voice = self.resolve_voice(voice)
        cache_key = (selected_voice or "", cleaned_text, clamped_rate)

        cached = self._cache_get(cache_key)
        if cached is not None:
            return cached

        async with self._synth_semaphore:
            # Re-check cache after acquiring semaphore
            cached = self._cache_get(cache_key)
            if cached is not None:
                return cached

            fd, tmp_path = tempfile.mkstemp(prefix="werewolf_tts_", suffix=".wav")
            os.close(fd)
            try:
                cmd: List[str] = [self.say_bin]
                if selected_voice:
                    cmd.extend(["-v", selected_voice])
                cmd.extend([
                    "-r", str(clamped_rate),
                    "-o", tmp_path,
                    "--data-format=LEI16@22050",
                    "--",
                    cleaned_text,
                ])
                proc = await asyncio.create_subprocess_exec(
                    *cmd,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
                try:
                    _, stderr = await asyncio.wait_for(proc.communicate(), timeout=15.0)
                except asyncio.TimeoutError as exc:
                    try:
                        proc.kill()
                        await proc.wait()
                    except ProcessLookupError:
                        pass
                    raise TTSError(504, "tts_timeout", "语音合成超时") from exc

                if proc.returncode != 0:
                    detail = (stderr or b"").decode("utf-8", errors="replace").strip()
                    raise TTSError(
                        500,
                        "tts_failed",
                        f"语音合成失败: {detail or f'exit {proc.returncode}'}",
                    )

                with open(tmp_path, "rb") as fh:
                    wav_bytes = fh.read()
                if not wav_bytes:
                    raise TTSError(500, "tts_empty", "语音合成输出为空")

                self._cache_put(cache_key, wav_bytes)
                return wav_bytes
            except OSError as exc:
                raise TTSError(500, "tts_io_error", f"语音合成执行错误: {exc}") from exc
            finally:
                try:
                    if os.path.exists(tmp_path):
                        os.unlink(tmp_path)
                except OSError:
                    pass
