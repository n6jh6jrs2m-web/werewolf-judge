"""Unified Chinese Judge TTS synthesizer with Neural edge-tts & macOS say fallback.

Priority:
1. `edge-tts` (studio-grade Microsoft Edge Neural Chinese voices, MP3 `audio/mpeg`)
2. `/usr/bin/say` (offline macOS fallback, LEI16@22050 WAV `audio/wav`)
3. Unavailable (`503`, frontend falls back to browser speechSynthesis)

Zero mandatory dependencies (edge-tts is imported opportunistically).
Authoritative specification: docs/CONTRACT.md Section 1.3 + cloud upgrade #36
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import re
import subprocess
import tempfile
from collections import OrderedDict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    import edge_tts  # type: ignore[import-not-found]
except ImportError:
    edge_tts = None  # type: ignore[assignment]

SAY_BIN = "/usr/bin/say"
DEFAULT_MACOS_VOICE = "Tingting"
DEFAULT_EDGE_PERSONA = "yunjian"
DEFAULT_RATE = 185
MIN_RATE = 120
MAX_RATE = 260
MAX_TEXT_LENGTH = 240
CACHE_MAX_ENTRIES = 256
DISK_CACHE_DIR = Path(tempfile.gettempdir()) / "moonveil_tts_cache"

VOICE_PERSONAS: Dict[str, Dict[str, str]] = {
    "yunjian": {
        "id": "yunjian",
        "label": "暗夜低沉男声 · 云健",
        "voice": "zh-CN-YunjianNeural",
        "rate": "-8%",
        "pitch": "-6Hz",
        "style": "沉稳悬疑，适合暗夜面杀",
    },
    "yunxi": {
        "id": "yunxi",
        "label": "磁性叙事男声 · 云希",
        "voice": "zh-CN-YunxiNeural",
        "rate": "-6%",
        "pitch": "-3Hz",
        "style": "磁性叙事，节奏清晰",
    },
    "xiaoxiao": {
        "id": "xiaoxiao",
        "label": "冷艳女法官 · 晓晓",
        "voice": "zh-CN-XiaoxiaoNeural",
        "rate": "-5%",
        "pitch": "-2Hz",
        "style": "清冷神秘，吐字干脆",
    },
    "yunyang": {
        "id": "yunyang",
        "label": "专业播音腔 · 云扬",
        "voice": "zh-CN-YunyangNeural",
        "rate": "-4%",
        "pitch": "-3Hz",
        "style": "沉稳大气，清晰响亮",
    },
}

_NEURAL_VOICE_TO_PERSONA: Dict[str, Dict[str, str]] = {
    persona["voice"]: persona for persona in VOICE_PERSONAS.values()
}

PREWARM_PHRASES: List[str] = [
    "夜幕降临，天黑请闭眼……",
    "守卫请睁眼，请选择今晚你要守护的玩家。",
    "守卫请闭眼。",
    "狼人请睁眼，确认你的同伴，并统一今晚的袭击目标。",
    "狼人请闭眼。",
    "女巫请睁眼，请确认今晚的行动。",
    "女巫请闭眼。",
    "预言家请睁眼，请选择你要查验的玩家。",
    "预言家请闭眼。",
    "天亮了，请睁眼。昨晚……是平安夜。",
]

_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
_VOICE_LINE_RE = re.compile(r"^(.+?)\s+(zh_[A-Za-z]{2})\s+#")
_NEURAL_NAME_RE = re.compile(r"^zh-(CN|TW|HK)-[A-Za-z0-9]+Neural$")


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


def _edge_rate_from_persona(base_rate_str: str, requested_rate: Any) -> str:
    """Map numeric rate 120..260 to a percentage offset around persona base rate."""
    if requested_rate is None or requested_rate == "":
        return base_rate_str
    numeric = clamp_rate(requested_rate)
    try:
        base_pct = int(base_rate_str.strip().rstrip("%"))
    except ValueError:
        base_pct = 0
    # 185 -> base_pct, 120 -> base_pct - 27, 260 -> base_pct + 27, clamped to -35..+35
    delta = round((numeric - DEFAULT_RATE) / 75.0 * 27.0)
    pct = max(-35, min(35, base_pct + delta))
    return f"{pct:+d}%"


class JudgeTTS:
    """Async Chinese judge TTS service with edge-tts, macOS say fallback, and LRU+disk cache."""

    def __init__(
        self,
        say_bin: str = SAY_BIN,
        cache_max_entries: int = CACHE_MAX_ENTRIES,
        discover: bool = True,
        prefer_edge: bool = True,
        disk_cache_dir: Optional[Path] = DISK_CACHE_DIR,
    ) -> None:
        self.say_bin = say_bin
        self.cache_max_entries = max(1, cache_max_entries)
        self.prefer_edge = prefer_edge
        self.disk_cache_dir = Path(disk_cache_dir) if disk_cache_dir is not None else None

        self.available = False
        self.engine = "unavailable"
        self.voices: List[str] = []
        self.default_voice: Optional[str] = None
        self.personas: List[Dict[str, str]] = []
        self._voice_set: set = set()
        self._cache: "OrderedDict[Tuple[str, str, str, str], Tuple[bytes, str]]" = OrderedDict()
        self._synth_semaphore = asyncio.Semaphore(2)

        if discover:
            self.refresh_voices()

    def refresh_voices(self) -> None:
        """Select highest-priority available TTS engine and discover voices."""
        if self.prefer_edge and edge_tts is not None:
            self.available = True
            self.engine = "edge_tts"
            self.personas = [dict(p) for p in VOICE_PERSONAS.values()]
            self.voices = list(VOICE_PERSONAS.keys())
            self.default_voice = DEFAULT_EDGE_PERSONA
            self._voice_set = set(self.voices) | set(_NEURAL_VOICE_TO_PERSONA.keys())
            return

        if not (os.path.isfile(self.say_bin) and os.access(self.say_bin, os.X_OK)):
            self.available = False
            self.engine = "unavailable"
            self.personas = []
            self.voices = []
            self.default_voice = None
            self._voice_set = set()
            return

        self.available = True
        self.engine = "macos_say"
        self.personas = []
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

        if DEFAULT_MACOS_VOICE in self._voice_set:
            self.default_voice = DEFAULT_MACOS_VOICE
        elif zh_cn:
            self.default_voice = zh_cn[0]
        elif all_zh:
            self.default_voice = all_zh[0]
        else:
            self.default_voice = None

        if self.default_voice and self.default_voice in self.voices:
            self.voices.remove(self.default_voice)
            self.voices.insert(0, self.default_voice)

    def status(self) -> Dict[str, Any]:
        """Return TTS status matching CONTRACT.md Section 6.1 + personas."""
        return {
            "available": self.available,
            "engine": self.engine,
            "voice": self.default_voice or "",
            "voices": list(self.voices),
            "personas": [dict(p) for p in self.personas],
        }

    def resolve_voice(self, requested_voice: Optional[str]) -> Optional[str]:
        """Validate requested voice/persona against allowlist; default if omitted."""
        if requested_voice is None or not str(requested_voice).strip():
            return self.default_voice
        candidate = _CTRL_RE.sub("", str(requested_voice)).strip()
        if self.engine == "edge_tts":
            if candidate in VOICE_PERSONAS or candidate in _NEURAL_VOICE_TO_PERSONA:
                return candidate
            if _NEURAL_NAME_RE.match(candidate):
                return candidate
            raise TTSError(400, "invalid_voice", f"不支持的语音: {candidate}")
        if candidate in self._voice_set:
            return candidate
        raise TTSError(400, "invalid_voice", f"不支持的语音: {candidate}")

    def _resolve_edge_params(
        self,
        requested_voice: Optional[str],
        requested_rate: Any,
    ) -> Tuple[str, str, str]:
        """Return (neural_voice_name, edge_rate_str, edge_pitch_str)."""
        selected = self.resolve_voice(requested_voice) or DEFAULT_EDGE_PERSONA
        persona = VOICE_PERSONAS.get(selected) or _NEURAL_VOICE_TO_PERSONA.get(selected)
        if persona is not None:
            neural_voice = persona["voice"]
            base_rate = persona["rate"]
            pitch = persona["pitch"]
        else:
            neural_voice = selected
            base_rate = "-5%"
            pitch = "+0Hz"
        rate_str = _edge_rate_from_persona(base_rate, requested_rate)
        return neural_voice, rate_str, pitch

    def _cache_get(self, key: Tuple[str, str, str, str]) -> Optional[Tuple[bytes, str]]:
        entry = self._cache.get(key)
        if entry is not None:
            self._cache.move_to_end(key)
        return entry

    def _cache_put(self, key: Tuple[str, str, str, str], data: bytes, content_type: str) -> None:
        self._cache[key] = (data, content_type)
        self._cache.move_to_end(key)
        while len(self._cache) > self.cache_max_entries:
            self._cache.popitem(last=False)

    def _disk_cache_path(self, key: Tuple[str, str, str, str], ext: str) -> Optional[Path]:
        if self.disk_cache_dir is None:
            return None
        digest = hashlib.sha256("\x1f".join(key).encode("utf-8")).hexdigest()
        return self.disk_cache_dir / f"{digest}.{ext}"

    def _disk_cache_read(self, key: Tuple[str, str, str, str], ext: str) -> Optional[bytes]:
        path = self._disk_cache_path(key, ext)
        if path is None or not path.is_file():
            return None
        try:
            data = path.read_bytes()
            return data if data else None
        except OSError:
            return None

    def _disk_cache_write(self, key: Tuple[str, str, str, str], ext: str, data: bytes) -> None:
        path = self._disk_cache_path(key, ext)
        if path is None or self.disk_cache_dir is None:
            return
        try:
            self.disk_cache_dir.mkdir(parents=True, exist_ok=True)
            fd, tmp_path = tempfile.mkstemp(prefix="tts_d_", suffix=f".{ext}", dir=str(self.disk_cache_dir))
            try:
                with os.fdopen(fd, "wb") as fh:
                    fh.write(data)
                os.replace(tmp_path, str(path))
            except Exception:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
        except OSError:
            pass

    async def synthesize_with_type(
        self,
        text: str,
        voice: Optional[str] = None,
        rate: Any = None,
    ) -> Tuple[bytes, str]:
        """Synthesize text and return `(audio_bytes, mime_type)`."""
        if not self.available:
            raise TTSError(503, "tts_unavailable", "当前环境不支持服务端语音合成")

        cleaned_text = sanitize_text(text)

        if self.engine == "edge_tts":
            return await self._synthesize_edge(cleaned_text, voice, rate)
        return await self._synthesize_macos(cleaned_text, voice, rate)

    async def synthesize(
        self,
        text: str,
        voice: Optional[str] = None,
        rate: Any = None,
    ) -> bytes:
        """Synthesize text and return raw audio bytes (backwards-compatible)."""
        audio_bytes, _ = await self.synthesize_with_type(text, voice=voice, rate=rate)
        return audio_bytes

    async def _synthesize_edge(
        self,
        cleaned_text: str,
        voice: Optional[str],
        rate: Any,
    ) -> Tuple[bytes, str]:
        neural_voice, rate_str, pitch_str = self._resolve_edge_params(voice, rate)
        content_type = "audio/mpeg"
        cache_key = ("edge_tts", neural_voice, f"{rate_str}|{pitch_str}", cleaned_text)

        cached = self._cache_get(cache_key)
        if cached is not None:
            return cached

        disk_bytes = self._disk_cache_read(cache_key, "mp3")
        if disk_bytes is not None:
            self._cache_put(cache_key, disk_bytes, content_type)
            return disk_bytes, content_type

        async with self._synth_semaphore:
            cached = self._cache_get(cache_key)
            if cached is not None:
                return cached

            try:
                communicator = edge_tts.Communicate(  # type: ignore[union-attr]
                    text=cleaned_text,
                    voice=neural_voice,
                    rate=rate_str,
                    pitch=pitch_str,
                )
                chunks: List[bytes] = []

                async def _collect() -> None:
                    async for chunk in communicator.stream():
                        if chunk.get("type") == "audio":
                            data = chunk.get("data")
                            if data:
                                chunks.append(data)

                await asyncio.wait_for(_collect(), timeout=20.0)
                audio_bytes = b"".join(chunks)
            except asyncio.TimeoutError as exc:
                raise TTSError(504, "tts_timeout", "云端语音合成超时") from exc
            except Exception as exc:
                raise TTSError(502, "tts_failed", f"神经语音合成失败: {exc}") from exc

            if not audio_bytes:
                raise TTSError(500, "tts_empty", "神经语音合成输出为空")

            self._cache_put(cache_key, audio_bytes, content_type)
            self._disk_cache_write(cache_key, "mp3", audio_bytes)
            return audio_bytes, content_type

    async def _synthesize_macos(
        self,
        cleaned_text: str,
        voice: Optional[str],
        rate: Any,
    ) -> Tuple[bytes, str]:
        clamped_rate = clamp_rate(rate)
        selected_voice = self.resolve_voice(voice)
        content_type = "audio/wav"
        cache_key = ("macos_say", selected_voice or "", str(clamped_rate), cleaned_text)

        cached = self._cache_get(cache_key)
        if cached is not None:
            return cached

        async with self._synth_semaphore:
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

                self._cache_put(cache_key, wav_bytes, content_type)
                return wav_bytes, content_type
            except OSError as exc:
                raise TTSError(500, "tts_io_error", f"语音合成执行错误: {exc}") from exc
            finally:
                try:
                    if os.path.exists(tmp_path):
                        os.unlink(tmp_path)
                except OSError:
                    pass

    async def prewarm(
        self,
        phrases: Optional[List[str]] = None,
        voice: Optional[str] = None,
    ) -> int:
        """Warm high-frequency judge phrases in the background; never raises."""
        if not self.available:
            return 0
        items = phrases if phrases is not None else PREWARM_PHRASES
        warmed = 0
        for text in items:
            try:
                await self.synthesize_with_type(text, voice=voice)
                warmed += 1
            except asyncio.CancelledError:
                raise
            except Exception:
                continue
        return warmed


# Backwards-compatible alias
MacOSTTS = JudgeTTS
