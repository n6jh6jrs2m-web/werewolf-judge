"""Live asyncio HTTP & RFC 6455 WebSocket End-to-End Integration Tests.

Run: /usr/bin/python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import struct
import unittest
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

from backend.server import WerewolfServer
from backend.ws import (
    OPCODE_CLOSE,
    OPCODE_PING,
    OPCODE_PONG,
    OPCODE_TEXT,
    compute_accept_key,
    encode_frame,
)
from tests.test_security_projection import FORBIDDEN_KEYS, collect_all_keys


async def http_request(
    host: str,
    port: int,
    method: str,
    path: str,
    *,
    body: Optional[bytes] = None,
    headers: Optional[Dict[str, str]] = None,
) -> Tuple[int, Dict[str, str], bytes]:
    reader, writer = await asyncio.open_connection(host, port)
    try:
        hdrs = {"Host": f"{host}:{port}", "Connection": "close"}
        if headers:
            hdrs.update(headers)
        if body is not None:
            hdrs["Content-Length"] = str(len(body))
        lines = [f"{method} {path} HTTP/1.1"] + [f"{k}: {v}" for k, v in hdrs.items()]
        raw = ("\r\n".join(lines) + "\r\n\r\n").encode("latin-1") + (body or b"")
        writer.write(raw)
        await writer.drain()

        head_bytes = await reader.readuntil(b"\r\n\r\n")
        head_text = head_bytes[:-4].decode("iso-8859-1")
        head_lines = head_text.split("\r\n")
        status_code = int(head_lines[0].split(" ")[1])
        resp_headers: Dict[str, str] = {}
        for ln in head_lines[1:]:
            if ":" in ln:
                k, v = ln.split(":", 1)
                resp_headers[k.strip().lower()] = v.strip()
        resp_body = await reader.read()
        return status_code, resp_headers, resp_body
    finally:
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass


class TestWSClient:
    """Minimal RFC 6455 client for live E2E tests (stdlib only)."""

    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.reader = reader
        self.writer = writer
        self.closed = False

    @classmethod
    async def connect(cls, host: str, port: int, path: str = "/ws") -> "TestWSClient":
        reader, writer = await asyncio.open_connection(host, port)
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        req = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n"
            "\r\n"
        ).encode("ascii")
        writer.write(req)
        await writer.drain()
        resp = (await reader.readuntil(b"\r\n\r\n")).decode("iso-8859-1")
        assert resp.startswith("HTTP/1.1 101"), f"Handshake failed: {resp}"
        expected_accept = compute_accept_key(key)
        assert expected_accept in resp, f"Bad Sec-WebSocket-Accept: {resp}"
        return cls(reader, writer)

    async def send_text(self, text: str) -> None:
        mask = os.urandom(4)
        self.writer.write(encode_frame(OPCODE_TEXT, text.encode("utf-8"), mask_key=mask))
        await self.writer.drain()

    async def send_json(self, obj: Any) -> None:
        await self.send_text(json.dumps(obj, ensure_ascii=False))

    async def recv_json(self, timeout: float = 5.0) -> Dict[str, Any]:
        while True:
            hdr = await asyncio.wait_for(self.reader.readexactly(2), timeout=timeout)
            opcode = hdr[0] & 0x0F
            masked = bool(hdr[1] & 0x80)
            length = hdr[1] & 0x7F
            assert not masked, "Server frames MUST NOT be masked"
            if length == 126:
                length = struct.unpack("!H", await asyncio.wait_for(self.reader.readexactly(2), timeout=timeout))[0]
            elif length == 127:
                length = struct.unpack("!Q", await asyncio.wait_for(self.reader.readexactly(8), timeout=timeout))[0]
            payload = await asyncio.wait_for(self.reader.readexactly(length), timeout=timeout) if length else b""
            if opcode == OPCODE_PING:
                self.writer.write(encode_frame(OPCODE_PONG, payload, mask_key=os.urandom(4)))
                await self.writer.drain()
                continue
            if opcode == OPCODE_PONG:
                continue
            if opcode == OPCODE_CLOSE:
                self.closed = True
                raise ConnectionResetError("WS closed by server")
            assert opcode == OPCODE_TEXT
            return json.loads(payload.decode("utf-8"))

    async def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        try:
            self.writer.write(encode_frame(OPCODE_CLOSE, struct.pack("!H", 1000), mask_key=os.urandom(4)))
            await self.writer.drain()
        except Exception:
            pass
        try:
            self.writer.close()
            await self.writer.wait_closed()
        except Exception:
            pass


class TestWerewolfServerE2E(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.server = WerewolfServer(host="127.0.0.1", port=0, tick_interval=0.05)
        await self.server.start()
        self.host = "127.0.0.1"
        self.port = self.server.port

    async def asyncTearDown(self) -> None:
        await self.server.stop()

    async def test_http_endpoints_security_and_tts(self) -> None:
        # GET / and /display
        st, hdrs, body = await http_request(self.host, self.port, "GET", "/")
        self.assertEqual(st, 200)
        self.assertIn("text/html", hdrs.get("content-type", ""))
        self.assertIn(b"/static/js/app.js", body)

        st, _, _ = await http_request(self.host, self.port, "GET", "/display")
        self.assertEqual(st, 200)

        # GET /static/js/app.js
        st, hdrs, body = await http_request(self.host, self.port, "GET", "/static/js/app.js")
        self.assertEqual(st, 200)
        self.assertIn("javascript", hdrs.get("content-type", ""))
        self.assertIn(b"GameClient", body)

        # Path traversal blocked (403/404)
        for bad_path in (
            "/static/../backend/server.py",
            "/static/%2e%2e/backend/server.py",
            "/static/js/../../run.py",
        ):
            st, _, _ = await http_request(self.host, self.port, "GET", bad_path)
            self.assertIn(st, (403, 404), f"Traversal path {bad_path} returned {st}")

        # GET /api/info
        st, _, body = await http_request(self.host, self.port, "GET", "/api/info")
        self.assertEqual(st, 200)
        info = json.loads(body.decode("utf-8"))
        self.assertEqual(info["app"], "werewolf-judge")
        self.assertEqual(info["port"], self.port)
        self.assertGreaterEqual(len(info["lan_urls"]), 1)
        self.assertEqual(len(info["presets"]), 6)
        self.assertEqual(len(info["roles"]), 9)

        # POST /api/rooms & GET /api/rooms/{code}
        req_body = json.dumps({"preset_id": "6p_starter", "host_name": "E2E房主"}).encode("utf-8")
        st, _, body = await http_request(
            self.host, self.port, "POST", "/api/rooms", body=req_body, headers={"Content-Type": "application/json"}
        )
        self.assertEqual(st, 201)
        created = json.loads(body.decode("utf-8"))
        code = created["room_code"]
        self.assertEqual(len(code), 4)
        self.assertEqual(created["player_count"], 6)

        st, _, body = await http_request(self.host, self.port, "GET", f"/api/rooms/{code}")
        self.assertEqual(st, 200)
        summary = json.loads(body.decode("utf-8"))
        self.assertEqual(summary["room_code"], code)
        self.assertEqual(summary["phase"], "LOBBY")
        self.assertTrue(FORBIDDEN_KEYS.isdisjoint(collect_all_keys(summary)))

        st, _, _ = await http_request(self.host, self.port, "GET", "/api/rooms/ZZZZ")
        self.assertEqual(st, 404)

        # GET /api/tts?text=天黑请闭眼
        if info["tts"]["available"]:
            st, hdrs, wav = await http_request(
                self.host, self.port, "GET", f"/api/tts?text={quote('天黑请闭眼')}"
            )
            self.assertEqual(st, 200)
            self.assertIn("audio/wav", hdrs.get("content-type", ""))
            self.assertTrue(wav.startswith(b"RIFF"), "TTS output missing RIFF header")
            self.assertEqual(wav[8:12], b"WAVE", "TTS output missing WAVE format")

    async def test_full_ws_match_reconnect_reclaim_display_security_and_restart(self) -> None:
        # 1. Create a 6p_starter room with fast_mode
        req_body = json.dumps({"preset_id": "6p_starter", "rules": {"fast_mode": True}}).encode("utf-8")
        st, _, body = await http_request(
            self.host, self.port, "POST", "/api/rooms", body=req_body, headers={"Content-Type": "application/json"}
        )
        self.assertEqual(st, 201)
        code = json.loads(body.decode("utf-8"))["room_code"]

        host_ws = await TestWSClient.connect(self.host, self.port)
        p2_ws = await TestWSClient.connect(self.host, self.port)
        disp_ws = await TestWSClient.connect(self.host, self.port)
        p2_new_ws: Optional[TestWSClient] = None

        async def drain_until(
            ws: TestWSClient,
            predicate,
            collected: Optional[List[dict]] = None,
            timeout: float = 6.0,
        ) -> dict:
            loop = asyncio.get_running_loop()
            end = loop.time() + timeout
            while True:
                rem = max(0.1, end - loop.time())
                msg = await ws.recv_json(timeout=rem)
                if collected is not None:
                    collected.append(msg)
                if predicate(msg):
                    return msg

        try:
            # Verify ping/pong and malformed JSON handling without disconnecting
            await host_ws.send_json({"type": "ping", "ts": 12345})
            pong = await host_ws.recv_json()
            self.assertEqual(pong["type"], "pong")
            self.assertEqual(pong["ts"], 12345)

            await host_ws.send_text("{broken json")
            err = await host_ws.recv_json()
            self.assertEqual(err["type"], "error")
            self.assertEqual(err["code"], "invalid_json")

            # Join Host (seat 1), P2 (seat 2), and Display
            await host_ws.send_json({"type": "join", "room_code": code, "mode": "player", "name": "Host", "seat": 1})
            host_state = await drain_until(host_ws, lambda m: m.get("type") == "state")
            self.assertTrue(host_state["data"]["self"]["is_host"])
            self.assertEqual(host_state["data"]["self"]["seat"], 1)

            await p2_ws.send_json({"type": "join", "room_code": code, "mode": "player", "name": "Human2", "seat": 2})
            p2_state = await drain_until(p2_ws, lambda m: m.get("type") == "state")
            p2_token = p2_state["data"]["self"]["session_token"]
            self.assertEqual(p2_state["data"]["self"]["seat"], 2)

            await disp_ws.send_json({"type": "join", "room_code": code, "mode": "display"})
            disp_messages: List[dict] = []
            await drain_until(disp_ws, lambda m: m.get("type") == "state", collected=disp_messages)

            # Fill remaining 4 seats with bots & start game!
            await host_ws.send_json({"type": "add_bots"})
            await drain_until(host_ws, lambda m: m.get("type") == "state" and len(m["data"]["players"]) == 6)

            await host_ws.send_json({"type": "start_game"})
            await drain_until(host_ws, lambda m: m.get("type") == "state" and m["data"]["phase"] == "ROLE_REVEAL")

            # Confirm roles for both humans -> enters NIGHT_START
            await host_ws.send_json({"type": "confirm_role"})
            await p2_ws.send_json({"type": "confirm_role"})
            await drain_until(host_ws, lambda m: m.get("type") == "state" and m["data"]["phase"] == "NIGHT_START")

            # Mid-game disconnect + reconnect with session_token for P2!
            await p2_ws.close()
            await drain_until(
                host_ws,
                lambda m: m.get("type") == "state"
                and any(pl["seat"] == 2 and not pl["connected"] for pl in m["data"]["players"]),
            )
            p2_ws = await TestWSClient.connect(self.host, self.port)
            await p2_ws.send_json({"type": "reconnect", "room_code": code, "session_token": p2_token})
            p2_reconn = await drain_until(p2_ws, lambda m: m.get("type") == "state")
            self.assertEqual(p2_reconn["data"]["self"]["seat"], 2)
            self.assertIsNotNone(p2_reconn["data"]["self"]["role"])

            # Mid-game reclaim_seat transfer to a brand-new client!
            await host_ws.send_json({"type": "host_control", "command": "reclaim_seat", "seat": 2})
            await drain_until(
                host_ws,
                lambda m: m.get("type") == "state"
                and any(pl["seat"] == 2 and pl["reclaimable"] for pl in m["data"]["players"]),
            )
            p2_new_ws = await TestWSClient.connect(self.host, self.port)
            await p2_new_ws.send_json(
                {"type": "join", "room_code": code, "mode": "player", "name": "Human2-NewPhone", "seat": 2, "reclaim": True}
            )
            p2_new_state = await drain_until(p2_new_ws, lambda m: m.get("type") == "state")
            self.assertEqual(p2_new_state["data"]["self"]["seat"], 2)
            self.assertEqual(p2_new_state["data"]["self"]["role"], p2_reconn["data"]["self"]["role"])
            self.assertNotEqual(p2_new_state["data"]["self"]["session_token"], p2_token)

            # Play the entire match to GAME_OVER!
            # Collect all display messages concurrently in a background reader task so we audit EVERY frame!
            stop_disp_reader = asyncio.Event()

            async def disp_reader_loop() -> None:
                while not stop_disp_reader.is_set():
                    try:
                        msg = await disp_ws.recv_json(timeout=0.5)
                        disp_messages.append(msg)
                    except asyncio.TimeoutError:
                        continue
                    except Exception:
                        break

            disp_task = asyncio.create_task(disp_reader_loop())

            async def auto_act_human(ws: TestWSClient, st_data: dict) -> None:
                self_obj = st_data["self"]
                actions = self_obj.get("available_actions", [])
                priv = self_obj.get("private", {})
                if not actions:
                    return
                if "night_wolf" in actions and not priv.get("my_locked"):
                    targets = priv.get("valid_targets", [])
                    await ws.send_json(
                        {"type": "night_action", "action": "wolf_kill", "target_seat": targets[0] if targets else None, "lock": True}
                    )
                elif "night_seer" in actions:
                    if not priv.get("checked_this_night"):
                        targets = priv.get("valid_targets", [])
                        if targets:
                            await ws.send_json({"type": "night_action", "action": "seer_check", "target_seat": targets[0]})
                    elif not priv.get("acked"):
                        await ws.send_json({"type": "night_action", "action": "seer_ack"})
                elif "night_hunter_ack" in actions and not priv.get("acked"):
                    await ws.send_json({"type": "night_action", "action": "hunter_ack"})
                elif "end_speech" in actions:
                    await ws.send_json({"type": "end_speech"})
                elif "end_last_words" in actions:
                    await ws.send_json({"type": "trigger_action", "action": "end_last_words"})
                elif "day_vote" in actions and not priv.get("has_voted"):
                    targets = [t for t in priv.get("valid_targets", []) if t != self_obj["seat"]]
                    await ws.send_json({"type": "day_vote", "target_seat": targets[0] if targets else None})
                elif "shoot" in actions:
                    targets = priv.get("valid_targets", [])
                    await ws.send_json({"type": "trigger_action", "action": "shoot", "target_seat": targets[0] if targets else None})

            async def player_driver(ws: TestWSClient, done_ev: asyncio.Event) -> None:
                while not done_ev.is_set():
                    try:
                        msg = await ws.recv_json(timeout=0.5)
                    except asyncio.TimeoutError:
                        continue
                    except Exception:
                        break
                    if msg.get("type") == "state":
                        if msg["data"]["phase"] == "GAME_OVER":
                            done_ev.set()
                            return
                        await auto_act_human(ws, msg["data"])

            game_over_ev = asyncio.Event()
            t1 = asyncio.create_task(player_driver(host_ws, game_over_ev))
            t2 = asyncio.create_task(player_driver(p2_new_ws, game_over_ev))

            await asyncio.wait_for(game_over_ev.wait(), timeout=45.0)
            # Let display receive final GAME_OVER state & victory voice_cue
            await asyncio.sleep(0.3)
            stop_disp_reader.set()
            await asyncio.gather(t1, t2, disp_task, return_exceptions=True)

            # Audit EVERY message the Display client received!
            voice_cues = [m for m in disp_messages if m.get("type") == "voice_cue"]
            disp_states = [m for m in disp_messages if m.get("type") == "state"]
            self.assertGreater(len(voice_cues), 3, "Display must receive voice_cue envelopes")
            self.assertGreater(len(disp_states), 3, "Display must receive state envelopes")

            saw_game_over = False
            for env in disp_states:
                self.assertEqual(env["view"], "display")
                data = env["data"]
                self.assertNotIn("self", data)
                self.assertTrue(FORBIDDEN_KEYS.isdisjoint(collect_all_keys(data)))
                if data["phase"] != "GAME_OVER":
                    self.assertEqual(data["replay_log"], [])
                    for pl in data["players"]:
                        self.assertIsNone(pl["role"])
                        self.assertIsNone(pl["team"])
                        self.assertIsNone(pl["death_cause"])
                else:
                    saw_game_over = True
                    self.assertGreater(len(data["replay_log"]), 0)
                    for pl in data["players"]:
                        self.assertIsNotNone(pl["role"])
                        self.assertIsNotNone(pl["team"])
            self.assertTrue(saw_game_over, "Display client never received GAME_OVER state")

            # Test restart_lobby cleanly resets to LOBBY!
            await host_ws.send_json({"type": "host_control", "command": "restart_lobby"})
            reset_state = await drain_until(host_ws, lambda m: m.get("type") == "state" and m["data"]["phase"] == "LOBBY")
            self.assertEqual(reset_state["data"]["phase"], "LOBBY")
            self.assertIsNone(reset_state["data"]["winner"])
            self.assertIsNone(reset_state["data"]["last_voice_cue"])
            self.assertEqual(reset_state["data"]["replay_log"], [])
        finally:
            await host_ws.close()
            await p2_ws.close()
            await disp_ws.close()
            if p2_new_ws is not None:
                await p2_new_ws.close()


if __name__ == "__main__":
    unittest.main()
