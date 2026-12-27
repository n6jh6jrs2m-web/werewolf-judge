"""Zero-dependency asyncio HTTP/1.1 + WebSocket server for Werewolf Judge.

Python 3.9+ stdlib only.
Authoritative specification: docs/CONTRACT.md Sections 1, 6, 7
"""

from __future__ import annotations

import asyncio
import json
import mimetypes
import os
import re
import secrets
import socket
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import parse_qs, unquote, urlparse

from .engine import EngineError, GameEngine
from .models import ROLE_METADATA, RoomState, VoiceCue
from .presets import DEFAULT_PRESET_ID, list_presets
from .tts import JudgeTTS, TTSError
from .voice_script import PREWARM_PHRASES
from .ws import (
    WebSocketClosed,
    WebSocketConnection,
    WebSocketError,
    is_websocket_upgrade,
    perform_handshake,
)

APP_NAME = "werewolf-judge"
APP_VERSION = "1.0.0"

ROOM_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
ROOM_CODE_LENGTH = 4
_SAFE_HOST_RE = re.compile(r"^[A-Za-z0-9.\-:\[\]]+$")
TICK_INTERVAL_SECONDS = 0.25
DEFAULT_ROOM_TTL_SECONDS = 14400.0
MAX_HTTP_HEADER_BYTES = 16 * 1024
MAX_HTTP_BODY_BYTES = 64 * 1024
HTTP_READ_TIMEOUT = 15.0

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_STATIC_DIR = PROJECT_ROOT / "static"

EXTRA_MIME_TYPES: Dict[str, str] = {
    ".html": "text/html; charset=utf-8",
    ".htm": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".mjs": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".webmanifest": "application/manifest+json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".ico": "image/x-icon",
    ".webp": "image/webp",
    ".woff2": "font/woff2",
    ".wav": "audio/wav",
    ".txt": "text/plain; charset=utf-8",
}

HTTP_REASON_PHRASES: Dict[int, str] = {
    200: "OK",
    201: "Created",
    204: "No Content",
    400: "Bad Request",
    403: "Forbidden",
    404: "Not Found",
    405: "Method Not Allowed",
    413: "Payload Too Large",
    426: "Upgrade Required",
    500: "Internal Server Error",
    502: "Bad Gateway",
    503: "Service Unavailable",
    504: "Gateway Timeout",
}

GAME_ACTION_TYPES: Set[str] = {
    "select_seat",
    "update_config",
    "add_bots",
    "clear_bots",
    "start_game",
    "confirm_role",
    "night_action",
    "sheriff_signup",
    "sheriff_withdraw",
    "sheriff_vote",
    "choose_order",
    "end_speech",
    "day_vote",
    "wolf_bomb",
    "trigger_action",
    "host_control",
}


def discover_lan_ipv4() -> List[str]:
    """Best-effort offline LAN IPv4 discovery (prefers private LAN over loopback)."""
    found: List[str] = []
    seen: Set[str] = set()

    def _add(ip: str) -> None:
        if not ip or ip.startswith("127.") or ip.startswith("169.254.") or ip == "0.0.0.0":
            return
        if ip not in seen:
            seen.add(ip)
            found.append(ip)

    # 1. UDP routing table probe (no packets actually sent on the wire)
    for target in (("192.0.2.1", 80), ("10.255.255.255", 1), ("192.168.1.1", 80)):
        sock = None
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.settimeout(0.2)
            sock.connect(target)
            _add(sock.getsockname()[0])
        except OSError:
            pass
        finally:
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass

    # 2. Local hostname resolution fallback
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            addr = info[4][0]
            if isinstance(addr, str):
                _add(addr)
    except OSError:
        pass

    # 3. Prefer RFC1918 private LAN addresses first (192.168.*, 10.*, 172.16-31.*)
    def _sort_key(ip: str) -> Tuple[int, str]:
        if ip.startswith("192.168."):
            return (0, ip)
        if ip.startswith("10."):
            return (1, ip)
        if ip.startswith("172."):
            parts = ip.split(".")
            if len(parts) == 4 and parts[1].isdigit() and 16 <= int(parts[1]) <= 31:
                return (2, ip)
        return (3, ip)

    found.sort(key=_sort_key)
    return found


def guess_mime_type(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in EXTRA_MIME_TYPES:
        return EXTRA_MIME_TYPES[ext]
    guessed, _ = mimetypes.guess_type(str(path))
    return guessed or "application/octet-stream"


def normalize_room_code(raw: Any) -> str:
    if not isinstance(raw, str):
        return ""
    return raw.strip().upper()


@dataclass(eq=False)
class ClientSession:
    conn: WebSocketConnection
    room_code: Optional[str] = None
    mode: Optional[str] = None  # "player" | "display"
    player_id: Optional[str] = None


def _env_public_base_url() -> Optional[str]:
    raw = os.environ.get("PUBLIC_BASE_URL", "").strip().rstrip("/")
    if raw and (raw.startswith("https://") or raw.startswith("http://")):
        return raw
    return None


def _env_room_ttl_seconds() -> float:
    raw = os.environ.get("ROOM_TTL_SECONDS", "").strip()
    if not raw:
        return DEFAULT_ROOM_TTL_SECONDS
    try:
        value = float(raw)
        return max(0.0, value)
    except ValueError:
        return DEFAULT_ROOM_TTL_SECONDS


class WerewolfServer:
    """Self-contained HTTP/1.1 + WebSocket game server orchestrator."""

    def __init__(
        self,
        host: str = "0.0.0.0",
        port: int = 8765,
        static_dir: Optional[Path] = None,
        engine: Optional[GameEngine] = None,
        tts: Optional[JudgeTTS] = None,
        tick_interval: float = TICK_INTERVAL_SECONDS,
        room_ttl_seconds: Optional[float] = None,
        public_base_url: Optional[str] = None,
    ) -> None:
        self.host = host
        self.requested_port = int(port)
        self.port = self.requested_port
        self.static_dir = Path(static_dir or DEFAULT_STATIC_DIR).resolve()
        self.engine = engine or GameEngine()
        self.tts = tts if tts is not None else JudgeTTS()
        self.tick_interval = tick_interval
        self.room_ttl_seconds = (
            _env_room_ttl_seconds()
            if room_ttl_seconds is None
            else max(0.0, float(room_ttl_seconds))
        )
        self._explicit_public_base_url = (
            public_base_url.strip().rstrip("/")
            if public_base_url and public_base_url.strip()
            else None
        )

        self.rooms: Dict[str, RoomState] = {}
        self._room_last_active: Dict[str, float] = {}
        self._player_conns: Dict[str, Dict[str, ClientSession]] = {}
        self._display_conns: Dict[str, List[ClientSession]] = {}
        self._all_clients: Set[ClientSession] = set()

        self._server: Optional[asyncio.AbstractServer] = None
        self._tick_task: Optional[asyncio.Task] = None
        self._prewarm_task: Optional[asyncio.Task] = None
        self._closing = False

    # ------------------------------------------------------------------
    # URLs & Lifecycle
    # ------------------------------------------------------------------

    @property
    def lan_urls(self) -> List[str]:
        public_base = self._explicit_public_base_url or _env_public_base_url()
        if public_base:
            return [public_base]
        if self.host not in ("0.0.0.0", "", "::"):
            return [f"http://{self.host}:{self.port}"]
        ips = discover_lan_ipv4()
        if not ips:
            return [f"http://127.0.0.1:{self.port}"]
        return [f"http://{ip}:{self.port}" for ip in ips]

    @property
    def primary_url(self) -> str:
        return self.lan_urls[0]

    def _resolve_base_url(self, headers: Optional[Dict[str, str]] = None) -> str:
        public_base = self._explicit_public_base_url or _env_public_base_url()
        if public_base:
            return public_base

        if headers:
            fwd_proto_raw = headers.get("x-forwarded-proto", "")
            fwd_proto = fwd_proto_raw.split(",", 1)[0].strip().lower()
            proto = fwd_proto if fwd_proto in ("http", "https") else "http"

            fwd_host_raw = headers.get("x-forwarded-host", "")
            fwd_host = fwd_host_raw.split(",", 1)[0].strip()
            host_header = headers.get("host", "").strip()
            candidate_host = fwd_host or host_header

            if candidate_host and _SAFE_HOST_RE.match(candidate_host):
                is_loopback = candidate_host.startswith(("127.", "localhost", "0.0.0.0"))
                if fwd_host or not is_loopback:
                    return f"{proto}://{candidate_host}"

        return self.primary_url

    def _build_room_urls(
        self,
        room_code: str,
        headers: Optional[Dict[str, str]] = None,
    ) -> Tuple[str, str]:
        base = self._resolve_base_url(headers)
        return f"{base}/?room={room_code}", f"{base}/display?room={room_code}"

    async def start(self) -> None:
        if self._server is not None:
            return
        self._closing = False
        self._server = await asyncio.start_server(
            self._handle_connection,
            host=self.host,
            port=self.requested_port,
            reuse_address=True,
        )
        sockets = self._server.sockets or []
        if sockets:
            self.port = sockets[0].getsockname()[1]
        self._tick_task = asyncio.create_task(self._tick_loop(), name="werewolf-tick")
        if self.tts.engine == "edge_tts" and self.tts.available:
            self._prewarm_task = asyncio.create_task(
                self.tts.prewarm(PREWARM_PHRASES),
                name="werewolf-tts-prewarm",
            )

    async def stop(self) -> None:
        self._closing = True
        for task_attr in ("_prewarm_task", "_tick_task"):
            task = getattr(self, task_attr)
            if task is not None:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
                setattr(self, task_attr, None)

        # Close all active WebSocket clients cleanly
        clients = list(self._all_clients)
        self._all_clients.clear()
        self._player_conns.clear()
        self._display_conns.clear()
        if clients:
            await asyncio.gather(
                *(c.conn.close(1001, "Server shutting down") for c in clients),
                return_exceptions=True,
            )

        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None

    async def serve_forever(self) -> None:
        await self.start()
        assert self._server is not None
        async with self._server:
            await self._server.serve_forever()

    # ------------------------------------------------------------------
    # Room Management
    # ------------------------------------------------------------------

    def generate_room_code(self) -> str:
        for _ in range(1000):
            code = "".join(secrets.choice(ROOM_CODE_ALPHABET) for _ in range(ROOM_CODE_LENGTH))
            if code not in self.rooms:
                return code
        # Extremely unlikely fallback: expand length
        return "".join(secrets.choice(ROOM_CODE_ALPHABET) for _ in range(ROOM_CODE_LENGTH + 2))

    def create_room(
        self,
        *,
        preset_id: str = DEFAULT_PRESET_ID,
        host_name: str = "房主",
        rules: Optional[Dict[str, Any]] = None,
        now: Optional[float] = None,
    ) -> RoomState:
        code = self.generate_room_code()
        room = self.engine.create_room(
            room_code=code,
            preset_id=preset_id,
            host_name=host_name,
            rules=rules,
            now=now,
        )
        self.rooms[code] = room
        self._room_last_active[code] = time.time() if now is None else now
        self._player_conns.setdefault(code, {})
        self._display_conns.setdefault(code, [])
        return room

    def _touch_room(self, room_code: str, now: Optional[float] = None) -> None:
        if room_code in self.rooms:
            self._room_last_active[room_code] = time.time() if now is None else now

    def _room_connection_count(self, room_code: str) -> int:
        players = len(self._player_conns.get(room_code, {}))
        displays = len(self._display_conns.get(room_code, []))
        return players + displays

    def cleanup_expired_rooms(self, now: Optional[float] = None) -> List[str]:
        """Evict rooms with 0 connected clients inactive for >= room_ttl_seconds."""
        if self.room_ttl_seconds <= 0:
            return []
        ts = time.time() if now is None else now
        evicted: List[str] = []
        for code in list(self.rooms.keys()):
            if self._room_connection_count(code) > 0:
                continue
            last_active = self._room_last_active.get(code, 0.0)
            if ts - last_active >= self.room_ttl_seconds:
                self.rooms.pop(code, None)
                self._room_last_active.pop(code, None)
                self._player_conns.pop(code, None)
                self._display_conns.pop(code, None)
                evicted.append(code)
        return evicted

    # ------------------------------------------------------------------
    # Connection Dispatch (HTTP/1.1 + WebSocket)
    # ------------------------------------------------------------------

    async def _handle_connection(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        try:
            request = await self._read_http_request(reader)
            if request is None:
                return
            method, target, headers, body = request
            parsed = urlparse(target)
            path = parsed.path or "/"

            if path == "/ws":
                if not is_websocket_upgrade(headers):
                    await self._send_json_response(
                        writer,
                        426,
                        {"error": "upgrade_required", "message": "需要 WebSocket 协议升级"},
                        extra_headers={"Upgrade": "websocket"},
                    )
                    return
                try:
                    ws = await perform_handshake(reader, writer, headers)
                except (ConnectionError, OSError):
                    return
                await self._handle_ws_session(ws)
                return

            await self._route_http(writer, method, path, parsed.query, headers, body)
        except _HTTPError as exc:
            await self._send_json_response(
                writer,
                exc.status_code,
                {"error": exc.code, "message": exc.message},
            )
        except (ConnectionError, OSError, asyncio.TimeoutError):
            pass
        finally:
            if not writer.is_closing():
                try:
                    writer.close()
                    await writer.wait_closed()
                except (ConnectionError, OSError):
                    pass

    async def _read_http_request(
        self,
        reader: asyncio.StreamReader,
    ) -> Optional[Tuple[str, str, Dict[str, str], bytes]]:
        try:
            raw_headers = await asyncio.wait_for(
                reader.readuntil(b"\r\n\r\n"),
                timeout=HTTP_READ_TIMEOUT,
            )
        except (asyncio.IncompleteReadError, asyncio.TimeoutError):
            return None
        except asyncio.LimitOverrunError as exc:
            raise _HTTPError(413, "headers_too_large", "请求头过大") from exc

        if len(raw_headers) > MAX_HTTP_HEADER_BYTES:
            raise _HTTPError(413, "headers_too_large", "请求头过大")

        header_text = raw_headers[:-4].decode("iso-8859-1", errors="replace")
        lines = header_text.split("\r\n")
        if not lines:
            return None
        request_line = lines[0].split(" ")
        if len(request_line) < 2:
            raise _HTTPError(400, "bad_request", "无效的 HTTP 请求行")
        method = request_line[0].upper()
        target = request_line[1]

        headers: Dict[str, str] = {}
        for line in lines[1:]:
            if ":" not in line:
                continue
            k, v = line.split(":", 1)
            headers[k.strip().lower()] = v.strip()

        body = b""
        content_length_raw = headers.get("content-length")
        if content_length_raw is not None:
            try:
                content_length = int(content_length_raw)
            except ValueError as exc:
                raise _HTTPError(400, "invalid_content_length", "无效的 Content-Length") from exc
            if content_length < 0 or content_length > MAX_HTTP_BODY_BYTES:
                raise _HTTPError(413, "body_too_large", "请求体过大")
            if content_length > 0:
                try:
                    body = await asyncio.wait_for(
                        reader.readexactly(content_length),
                        timeout=HTTP_READ_TIMEOUT,
                    )
                except asyncio.IncompleteReadError as exc:
                    raise _HTTPError(400, "incomplete_body", "请求体不完整") from exc

        return method, target, headers, body

    # ------------------------------------------------------------------
    # HTTP Router & Helpers
    # ------------------------------------------------------------------

    async def _route_http(
        self,
        writer: asyncio.StreamWriter,
        method: str,
        path: str,
        query: str,
        headers: Dict[str, str],
        body: bytes,
    ) -> None:
        head_only = method == "HEAD"

        if method == "OPTIONS":
            await self._send_response(writer, 204, b"", "text/plain", head_only=True)
            return

        if path in ("/", "/display") and method in ("GET", "HEAD"):
            await self._serve_static_file(writer, self.static_dir / "index.html", head_only=head_only)
            return

        if path == "/manifest.webmanifest" and method in ("GET", "HEAD"):
            await self._serve_static_file(
                writer,
                self.static_dir / "manifest.webmanifest",
                head_only=head_only,
                content_type="application/manifest+json; charset=utf-8",
            )
            return

        if path == "/sw.js" and method in ("GET", "HEAD"):
            await self._serve_static_file(
                writer,
                self.static_dir / "sw.js",
                head_only=head_only,
                content_type="application/javascript; charset=utf-8",
                extra_headers={"Service-Worker-Allowed": "/"},
            )
            return

        if path == "/healthz" and method in ("GET", "HEAD"):
            await self._send_json_response(
                writer,
                200,
                {
                    "status": "ok",
                    "version": APP_VERSION,
                    "rooms": len(self.rooms),
                },
                head_only=head_only,
            )
            return

        if path.startswith("/static/") and method in ("GET", "HEAD"):
            rel_raw = unquote(path[len("/static/"):])
            await self._serve_confined_static(writer, rel_raw, head_only=head_only)
            return

        if path == "/favicon.ico" and method in ("GET", "HEAD"):
            await self._send_response(writer, 204, b"", "image/x-icon", head_only=True)
            return

        if path == "/api/info" and method == "GET":
            primary_url = self._resolve_base_url(headers)
            lan_urls = self.lan_urls
            if primary_url not in lan_urls:
                lan_urls = [primary_url] + lan_urls
            payload = {
                "app": APP_NAME,
                "version": APP_VERSION,
                "port": self.port,
                "lan_urls": lan_urls,
                "primary_url": primary_url,
                "tts": self.tts.status(),
                "presets": list_presets(),
                "roles": ROLE_METADATA,
            }
            await self._send_json_response(writer, 200, payload)
            return

        if path == "/api/rooms" and method == "POST":
            await self._handle_create_room(writer, headers, body)
            return

        if path.startswith("/api/rooms/") and method == "GET":
            raw_code = unquote(path[len("/api/rooms/"):]).strip("/")
            if "/" in raw_code:
                raise _HTTPError(404, "not_found", "接口不存在")
            code = normalize_room_code(raw_code)
            room = self.rooms.get(code)
            if room is None:
                raise _HTTPError(404, "room_not_found", f"房间 {code} 不存在")
            summary = self.engine.project_room_summary(room)
            await self._send_json_response(writer, 200, summary)
            return

        if path == "/api/tts" and method == "GET":
            await self._handle_tts_request(writer, query)
            return

        if path.startswith("/api/"):
            raise _HTTPError(404, "not_found", "接口不存在")

        raise _HTTPError(404, "not_found", "页面不存在")

    async def _handle_create_room(
        self,
        writer: asyncio.StreamWriter,
        headers: Dict[str, str],
        body: bytes,
    ) -> None:
        data: Dict[str, Any] = {}
        if body:
            try:
                parsed = json.loads(body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise _HTTPError(400, "invalid_json", "请求 JSON 格式错误") from exc
            if not isinstance(parsed, dict):
                raise _HTTPError(400, "invalid_body", "请求体必须是 JSON 对象")
            data = parsed

        preset_id = data.get("preset_id") or DEFAULT_PRESET_ID
        host_name = data.get("host_name") or "房主"
        rules = data.get("rules")

        if not isinstance(preset_id, str):
            raise _HTTPError(400, "invalid_preset", "preset_id 必须为字符串")
        if not isinstance(host_name, str):
            raise _HTTPError(400, "invalid_host_name", "host_name 必须为字符串")
        if rules is not None and not isinstance(rules, dict):
            raise _HTTPError(400, "invalid_rules", "rules 必须为对象")

        try:
            room = self.create_room(
                preset_id=preset_id,
                host_name=host_name.strip()[:24] or "房主",
                rules=rules,
            )
        except EngineError as exc:
            raise _HTTPError(400, exc.code, exc.message) from exc
        except ValueError as exc:
            raise _HTTPError(400, "invalid_config", str(exc)) from exc

        join_url, display_url = self._build_room_urls(room.room_code, headers)
        await self._send_json_response(
            writer,
            201,
            {
                "room_code": room.room_code,
                "join_url": join_url,
                "display_url": display_url,
                "preset_id": room.preset_id,
                "player_count": room.total_players,
            },
        )

    async def _handle_tts_request(self, writer: asyncio.StreamWriter, query: str) -> None:
        params = parse_qs(query, keep_blank_values=False)
        text = params.get("text", [""])[0]
        voice = params.get("voice", [None])[0]
        rate = params.get("rate", [None])[0]
        try:
            audio_bytes, content_type = await self.tts.synthesize_with_type(
                text=text,
                voice=voice,
                rate=rate,
            )
        except TTSError as exc:
            raise _HTTPError(exc.status_code, exc.code, exc.message) from exc
        await self._send_response(
            writer,
            200,
            audio_bytes,
            content_type,
            extra_headers={"Cache-Control": "public, max-age=86400"},
        )

    async def _serve_confined_static(
        self,
        writer: asyncio.StreamWriter,
        rel_path: str,
        *,
        head_only: bool = False,
    ) -> None:
        if "\x00" in rel_path or rel_path.startswith("/") or "\\" in rel_path:
            raise _HTTPError(403, "forbidden", "非法静态文件路径")
        # Explicitly reject parent traversal segments before resolution
        parts = rel_path.split("/")
        if any(part in ("..", "") for part in parts):
            raise _HTTPError(403, "forbidden", "非法静态文件路径")

        try:
            candidate = (self.static_dir / rel_path).resolve()
            candidate.relative_to(self.static_dir)
        except (ValueError, OSError) as exc:
            raise _HTTPError(403, "forbidden", "禁止访问该路径") from exc

        await self._serve_static_file(writer, candidate, head_only=head_only)

    async def _serve_static_file(
        self,
        writer: asyncio.StreamWriter,
        path: Path,
        *,
        head_only: bool = False,
        content_type: Optional[str] = None,
        extra_headers: Optional[Dict[str, str]] = None,
    ) -> None:
        if not path.is_file():
            raise _HTTPError(404, "not_found", "文件不存在")
        try:
            data = path.read_bytes()
        except OSError as exc:
            raise _HTTPError(500, "read_error", "读取静态文件失败") from exc
        resolved_type = content_type or guess_mime_type(path)
        headers = {"Cache-Control": "no-cache"}
        if extra_headers:
            headers.update(extra_headers)
        await self._send_response(
            writer,
            200,
            data,
            resolved_type,
            head_only=head_only,
            extra_headers=headers,
        )

    async def _send_json_response(
        self,
        writer: asyncio.StreamWriter,
        status_code: int,
        payload: Any,
        *,
        head_only: bool = False,
        extra_headers: Optional[Dict[str, str]] = None,
    ) -> None:
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        await self._send_response(
            writer,
            status_code,
            body,
            "application/json; charset=utf-8",
            head_only=head_only,
            extra_headers=extra_headers,
        )

    async def _send_response(
        self,
        writer: asyncio.StreamWriter,
        status_code: int,
        body: bytes,
        content_type: str,
        *,
        head_only: bool = False,
        extra_headers: Optional[Dict[str, str]] = None,
    ) -> None:
        reason = HTTP_REASON_PHRASES.get(status_code, "OK")
        headers = [
            f"HTTP/1.1 {status_code} {reason}",
            f"Content-Type: {content_type}",
            f"Content-Length: {len(body)}",
            "Connection: close",
            "X-Content-Type-Options: nosniff",
        ]
        if extra_headers:
            for k, v in extra_headers.items():
                headers.append(f"{k}: {v}")
        head_bytes = ("\r\n".join(headers) + "\r\n\r\n").encode("latin-1")
        try:
            writer.write(head_bytes if head_only else head_bytes + body)
            await writer.drain()
        except (ConnectionError, OSError):
            pass

    # ------------------------------------------------------------------
    # WebSocket Handling
    # ------------------------------------------------------------------

    async def _send_ws_error(self, session: ClientSession, code: str, message: str) -> None:
        try:
            await session.conn.send_json({
                "type": "error",
                "code": code,
                "message": message,
            })
        except WebSocketClosed:
            pass

    async def _send_state_to(self, session: ClientSession, room: RoomState, now: float) -> None:
        if session.mode == "display":
            envelope = {
                "type": "state",
                "view": "display",
                "data": self.engine.project_display(room, now=now),
            }
        elif session.mode == "player" and session.player_id is not None:
            envelope = {
                "type": "state",
                "view": "player",
                "data": self.engine.project_player(room, session.player_id, now=now),
            }
        else:
            return
        try:
            await session.conn.send_json(envelope)
        except WebSocketClosed:
            pass

    async def _broadcast_room_state(self, room: RoomState, now: Optional[float] = None) -> None:
        ts = time.time() if now is None else now
        code = room.room_code
        targets: List[ClientSession] = []
        targets.extend(self._player_conns.get(code, {}).values())
        targets.extend(self._display_conns.get(code, []))
        if not targets:
            return

        display_env: Optional[Dict[str, Any]] = None
        tasks = []
        for session in list(targets):
            if session.conn.closed:
                continue
            if session.mode == "display":
                if display_env is None:
                    display_env = {
                        "type": "state",
                        "view": "display",
                        "data": self.engine.project_display(room, now=ts),
                    }
                tasks.append(self._safe_send_json(session, display_env))
            elif session.mode == "player" and session.player_id is not None:
                try:
                    player_env = {
                        "type": "state",
                        "view": "player",
                        "data": self.engine.project_player(room, session.player_id, now=ts),
                    }
                except EngineError:
                    continue
                tasks.append(self._safe_send_json(session, player_env))
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _broadcast_voice_cues(
        self,
        room: RoomState,
        cues: List[VoiceCue],
        *,
        replay: Optional[bool] = None,
    ) -> None:
        if not cues:
            return
        code = room.room_code
        targets: List[ClientSession] = []
        targets.extend(self._player_conns.get(code, {}).values())
        targets.extend(self._display_conns.get(code, []))
        if not targets:
            return

        envelopes = [cue.to_envelope(replay=replay) for cue in cues]
        tasks = []
        for env in envelopes:
            for session in list(targets):
                if not session.conn.closed:
                    tasks.append(self._safe_send_json(session, env))
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _safe_send_json(self, session: ClientSession, envelope: Dict[str, Any]) -> None:
        try:
            await session.conn.send_json(envelope)
        except WebSocketClosed:
            pass

    def _detach_session(self, session: ClientSession) -> Optional[Tuple[RoomState, str]]:
        """Remove session from registries.

        Returns ``(room, player_id)`` if this session was the active socket for a player
        so the caller can mark the player disconnected.
        """
        code = session.room_code
        if not code:
            return None

        if session.mode == "display":
            displays = self._display_conns.get(code)
            if displays and session in displays:
                displays.remove(session)
            return None

        if session.mode == "player" and session.player_id is not None:
            players = self._player_conns.get(code)
            if players and players.get(session.player_id) is session:
                del players[session.player_id]
                room = self.rooms.get(code)
                if room is not None:
                    return (room, session.player_id)
        return None

    async def _handle_ws_session(self, ws: WebSocketConnection) -> None:
        session = ClientSession(conn=ws)
        self._all_clients.add(session)
        try:
            while not ws.closed:
                try:
                    raw_text = await ws.recv_text()
                except WebSocketClosed:
                    break
                except WebSocketError as exc:
                    await ws.close(exc.close_code, exc.message)
                    break

                try:
                    msg = json.loads(raw_text)
                except json.JSONDecodeError:
                    await self._send_ws_error(session, "invalid_json", "消息不是有效的 JSON")
                    continue

                if not isinstance(msg, dict):
                    await self._send_ws_error(session, "invalid_message", "消息必须是 JSON 对象")
                    continue

                msg_type = msg.get("type")
                if not isinstance(msg_type, str) or not msg_type:
                    await self._send_ws_error(session, "missing_type", "缺少消息类型 type")
                    continue

                await self._dispatch_ws_message(session, msg_type, msg)
        finally:
            self._all_clients.discard(session)
            disconnected = self._detach_session(session)
            if disconnected is not None and not self._closing:
                room, player_id = disconnected
                now = time.time()
                self._touch_room(room.room_code, now)
                try:
                    changed = self.engine.mark_connected(room, player_id, False, now=now)
                except EngineError:
                    changed = False
                if changed:
                    await self._broadcast_room_state(room, now=now)
            await ws.close()

    async def _dispatch_ws_message(
        self,
        session: ClientSession,
        msg_type: str,
        payload: Dict[str, Any],
    ) -> None:
        now = time.time()

        if msg_type == "ping":
            await self._safe_send_json(session, {
                "type": "pong",
                "ts": payload.get("ts"),
                "server_ts": int(now * 1000),
            })
            return

        if msg_type == "join":
            await self._handle_ws_join(session, payload, now=now)
            return

        if msg_type == "reconnect":
            await self._handle_ws_reconnect(session, payload, now=now)
            return

        if msg_type not in GAME_ACTION_TYPES:
            await self._send_ws_error(session, "unknown_action", f"未知操作类型: {msg_type}")
            return

        if not session.room_code or session.mode != "player" or not session.player_id:
            await self._send_ws_error(session, "not_joined", "请先加入房间")
            return

        room = self.rooms.get(session.room_code)
        if room is None:
            await self._send_ws_error(session, "room_not_found", "房间不存在")
            return

        is_replay_voice = (
            msg_type == "host_control" and payload.get("command") == "replay_voice"
        )
        try:
            cues = self.engine.handle_action(
                room,
                session.player_id,
                msg_type,
                payload,
                now=now,
            )
        except EngineError as exc:
            await self._send_ws_error(session, exc.code, exc.message)
            return
        except Exception as exc:
            await self._send_ws_error(session, "internal_error", f"操作处理失败: {exc}")
            return

        self._touch_room(room.room_code, now)
        if is_replay_voice:
            if cues:
                await self._broadcast_voice_cues(room, cues, replay=True)
            elif room.last_voice_cue is not None:
                await self._broadcast_voice_cues(room, [room.last_voice_cue], replay=True)
            return

        await self._broadcast_room_state(room, now=now)
        if cues:
            await self._broadcast_voice_cues(room, cues)

    async def _handle_ws_join(
        self,
        session: ClientSession,
        payload: Dict[str, Any],
        *,
        now: float,
    ) -> None:
        code = normalize_room_code(payload.get("room_code"))
        room = self.rooms.get(code)
        if room is None:
            await self._send_ws_error(session, "room_not_found", f"房间 {code or '?'} 不存在")
            return

        mode = payload.get("mode", "player")
        if mode not in ("player", "display"):
            await self._send_ws_error(session, "invalid_mode", "mode 必须为 player 或 display")
            return

        # Detach from previous room if switching
        if session.room_code and (session.room_code != code or session.mode != mode):
            old = self._detach_session(session)
            if old is not None:
                old_room, old_pid = old
                if self.engine.mark_connected(old_room, old_pid, False, now=now):
                    await self._broadcast_room_state(old_room, now=now)

        if mode == "display":
            session.room_code = code
            session.mode = "display"
            session.player_id = None
            displays = self._display_conns.setdefault(code, [])
            if session not in displays:
                displays.append(session)
            self._touch_room(code, now)
            await self._send_state_to(session, room, now=now)
            return

        raw_name = payload.get("name", "")
        name = raw_name.strip()[:24] if isinstance(raw_name, str) else ""
        seat = payload.get("seat")
        if seat is not None and (isinstance(seat, bool) or not isinstance(seat, int)):
            await self._send_ws_error(session, "invalid_seat", "座位号必须为整数或 null")
            return
        session_token = payload.get("session_token")
        if session_token is not None and not isinstance(session_token, str):
            session_token = None
        reclaim = bool(payload.get("reclaim", False))

        try:
            player, cues = self.engine.add_or_reconnect_player(
                room,
                name=name,
                seat=seat,
                session_token=session_token,
                reclaim=reclaim,
                now=now,
            )
        except EngineError as exc:
            await self._send_ws_error(session, exc.code, exc.message)
            return

        await self._bind_player_session(session, room, player.player_id, cues, now=now)

    async def _handle_ws_reconnect(
        self,
        session: ClientSession,
        payload: Dict[str, Any],
        *,
        now: float,
    ) -> None:
        code = normalize_room_code(payload.get("room_code"))
        room = self.rooms.get(code)
        if room is None:
            await self._send_ws_error(session, "room_not_found", f"房间 {code or '?'} 不存在")
            return

        token = payload.get("session_token")
        if not isinstance(token, str) or not token.strip():
            await self._send_ws_error(session, "invalid_token", "缺少 session_token")
            return

        try:
            player, cues = self.engine.add_or_reconnect_player(
                room,
                session_token=token.strip(),
                now=now,
            )
        except EngineError as exc:
            await self._send_ws_error(session, exc.code, exc.message)
            return

        await self._bind_player_session(session, room, player.player_id, cues, now=now)

    async def _bind_player_session(
        self,
        session: ClientSession,
        room: RoomState,
        player_id: str,
        cues: List[VoiceCue],
        *,
        now: float,
    ) -> None:
        code = room.room_code
        room_players = self._player_conns.setdefault(code, {})
        previous = room_players.get(player_id)

        session.room_code = code
        session.mode = "player"
        session.player_id = player_id
        room_players[player_id] = session

        # Cleanly replace old socket for same player without marking them disconnected
        if previous is not None and previous is not session:
            try:
                asyncio.create_task(previous.conn.close(4000, "Replaced by new connection"))
            except RuntimeError:
                pass

        self.engine.mark_connected(room, player_id, True, now=now)
        self._touch_room(code, now)
        await self._broadcast_room_state(room, now=now)
        if cues:
            await self._broadcast_voice_cues(room, cues)

    # ------------------------------------------------------------------
    # Background Timer / Bot Tick Loop
    # ------------------------------------------------------------------

    async def _tick_loop(self) -> None:
        while not self._closing:
            try:
                await asyncio.sleep(self.tick_interval)
                now = time.time()
                for room in list(self.rooms.values()):
                    try:
                        changed, cues = self.engine.tick(room, now=now)
                    except Exception:
                        continue
                    if changed:
                        self._touch_room(room.room_code, now)
                        await self._broadcast_room_state(room, now=now)
                    if cues:
                        self._touch_room(room.room_code, now)
                        await self._broadcast_voice_cues(room, cues)
                self.cleanup_expired_rooms(now=now)
            except asyncio.CancelledError:
                break
            except Exception:
                continue


class _HTTPError(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
