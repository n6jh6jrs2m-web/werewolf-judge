"""Zero-dependency RFC 6455 WebSocket implementation over asyncio streams.

Python 3.9+ stdlib only.
Authoritative specification: docs/CONTRACT.md Section 6.2
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import struct
from typing import Any, Dict, Optional, Tuple

WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

OPCODE_CONTINUATION = 0x0
OPCODE_TEXT = 0x1
OPCODE_BINARY = 0x2
OPCODE_CLOSE = 0x8
OPCODE_PING = 0x9
OPCODE_PONG = 0xA

MAX_FRAME_SIZE = 1024 * 1024  # 1 MiB
MAX_CONTROL_PAYLOAD = 125


class WebSocketError(Exception):
    """Protocol or handshake error on a WebSocket connection."""

    def __init__(self, message: str, close_code: int = 1002) -> None:
        super().__init__(message)
        self.message = message
        self.close_code = close_code


class WebSocketClosed(Exception):
    """Raised when reading from or writing to a closed WebSocket."""

    def __init__(self, code: int = 1000, reason: str = "") -> None:
        super().__init__(reason or f"WebSocket closed ({code})")
        self.code = code
        self.reason = reason


def is_websocket_upgrade(headers: Dict[str, str]) -> bool:
    """Return True if HTTP headers represent a valid RFC 6455 upgrade request."""
    upgrade = headers.get("upgrade", "").lower()
    connection = headers.get("connection", "").lower()
    ws_key = headers.get("sec-websocket-key", "").strip()
    ws_version = headers.get("sec-websocket-version", "").strip()
    if upgrade != "websocket":
        return False
    conn_tokens = {tok.strip() for tok in connection.split(",") if tok.strip()}
    if "upgrade" not in conn_tokens:
        return False
    if not ws_key or ws_version != "13":
        return False
    return True


def compute_accept_key(sec_websocket_key: str) -> str:
    """Compute the RFC 6455 Sec-WebSocket-Accept header value."""
    digest = hashlib.sha1((sec_websocket_key.strip() + WS_GUID).encode("ascii")).digest()
    return base64.b64encode(digest).decode("ascii")


def encode_frame(opcode: int, payload: bytes, mask_key: Optional[bytes] = None) -> bytes:
    """Encode a single RFC 6455 frame.

    Server->client frames must keep ``mask_key=None``.
    Passing a 4-byte ``mask_key`` supports masked client frames in tests.
    """
    if mask_key is not None and len(mask_key) != 4:
        raise ValueError("mask_key must be exactly 4 bytes")
    first_byte = 0x80 | (opcode & 0x0F)
    length = len(payload)
    mask_bit = 0x80 if mask_key is not None else 0x00

    if length < 126:
        header = struct.pack("!BB", first_byte, mask_bit | length)
    elif length <= 0xFFFF:
        header = struct.pack("!BBH", first_byte, mask_bit | 126, length)
    else:
        header = struct.pack("!BBQ", first_byte, mask_bit | 127, length)

    if mask_key is None:
        return header + payload

    masked = bytes(b ^ mask_key[i & 3] for i, b in enumerate(payload))
    return header + mask_key + masked


def _unmask(data: bytes, mask_key: bytes) -> bytes:
    if not data:
        return b""
    return bytes(b ^ mask_key[i & 3] for i, b in enumerate(data))


class WebSocketConnection:
    """Server-side RFC 6455 WebSocket connection wrapper."""

    def __init__(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        max_frame_size: int = MAX_FRAME_SIZE,
    ) -> None:
        self.reader = reader
        self.writer = writer
        self.max_frame_size = max_frame_size
        self._write_lock = asyncio.Lock()
        self._closed = False
        self._close_sent = False
        self.close_code: Optional[int] = None
        self.close_reason: str = ""
        self.peername = writer.get_extra_info("peername")

    @property
    def closed(self) -> bool:
        return self._closed

    async def _send_raw_frame(self, opcode: int, payload: bytes) -> None:
        if self._closed or self._close_sent:
            raise WebSocketClosed(self.close_code or 1000, self.close_reason)
        frame = encode_frame(opcode, payload, mask_key=None)
        async with self._write_lock:
            if self._closed or self._close_sent:
                raise WebSocketClosed(self.close_code or 1000, self.close_reason)
            try:
                self.writer.write(frame)
                await self.writer.drain()
            except (ConnectionError, OSError, BrokenPipeError) as exc:
                self._closed = True
                raise WebSocketClosed(1006, str(exc)) from exc

    async def send_text(self, text: str) -> None:
        payload = text.encode("utf-8")
        await self._send_raw_frame(OPCODE_TEXT, payload)

    async def send_json(self, obj: Any) -> None:
        text = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
        await self.send_text(text)

    async def send_ping(self, payload: bytes = b"") -> None:
        await self._send_raw_frame(OPCODE_PING, payload[:MAX_CONTROL_PAYLOAD])

    async def send_pong(self, payload: bytes = b"") -> None:
        await self._send_raw_frame(OPCODE_PONG, payload[:MAX_CONTROL_PAYLOAD])

    async def close(self, code: int = 1000, reason: str = "") -> None:
        if self._closed:
            return
        self.close_code = code
        self.close_reason = reason
        reason_bytes = reason.encode("utf-8")[: MAX_CONTROL_PAYLOAD - 2]
        payload = struct.pack("!H", code) + reason_bytes
        if not self._close_sent:
            self._close_sent = True
            async with self._write_lock:
                try:
                    self.writer.write(encode_frame(OPCODE_CLOSE, payload, mask_key=None))
                    await self.writer.drain()
                except (ConnectionError, OSError, BrokenPipeError):
                    pass
        self._closed = True
        try:
            self.writer.close()
            await self.writer.wait_closed()
        except (ConnectionError, OSError, BrokenPipeError):
            pass

    async def _read_frame(self) -> Tuple[bool, int, bytes]:
        try:
            hdr = await self.reader.readexactly(2)
        except asyncio.IncompleteReadError as exc:
            self._closed = True
            raise WebSocketClosed(1006, "EOF") from exc
        except (ConnectionError, OSError) as exc:
            self._closed = True
            raise WebSocketClosed(1006, str(exc)) from exc

        b1, b2 = hdr[0], hdr[1]
        fin = bool(b1 & 0x80)
        rsv = b1 & 0x70
        opcode = b1 & 0x0F
        masked = bool(b2 & 0x80)
        length = b2 & 0x7F

        if rsv != 0:
            raise WebSocketError("Reserved bits must be 0", 1002)
        if not masked:
            raise WebSocketError("Client frames must be masked", 1002)

        is_control = opcode >= 0x8
        if is_control and (not fin or length > 125):
            raise WebSocketError("Invalid control frame", 1002)

        try:
            if length == 126:
                ext = await self.reader.readexactly(2)
                length = struct.unpack("!H", ext)[0]
            elif length == 127:
                ext = await self.reader.readexactly(8)
                length = struct.unpack("!Q", ext)[0]
                if length & (1 << 63):
                    raise WebSocketError("Invalid 64-bit length", 1002)
        except asyncio.IncompleteReadError as exc:
            self._closed = True
            raise WebSocketClosed(1006, "EOF in length") from exc

        if length > self.max_frame_size:
            raise WebSocketError(f"Frame exceeds {self.max_frame_size} bytes", 1009)

        try:
            mask_key = await self.reader.readexactly(4)
            raw_payload = await self.reader.readexactly(length) if length else b""
        except asyncio.IncompleteReadError as exc:
            self._closed = True
            raise WebSocketClosed(1006, "EOF in payload") from exc
        except (ConnectionError, OSError) as exc:
            self._closed = True
            raise WebSocketClosed(1006, str(exc)) from exc

        return fin, opcode, _unmask(raw_payload, mask_key)

    async def recv_text(self) -> str:
        """Read one complete UTF-8 text message, handling fragmentation & pings."""
        msg_opcode: Optional[int] = None
        chunks = []
        total_len = 0

        while not self._closed:
            fin, opcode, payload = await self._read_frame()

            if opcode == OPCODE_PING:
                try:
                    await self.send_pong(payload)
                except WebSocketClosed:
                    raise
                continue
            if opcode == OPCODE_PONG:
                continue
            if opcode == OPCODE_CLOSE:
                code = 1000
                reason = ""
                if len(payload) >= 2:
                    code = struct.unpack("!H", payload[:2])[0]
                    reason = payload[2:].decode("utf-8", errors="replace")
                await self.close(code, reason)
                raise WebSocketClosed(code, reason)

            if opcode == OPCODE_CONTINUATION:
                if msg_opcode is None:
                    raise WebSocketError("Unexpected continuation frame", 1002)
            elif opcode in (OPCODE_TEXT, OPCODE_BINARY):
                if msg_opcode is not None:
                    raise WebSocketError("Expected continuation frame", 1002)
                msg_opcode = opcode
            else:
                raise WebSocketError(f"Unsupported opcode: {opcode}", 1003)

            total_len += len(payload)
            if total_len > self.max_frame_size:
                raise WebSocketError(f"Message exceeds {self.max_frame_size} bytes", 1009)
            chunks.append(payload)

            if fin:
                full = b"".join(chunks)
                if msg_opcode == OPCODE_BINARY:
                    raise WebSocketError("Binary frames are not supported", 1003)
                try:
                    return full.decode("utf-8")
                except UnicodeDecodeError as exc:
                    raise WebSocketError("Invalid UTF-8 text frame", 1007) from exc

        raise WebSocketClosed(self.close_code or 1000, self.close_reason)

    async def recv_json(self) -> Any:
        text = await self.recv_text()
        return json.loads(text)


async def perform_handshake(
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    headers: Dict[str, str],
) -> WebSocketConnection:
    """Send the HTTP 101 Switching Protocols response and return a connection."""
    ws_key = headers.get("sec-websocket-key", "")
    accept = compute_accept_key(ws_key)
    response = (
        "HTTP/1.1 101 Switching Protocols\r\n"
        "Upgrade: websocket\r\n"
        "Connection: Upgrade\r\n"
        f"Sec-WebSocket-Accept: {accept}\r\n"
        "\r\n"
    ).encode("ascii")
    writer.write(response)
    await writer.drain()
    return WebSocketConnection(reader, writer)
