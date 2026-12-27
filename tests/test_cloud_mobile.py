"""Phone-Only Cloud Deploy, Reverse Proxy, PWA, Wake Lock & Mobile Audio tests.

Run: /usr/bin/python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import run as launcher
from backend import tts as tts_mod
from backend.server import APP_VERSION, WerewolfServer
from backend.tts import VOICE_PERSONAS, JudgeTTS, TTSError
from backend.voice_script import PREWARM_PHRASES
from tests.test_ws_e2e import TestWSClient, http_request

PROJECT_ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = PROJECT_ROOT / "static"
JSC_BIN = Path("/System/Library/Frameworks/JavaScriptCore.framework/Versions/A/Helpers/jsc")


class TestRunCliAndCloudConfig(unittest.TestCase):
    def test_port_precedence(self) -> None:
        # Default 8765
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(launcher.resolve_port(None), 8765)
        # WEREWOLF_PORT
        with mock.patch.dict(os.environ, {"WEREWOLF_PORT": "9001"}, clear=True):
            self.assertEqual(launcher.resolve_port(None), 9001)
        # PORT > WEREWOLF_PORT
        with mock.patch.dict(os.environ, {"PORT": "10000", "WEREWOLF_PORT": "9001"}, clear=True):
            self.assertEqual(launcher.resolve_port(None), 10000)
        # CLI --port > PORT > WEREWOLF_PORT
        with mock.patch.dict(os.environ, {"PORT": "10000", "WEREWOLF_PORT": "9001"}, clear=True):
            self.assertEqual(launcher.resolve_port(7777), 7777)
        # Invalid PORT falls back to WEREWOLF_PORT then 8765
        with mock.patch.dict(os.environ, {"PORT": "notanint", "WEREWOLF_PORT": "9123"}, clear=True):
            self.assertEqual(launcher.resolve_port(None), 9123)
        with mock.patch.dict(os.environ, {"PORT": "bad", "WEREWOLF_PORT": "bad"}, clear=True):
            self.assertEqual(launcher.resolve_port(None), 8765)

        # parse_args keeps --port=None when omitted so env PORT works
        parsed = launcher.parse_args([])
        self.assertIsNone(parsed.port)
        parsed_cli = launcher.parse_args(["--port", "8888", "--no-open"])
        self.assertEqual(parsed_cli.port, 8888)
        self.assertTrue(parsed_cli.no_open)

    def test_should_disable_browser(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=True):
            with mock.patch.object(sys, "platform", "darwin"):
                self.assertFalse(launcher.should_disable_browser(False))
                self.assertTrue(launcher.should_disable_browser(True))

        for env_key in ("PORT", "DOCKER", "CI", "RENDER"):
            with mock.patch.dict(os.environ, {env_key: "1"}, clear=True):
                with mock.patch.object(sys, "platform", "darwin"):
                    self.assertTrue(
                        launcher.should_disable_browser(False),
                        f"{env_key}=1 should disable browser open",
                    )

        # Headless Linux without DISPLAY disables browser; with DISPLAY allows
        with mock.patch.dict(os.environ, {}, clear=True):
            with mock.patch.object(sys, "platform", "linux"):
                self.assertTrue(launcher.should_disable_browser(False))
        with mock.patch.dict(os.environ, {"DISPLAY": ":0"}, clear=True):
            with mock.patch.object(sys, "platform", "linux"):
                self.assertFalse(launcher.should_disable_browser(False))

    def test_cloud_deploy_and_pwa_files_consistency(self) -> None:
        # Dockerfile
        dockerfile = (PROJECT_ROOT / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("FROM python:", dockerfile)
        self.assertIn("edge-tts", dockerfile)
        self.assertIn("USER appuser", dockerfile)
        self.assertIn("COPY backend/", dockerfile)
        self.assertIn("COPY static/", dockerfile)
        self.assertIn("COPY run.py", dockerfile)
        self.assertIn("EXPOSE 8765", dockerfile)
        self.assertIn("HEALTHCHECK", dockerfile)
        self.assertIn("/healthz", dockerfile)
        self.assertIn("--no-open", dockerfile)

        # .dockerignore
        dockerignore = (PROJECT_ROOT / ".dockerignore").read_text(encoding="utf-8")
        for expected in (".git", "__pycache__", "tests/", "docs/", "start.command", ".DS_Store"):
            self.assertIn(expected, dockerignore)
        for must_not_ignore in ("backend/", "static/", "run.py"):
            self.assertNotIn(must_not_ignore, dockerignore)

        # render.yaml
        render_yaml = (PROJECT_ROOT / "render.yaml").read_text(encoding="utf-8")
        self.assertIn("type: web", render_yaml)
        self.assertIn("runtime: docker", render_yaml)
        self.assertIn("healthCheckPath: /healthz", render_yaml)
        self.assertIn("PYTHONUNBUFFERED", render_yaml)

        # fly.toml
        fly_toml = (PROJECT_ROOT / "fly.toml").read_text(encoding="utf-8")
        self.assertIn("internal_port = 8765", fly_toml)
        self.assertIn("force_https = true", fly_toml)
        self.assertIn('path = "/healthz"', fly_toml)

        # README phone-only guide
        readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
        for token in ("不带电脑、全员只带手机怎么玩？", "Render", "Fly.io", "Docker", "Termux", "添加到主屏幕"):
            self.assertIn(token, readme)

        # manifest.webmanifest valid JSON & icons exist
        manifest = json.loads((STATIC_DIR / "manifest.webmanifest").read_text(encoding="utf-8"))
        self.assertEqual(manifest["display"], "standalone")
        self.assertEqual(manifest["start_url"], "/")
        self.assertGreaterEqual(len(manifest["icons"]), 2)
        for ico in manifest["icons"]:
            src = ico["src"]
            self.assertTrue(src.startswith("/static/"))
            rel = src[len("/static/"):]
            icon_file = STATIC_DIR / rel
            self.assertTrue(icon_file.is_file(), f"Missing manifest icon file: {icon_file}")
            svg_text = icon_file.read_text(encoding="utf-8")
            self.assertIn("<svg", svg_text)
            self.assertIn("</svg>", svg_text)

        # index.html PWA tags
        index_html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
        self.assertIn('rel="manifest" href="/manifest.webmanifest"', index_html)
        self.assertIn('name="apple-mobile-web-app-capable" content="yes"', index_html)
        self.assertIn('name="apple-mobile-web-app-title"', index_html)
        self.assertIn("/static/icon-192.svg", index_html)

        # sw.js never caches /api/, /ws, /healthz, bumps to v3, and all APP_SHELL assets exist
        sw_js = (STATIC_DIR / "sw.js").read_text(encoding="utf-8")
        self.assertIn("moonveil-judge-v3", sw_js)
        self.assertIn("/static/img/hero-bg.jpg", sw_js)
        self.assertIn("/static/img/cards/back.jpg", sw_js)
        for bypass in ("/api/", "/ws", "/healthz", "/sw.js"):
            self.assertIn(bypass, sw_js)
        shell_block = sw_js.split("const APP_SHELL = [")[1].split("];")[0]
        for path_str in re.findall(r"['\"]([^'\"]+)['\"]", shell_block):
            if path_str in ("/", "/manifest.webmanifest"):
                continue
            self.assertTrue(path_str.startswith("/static/"), f"Unexpected APP_SHELL entry: {path_str}")
            target = STATIC_DIR / path_str[len("/static/"):]
            self.assertTrue(target.is_file(), f"Missing APP_SHELL static asset: {target}")

        # Verify all 11 Tarot artworks exist on disk and have valid JPEG SOI headers
        art_files = [
            "img/hero-bg.jpg",
            "img/cards/back.jpg",
            "img/cards/werewolf.jpg",
            "img/cards/wolf_king.jpg",
            "img/cards/white_wolf_king.jpg",
            "img/cards/seer.jpg",
            "img/cards/witch.jpg",
            "img/cards/hunter.jpg",
            "img/cards/guard.jpg",
            "img/cards/idiot.jpg",
            "img/cards/villager.jpg",
        ]
        for rel_art in art_files:
            fp = STATIC_DIR / rel_art
            self.assertTrue(fp.is_file(), f"Missing artwork file: {fp}")
            raw = fp.read_bytes()
            self.assertTrue(raw.startswith(b"\xff\xd8\xff"), f"Invalid JPEG header in {rel_art}")
            self.assertGreater(len(raw), 10_000, f"Unexpectedly tiny artwork file: {rel_art}")

        # CSS class consistency across static/css/*.css and static/js/*.js
        css_all = "\n".join(p.read_text(encoding="utf-8") for p in sorted((STATIC_DIR / "css").glob("*.css")))
        defined_classes = set(re.findall(r"\.([a-zA-Z_-][a-zA-Z0-9_-]*)", css_all))
        for required_cls in (
            "tarot-face-art",
            "phase-curtain",
            "phase-curtain-title",
            "phase-curtain-sub",
            "phase-curtain-rule",
            "voice-studio",
            "replay-card-grid",
            "seat-art-badge",
            "hero-stage",
            "hero-fan",
            "display-bg-layer",
        ):
            self.assertIn(required_cls, defined_classes, f"Missing required CSS class .{required_cls}")
        for js_file in sorted((STATIC_DIR / "js").glob("*.js")):
            src = js_file.read_text(encoding="utf-8")
            used_cls = set()
            for m in re.finditer(r'class="([^"]+)"', src):
                cleaned = re.sub(r"\$\{[^}]+\}", " ", m.group(1))
                for tok in cleaned.split():
                    if re.match(r"^[a-zA-Z_-][a-zA-Z0-9_-]*$", tok) and not tok.endswith("-"):
                        used_cls.add(tok)
            undefined = sorted(used_cls - defined_classes)
            self.assertEqual(undefined, [], f"{js_file.name} uses undefined CSS classes: {undefined}")

        # Verify views_display.js NEVER accesses .self (zero-leak public view invariant)
        disp_src = (STATIC_DIR / "js" / "views_display.js").read_text(encoding="utf-8")
        self.assertNotIn(".self", disp_src, "views_display.js must NEVER read .self")

        # net.js 15s heartbeat & wss:// upgrade
        net_js = (STATIC_DIR / "js" / "net.js").read_text(encoding="utf-8")
        self.assertIn("HEARTBEAT_MS = 15000", net_js)
        self.assertIn("'wss:' : 'ws:'", net_js)

        # Verify all icon('...') names used in static/js/*.js exist in icons.js
        icons_src = (STATIC_DIR / "js" / "icons.js").read_text(encoding="utf-8")
        icon_keys = set(
            re.findall(r"^\s{2}(\w+):", icons_src.split("const ICON_PATHS = {")[1].split("};")[0], re.M)
        )
        for js_file in sorted((STATIC_DIR / "js").glob("*.js")):
            src = js_file.read_text(encoding="utf-8")
            used = set(re.findall(r"\bicon\(\s*['\"]([a-z0-9_]+)['\"]", src))
            missing = used - icon_keys
            self.assertEqual(missing, set(), f"{js_file.name} references undefined icons: {missing}")


class TestCloudServerHTTPAndTTL(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.server = WerewolfServer(
            host="127.0.0.1",
            port=0,
            tick_interval=0.05,
            room_ttl_seconds=0.45,
        )
        await self.server.start()
        self.host = "127.0.0.1"
        self.port = self.server.port

    async def asyncTearDown(self) -> None:
        await self.server.stop()

    async def test_healthz_and_pwa_endpoints(self) -> None:
        # GET /healthz
        st, hdrs, body = await http_request(self.host, self.port, "GET", "/healthz")
        self.assertEqual(st, 200)
        self.assertIn("application/json", hdrs.get("content-type", ""))
        data = json.loads(body.decode("utf-8"))
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["version"], APP_VERSION)
        self.assertEqual(data["rooms"], 0)

        # HEAD /healthz
        st, hdrs, body = await http_request(self.host, self.port, "HEAD", "/healthz")
        self.assertEqual(st, 200)
        self.assertEqual(body, b"")
        self.assertGreater(int(hdrs.get("content-length", "0")), 0)

        # GET /manifest.webmanifest
        st, hdrs, body = await http_request(self.host, self.port, "GET", "/manifest.webmanifest")
        self.assertEqual(st, 200)
        self.assertIn("application/manifest+json", hdrs.get("content-type", ""))
        manifest = json.loads(body.decode("utf-8"))
        self.assertEqual(manifest["display"], "standalone")

        # GET /sw.js
        st, hdrs, body = await http_request(self.host, self.port, "GET", "/sw.js")
        self.assertEqual(st, 200)
        self.assertIn("application/javascript", hdrs.get("content-type", ""))
        self.assertEqual(hdrs.get("service-worker-allowed"), "/")
        self.assertIn("no-cache", hdrs.get("cache-control", ""))
        self.assertIn(b"CACHE_NAME", body)

        # GET /static/icon-192.svg & /static/icon-512.svg
        for icon_path in ("/static/icon-192.svg", "/static/icon-512.svg"):
            st, hdrs, body = await http_request(self.host, self.port, "GET", icon_path)
            self.assertEqual(st, 200)
            self.assertIn("image/svg+xml", hdrs.get("content-type", ""))
            self.assertIn(b"<svg", body)

    async def test_reverse_proxy_headers_public_base_url_and_injection_guard(self) -> None:
        # 1. X-Forwarded-Proto + X-Forwarded-Host (comma-separated proxy chains)
        proxy_headers = {
            "X-Forwarded-Proto": "https, http",
            "X-Forwarded-Host": "play.example.com, internal.svc:8765",
        }
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("PUBLIC_BASE_URL", None)
            st, _, body = await http_request(self.host, self.port, "GET", "/api/info", headers=proxy_headers)
            self.assertEqual(st, 200)
            info = json.loads(body.decode("utf-8"))
            self.assertEqual(info["primary_url"], "https://play.example.com")

            st, _, body = await http_request(
                self.host,
                self.port,
                "POST",
                "/api/rooms",
                body=b'{"preset_id":"6p_starter"}',
                headers={"Content-Type": "application/json", **proxy_headers},
            )
            self.assertEqual(st, 201)
            created = json.loads(body.decode("utf-8"))
            code = created["room_code"]
            self.assertEqual(created["join_url"], f"https://play.example.com/?room={code}")
            self.assertEqual(created["display_url"], f"https://play.example.com/display?room={code}")

        # 2. PUBLIC_BASE_URL takes precedence over X-Forwarded-* headers & strips trailing slash
        with mock.patch.dict(os.environ, {"PUBLIC_BASE_URL": "https://moonveil.cloud///"}, clear=False):
            st, _, body = await http_request(self.host, self.port, "GET", "/api/info", headers=proxy_headers)
            self.assertEqual(st, 200)
            info = json.loads(body.decode("utf-8"))
            self.assertEqual(info["primary_url"], "https://moonveil.cloud")

            st, _, body = await http_request(
                self.host,
                self.port,
                "POST",
                "/api/rooms",
                body=b'{"preset_id":"6p_starter"}',
                headers={"Content-Type": "application/json", **proxy_headers},
            )
            self.assertEqual(st, 201)
            created = json.loads(body.decode("utf-8"))
            code = created["room_code"]
            self.assertEqual(created["join_url"], f"https://moonveil.cloud/?room={code}")
            self.assertEqual(created["display_url"], f"https://moonveil.cloud/display?room={code}")

        # 3. Malformed / injected Host & X-Forwarded-Proto headers are rejected safely
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("PUBLIC_BASE_URL", None)
            for bad_host in ("evil.com/phish", "evil.com@good.com", "evil.com?q=1", "bad host"):
                st, _, body = await http_request(
                    self.host,
                    self.port,
                    "GET",
                    "/api/info",
                    headers={"X-Forwarded-Proto": "javascript", "X-Forwarded-Host": bad_host},
                )
                self.assertEqual(st, 200)
                info = json.loads(body.decode("utf-8"))
                self.assertNotIn("evil.com", info["primary_url"])
                self.assertNotIn("bad host", info["primary_url"])
                self.assertTrue(
                    info["primary_url"].startswith(("http://", "https://")),
                    f"Unexpected scheme in primary_url: {info['primary_url']}",
                )

    async def test_abandoned_room_ttl_eviction(self) -> None:
        # Create idle room A (no clients) and active room B (1 WS client)
        st, _, b1 = await http_request(
            self.host, self.port, "POST", "/api/rooms", body=b"{}", headers={"Content-Type": "application/json"}
        )
        self.assertEqual(st, 201)
        code_idle = json.loads(b1.decode("utf-8"))["room_code"]

        st, _, b2 = await http_request(
            self.host, self.port, "POST", "/api/rooms", body=b"{}", headers={"Content-Type": "application/json"}
        )
        self.assertEqual(st, 201)
        code_active = json.loads(b2.decode("utf-8"))["room_code"]

        ws = await TestWSClient.connect(self.host, self.port)
        try:
            await ws.send_json({"type": "join", "room_code": code_active, "mode": "player", "name": "Host"})
            msg = await ws.recv_json()
            self.assertEqual(msg["type"], "state")

            # Wait past TTL (0.45s): idle room A evicted, connected room B preserved!
            await asyncio.sleep(0.65)
            st_idle, _, _ = await http_request(self.host, self.port, "GET", f"/api/rooms/{code_idle}")
            self.assertEqual(st_idle, 404, "Idle room with 0 clients should be evicted after TTL")

            st_act, _, _ = await http_request(self.host, self.port, "GET", f"/api/rooms/{code_active}")
            self.assertEqual(st_act, 200, "Active room with connected client MUST NOT be evicted")

            st_hz, _, hz_body = await http_request(self.host, self.port, "GET", "/healthz")
            self.assertEqual(st_hz, 200)
            self.assertEqual(json.loads(hz_body.decode("utf-8"))["rooms"], 1)
        finally:
            await ws.close()

        # After client disconnects & TTL elapses, room B is also evicted!
        await asyncio.sleep(0.65)
        st_act2, _, _ = await http_request(self.host, self.port, "GET", f"/api/rooms/{code_active}")
        self.assertEqual(st_act2, 404, "Room should be evicted once all clients disconnect and TTL expires")
        _, _, hz_body2 = await http_request(self.host, self.port, "GET", "/healthz")
        self.assertEqual(json.loads(hz_body2.decode("utf-8"))["rooms"], 0)


class TestFrontendMobileReliabilityJSC(unittest.TestCase):
    @unittest.skipUnless(JSC_BIN.is_file() and os.access(JSC_BIN, os.X_OK), "macOS JavaScriptCore unavailable")
    def test_wake_lock_audio_keepalive_cloud_qr_and_mobile_views(self) -> None:
        script = r"""
let wakeReqCount = 0;
let wakeReleaseCount = 0;
let wakeDeferredResolve = null;
let visListeners = [];
let oscCreated = 0;
let oscStopped = 0;
let masterGainValues = [];
let swRegistered = false;
let loadListeners = [];

globalThis.URLSearchParams = class { get() { return null; } };
globalThis.navigator = {
  userAgent: "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1",
  platform: "iPhone",
  maxTouchPoints: 5,
  standalone: false,
  wakeLock: {
    request(type) {
      if (type !== "screen") throw new Error("Expected screen wakeLock");
      wakeReqCount++;
      return new Promise((resolve) => {
        const sentinel = {
          _listeners: [],
          addEventListener(ev, fn) { this._listeners.push(fn); },
          async release() {
            wakeReleaseCount++;
            for (const fn of this._listeners) fn();
          },
        };
        if (wakeDeferredResolve === "defer") {
          wakeDeferredResolve = () => resolve(sentinel);
        } else {
          resolve(sentinel);
        }
      });
    },
  },
  serviceWorker: {
    register(url) {
      swRegistered = url;
      return Promise.resolve({});
    },
  },
};

function makeAudioContext() {
  return class FakeAudioContext {
    constructor() {
      this.state = "running";
      this.currentTime = 0;
      this.sampleRate = 44100;
      this.destination = {};
    }
    resume() { return Promise.resolve(); }
    createGain() {
      const g = {
        gain: {
          value: 0,
          cancelScheduledValues() {},
          setValueAtTime(v) { this.value = v; masterGainValues.push(v); },
          setTargetAtTime(v) { this.value = v; masterGainValues.push(v); },
          linearRampToValueAtTime(v) { this.value = v; },
          exponentialRampToValueAtTime(v) { this.value = v; },
        },
        connect() {},
        disconnect() {},
      };
      return g;
    }
    createOscillator() {
      oscCreated++;
      return {
        type: "sine",
        frequency: { value: 0, setValueAtTime() {}, exponentialRampToValueAtTime() {} },
        connect() {},
        disconnect() {},
        start() {},
        stop() { oscStopped++; },
      };
    }
    createBuffer() { return { getChannelData: () => new Float32Array(1) }; }
    createBufferSource() { return { buffer: null, connect() {}, start() {}, stop() {}, disconnect() {} }; }
    createBiquadFilter() { return { type: "", frequency: { value: 0 }, Q: { value: 0 }, connect() {}, disconnect() {} }; }
  };
}

globalThis.window = {
  location: {
    origin: "https://play.moonveil.app",
    hostname: "play.moonveil.app",
    host: "play.moonveil.app",
    protocol: "https:",
    pathname: "/",
    search: "",
  },
  AudioContext: makeAudioContext(),
  addEventListener(ev, fn) { if (ev === "load") loadListeners.push(fn); },
  history: { replaceState() {} },
  open() {},
  navigator: globalThis.navigator,
  matchMedia: () => ({ matches: false }),
};
globalThis.document = {
  readyState: "complete",
  visibilityState: "visible",
  getElementById() { return null; },
  addEventListener(ev, fn) { if (ev === "visibilitychange") visListeners.push(fn); },
  querySelectorAll() { return []; },
  body: { classList: { toggle() {}, remove() {} } },
};
globalThis.localStorage = { getItem() { return null; }, setItem() {}, removeItem() {} };
globalThis.requestAnimationFrame = (fn) => fn();
globalThis.setInterval = () => 1;
globalThis.clearInterval = () => {};
globalThis.setTimeout = () => 1;
globalThis.clearTimeout = () => {};
globalThis.fetch = async () => ({ ok: true, json: async () => ({ primary_url: "http://10.0.0.5:8765" }) });

const { JudgeAudio } = await import("./static/js/audio.js");
const { GameClient } = await import("./static/js/net.js");
const { renderLanding, renderLobby } = await import("./static/js/views_lobby.js");
const { renderPlayerGame } = await import("./static/js/views_player.js");
const { renderDisplayView } = await import("./static/js/views_display.js");

// 1. net.js wss:// on https:// and ws:// on http://
const gc = new GameClient();
if (gc._wsUrl() !== "wss://play.moonveil.app/ws") {
  throw new Error("Expected wss:// URL on https://, got " + gc._wsUrl());
}
globalThis.window.location.protocol = "http:";
globalThis.window.location.host = "192.168.1.9:8765";
if (gc._wsUrl() !== "ws://192.168.1.9:8765/ws") {
  throw new Error("Expected ws:// URL on http://, got " + gc._wsUrl());
}
// Restore cloud https location
globalThis.window.location.protocol = "https:";
globalThis.window.location.host = "play.moonveil.app";
globalThis.window.location.hostname = "play.moonveil.app";
globalThis.window.location.origin = "https://play.moonveil.app";

// 2. audio.js Wake Lock concurrent race check + keep-alive oscillator lifecycle + testVoice double-tap mute check
let lastAudioState = null;
const aud = new JudgeAudio({ enabled: false, onStateChange: (s) => { lastAudioState = s; } });

// Concurrent wake lock requests MUST NOT leak a second sentinel!
wakeDeferredResolve = "defer";
aud.setWakeLockDesired(true);
aud.setWakeLockDesired(true);
aud.requestWakeLock();
if (wakeReqCount !== 1) {
  throw new Error("Concurrent wakeLock race: requested " + wakeReqCount + " times instead of 1");
}
wakeDeferredResolve();
await Promise.resolve();
await Promise.resolve();
if (!aud.wakeLockActive || !lastAudioState.wakeLockActive) {
  throw new Error("Wake lock should be active after resolve");
}

// Release wake lock cleanly
aud.setWakeLockDesired(false);
await Promise.resolve();
await Promise.resolve();
if (aud.wakeLockActive || wakeReleaseCount < 1) {
  throw new Error("Wake lock should be released");
}

// Silent keep-alive oscillator starts once when enabled+unlocked and stops cleanly when disabled
aud.unlock();
aud.setEnabled(true);
const oscAfterEnable = oscCreated;
aud.setEnabled(true);
if (oscCreated !== oscAfterEnable) {
  throw new Error("Duplicate keep-alive oscillator created!");
}
aud.setEnabled(false);
if (oscStopped < 1) {
  throw new Error("Keep-alive oscillator not stopped on disable!");
}

// Rapid double-tap testVoice() while muted MUST restore masterGain to 0 (not 0.85!)
masterGainValues = [];
aud.testVoice();
aud.testVoice();
if (masterGainValues[masterGainValues.length - 1] !== 0) {
  throw new Error("testVoice() double-tap left masterGain unmuted: " + JSON.stringify(masterGainValues));
}

// 3. views_lobby.js Landing URL must prefer window.location.origin on cloud host (not Docker 10.0.0.5!)
function makeEl() {
  return { innerHTML: "", addEventListener() {}, querySelector() { return null; }, querySelectorAll() { return []; } };
}
const elLand = makeEl();
renderLanding(elLand, {
  serverInfo: { primary_url: "http://10.0.0.5:8765" },
  audioUnlocked: false,
  canInstallPwa: false,
  isIosInstallHint: true,
  localUi: { landingTab: "create" },
  setLocalUi() {}, unlockAudio() {}, notify() {}, createRoom() {}, joinRoom() {}, openDisplayTab() {},
});
if (elLand.innerHTML.includes("10.0.0.5")) {
  throw new Error("Landing leaked Docker 10.0.0.5 IP instead of https://play.moonveil.app");
}
if (!elLand.innerHTML.includes("添加到主屏幕")) {
  throw new Error("Landing missing iOS PWA install hint");
}

// 4. views_lobby.js Lobby voice test button & wake lock active pill & PWA button
const elLobby = makeEl();
renderLobby(elLobby, {
  state: {
    room_code: "ABCD", preset_id: "6p_starter", player_count: 6,
    role_counts: { werewolf: 2, villager: 2, seer: 1, hunter: 1 },
    rules: { win_mode: "side", sheriff_enabled: false },
    players: [{ seat: 1, name: "Host", is_host: true, is_bot: false, connected: true, alive: true }],
    self: { is_host: true, seat: 1 },
  },
  serverInfo: null, connectionStatus: "connected", voiceHostEnabled: true,
  wakeLockActive: true, canInstallPwa: true, isIosInstallHint: false,
  testVoice() {}, installPwa() {},
  localUi: {}, setLocalUi() {}, unlockAudio() {}, notify() {}, send() {},
  copyText() {}, openDisplayTab() {}, leaveRoom() {}, setVoiceHostEnabled() {},
  getJoinUrl: (c) => `https://play.moonveil.app/?room=${c}`,
});
if (!elLobby.innerHTML.includes("btn-test-voice") || !elLobby.innerHTML.includes("屏幕常亮已激活") || !elLobby.innerHTML.includes("data-install-pwa")) {
  throw new Error("Lobby missing test-voice / wakeLockActive / install-pwa UI");
}

// 5. views_player.js Night Shield voice host hint (zero role leak!) & Host drawer
const elPlayer = makeEl();
renderPlayerGame(elPlayer, {
  state: {
    room_code: "ABCD", phase: "NIGHT_SEER", day_number: 1, night_number: 1,
    rules: { night_action_seconds: 20 },
    players: [{ seat: 1, name: "Host", alive: true, is_bot: false, connected: true }],
    self: { seat: 1, name: "Host", is_host: true, role: "villager", team: "good", alive: true, available_actions: [], private: { can_act: false } },
  },
  connectionStatus: "connected", voiceHostEnabled: true, wakeLockActive: true, audioState: { enabled: true },
  testVoice() {}, unlockAudio() {}, setVoiceHostEnabled() {}, send() {},
});
if (!elPlayer.innerHTML.includes("本机正在公放法官语音") || !elPlayer.innerHTML.includes("屏幕常亮")) {
  throw new Error("Night shield missing voice-host/wakeLock hint");
}
if (elPlayer.innerHTML.includes("预言家")) {
  throw new Error("Night shield leaked active night role!");
}

// 6. views_display.js Audio bar shows 屏幕常亮 & 测试播报
const elDisp = makeEl();
renderDisplayView(elDisp, {
  state: { room_code: "ABCD", phase: "LOBBY", player_count: 6, players: [], public_log: [], rules: {} },
  connectionStatus: "connected", audioUnlocked: true, audioState: { enabled: true },
  wakeLockActive: true, testVoice() {}, getJoinUrl: (c) => `https://play.moonveil.app/?room=${c}`,
});
if (!elDisp.innerHTML.includes("屏幕常亮") || !elDisp.innerHTML.includes("测试播报")) {
  throw new Error("Display audio bar missing wakeLock / testVoice UI");
}

// 7. app.js Service Worker registers even when document.readyState === "complete"
await import("./static/js/app.js");
if (swRegistered !== "/sw.js") {
  throw new Error("app.js failed to register /sw.js when document.readyState === 'complete' (swRegistered=" + swRegistered + ")");
}

// 8. icons.js cardArtUrl & HERO_BG_URL
const { cardArtUrl, HERO_BG_URL } = await import("./static/js/icons.js");
if (HERO_BG_URL !== "/static/img/hero-bg.jpg") throw new Error("Bad HERO_BG_URL: " + HERO_BG_URL);
for (const r of ["werewolf", "wolf_king", "white_wolf_king", "seer", "witch", "hunter", "guard", "idiot", "villager"]) {
  if (cardArtUrl(r) !== `/static/img/cards/${r}.jpg`) throw new Error("Bad cardArtUrl for " + r);
}
if (cardArtUrl(null) !== "/static/img/cards/back.jpg" || cardArtUrl("bogus") !== "/static/img/cards/back.jpg") {
  throw new Error("cardArtUrl fallback broken");
}

// 9. audio.js neural personas, macOS voice switch (V4), ambient ducking + stopSpeech unduck (V5), shot SFX, testVoice URL
let capturedAudioSrcs = [];
globalThis.Audio = class FakeAudio {
  constructor() { this._listeners = {}; this.volume = 1; }
  addEventListener(ev, fn) { this._listeners[ev] = fn; }
  play() {
    capturedAudioSrcs.push(this.src);
    if (this._listeners.ended) setTimeout(() => this._listeners.ended(), 0);
    return Promise.resolve();
  }
  pause() {}
};
const store = {};
globalThis.localStorage = {
  getItem(k) { return Object.prototype.hasOwnProperty.call(store, k) ? store[k] : null; },
  setItem(k, v) { store[k] = String(v); },
  removeItem(k) { delete store[k]; },
};
const aud2 = new JudgeAudio({ enabled: true });
aud2.unlock();
aud2.configureServerTts({
  available: true,
  engine: "edge_tts",
  voice: "yunjian",
  voices: ["yunjian", "yunxi", "xiaoxiao", "yunyang"],
  personas: [
    { id: "yunjian", label: "暗夜低沉男声 · 云健", style: "沉稳" },
    { id: "xiaoxiao", label: "冷艳女法官 · 晓晓", style: "清冷" },
  ],
});
if (!aud2.getState().serverTtsEnabled || aud2.getState().voice !== "yunjian") {
  throw new Error("configureServerTts did not enable server TTS with yunjian");
}
aud2.setVoice("xiaoxiao");
if (aud2.getState().voice !== "xiaoxiao" || store["moonveil_voice_persona"] !== "xiaoxiao") {
  throw new Error("setVoice did not update & persist xiaoxiao");
}
capturedAudioSrcs = [];
aud2.testVoice();
await Promise.resolve();
if (!capturedAudioSrcs.some((u) => u.includes("/api/tts?") && u.includes("voice=xiaoxiao"))) {
  throw new Error("testVoice did not pass persona voice=xiaoxiao: " + JSON.stringify(capturedAudioSrcs));
}
// V4: switching to macos_say backend must NOT keep invalid saved "xiaoxiao" voice!
aud2.configureServerTts({
  available: true,
  engine: "macos_say",
  voice: "Tingting",
  voices: ["Tingting", "Meijia"],
  personas: [],
});
if (aud2.getState().voice !== "Tingting") {
  throw new Error("V4: macos_say kept invalid saved edge persona voice=" + aud2.getState().voice);
}
// V5: ambient ducking during speech & unducking on stopSpeech() + shot SFX
aud2.setAmbient("rain");
aud2._setAmbientDucked(true);
aud2.stopSpeech();
if (aud2._ambientDucked) {
  throw new Error("V5: stopSpeech() left ambient ducked!");
}
aud2.playCue("shot", true);

// 10. V1: views_player.js Tarot card must put .tarot-face-art on <img>, NOT on .tarot-face <div>!
const elTarot = makeEl();
renderPlayerGame(elTarot, {
  state: {
    room_code: "ABCD", phase: "ROLE_REVEAL", day_number: 0, night_number: 0,
    rules: {},
    players: [{ seat: 1, name: "Host", alive: true, is_bot: false, connected: true, role_confirmed: false }],
    self: { seat: 1, name: "Host", is_host: true, role: "seer", team: "good", alive: true, role_confirmed: false, available_actions: ["confirm_role"], private: { can_act: false } },
  },
  connectionStatus: "connected", voiceHostEnabled: false, audioState: {}, send() {},
});
if (elTarot.innerHTML.includes("tarot-back tarot-face-art") || elTarot.innerHTML.includes("tarot-front tarot-face-art")) {
  throw new Error("V1: .tarot-face-art must be on <img>, not on .tarot-face <div>!");
}
if (!elTarot.innerHTML.includes('class="tarot-face-art"') || !elTarot.innerHTML.includes("/static/img/cards/seer.jpg")) {
  throw new Error("V1: Tarot <img> missing class='tarot-face-art' or seer artwork");
}

// 11. V2: Phase curtain classes match components.css & views_display.js .seat-art-badge zero-leak check
renderPlayerGame(elTarot, {
  state: {
    room_code: "ABCD", phase: "HUNTER_SHOOT", day_number: 1, night_number: 1,
    rules: {},
    players: [{ seat: 1, name: "Host", alive: false, is_bot: false, connected: true, revealed_role: "hunter" }],
    self: { seat: 1, name: "Host", is_host: true, role: "hunter", team: "good", alive: false, available_actions: ["shoot"], private: { can_act: true, valid_targets: [] } },
  },
  connectionStatus: "connected", voiceHostEnabled: false, audioState: {}, send() {},
});
if (!elTarot.innerHTML.includes("phase-curtain is-danger") || !elTarot.innerHTML.includes("phase-curtain-sub")) {
  throw new Error("V2: views_player.js phase curtain classes do not match components.css");
}

// Display seat-art-badge ONLY renders for revealed_role before GAME_OVER (never for secret unrevealed roles!)
const elDisp2 = makeEl();
renderDisplayView(elDisp2, {
  state: {
    room_code: "ABCD", phase: "DAY_SPEECH", day_number: 1, night_number: 1, player_count: 6,
    players: [
      { seat: 1, name: "SecretWolf", alive: true, revealed_role: null, role: null, team: null },
      { seat: 2, name: "FlippedIdiot", alive: true, idiot_flipped: true, revealed_role: "idiot", role: null, team: null },
    ],
    public_log: [], rules: {},
  },
  connectionStatus: "connected", audioUnlocked: true, audioState: { enabled: true },
  ttsPersonas: [{ id: "yunjian", label: "暗夜低沉男声 · 云健", style: "沉稳" }],
  selectedVoice: "yunjian", setSelectedVoice() {},
  wakeLockActive: true, testVoice() {}, getJoinUrl: (c) => `https://play.moonveil.app/?room=${c}`,
});
if (!elDisp2.innerHTML.includes("/static/img/cards/idiot.jpg") || !elDisp2.innerHTML.includes("seat-art-badge")) {
  throw new Error("Display missing seat-art-badge for publicly revealed idiot");
}
if (elDisp2.innerHTML.includes("/static/img/cards/werewolf.jpg") || elDisp2.innerHTML.includes("/static/img/cards/back.jpg")) {
  throw new Error("Display leaked artwork for unrevealed player!");
}
if (!elDisp2.innerHTML.includes("暗夜低沉男声")) {
  throw new Error("Display audio bar missing persona selector");
}

// Display GAME_OVER renders replay-card-grid with artwork
renderDisplayView(elDisp2, {
  state: {
    room_code: "ABCD", phase: "GAME_OVER", winner: "good", win_reason: "好人胜", player_count: 6,
    players: [{ seat: 1, name: "P1", alive: true, role: "seer", team: "good" }],
    replay_log: [{ seq: 1, day: 1, night: 1, phase: "GAME_OVER", kind: "gameover", summary: "好人胜" }],
    public_log: [], rules: {},
  },
  connectionStatus: "connected", audioUnlocked: true, audioState: { enabled: true },
  getJoinUrl: (c) => `https://play.moonveil.app/?room=${c}`,
});
if (!elDisp2.innerHTML.includes("replay-card-grid") || !elDisp2.innerHTML.includes("/static/img/cards/seer.jpg")) {
  throw new Error("Display GAME_OVER missing illustrated Tarot replay gallery");
}
if (!elDisp2.innerHTML.includes("phase-curtain is-victory") || !elDisp2.innerHTML.includes("phase-curtain-sub")) {
  throw new Error("V2: views_display.js GAME_OVER phase curtain classes mismatch components.css");
}

// Lobby Landing hero-stage & hero-fan + Lobby voice-studio personas
if (!elLand.innerHTML.includes("hero-stage") || !elLand.innerHTML.includes("hero-fan")) {
  throw new Error("Landing missing hero-stage / hero-fan");
}
const elLobbyStudio = makeEl();
renderLobby(elLobbyStudio, {
  state: {
    room_code: "ABCD", preset_id: "6p_starter", player_count: 6,
    role_counts: { werewolf: 2, villager: 2, seer: 1, hunter: 1 },
    rules: { win_mode: "side", sheriff_enabled: false, ambient_noise: "rain" },
    players: [{ seat: 1, name: "Host", is_host: true, is_bot: false, connected: true, alive: true }],
    self: { is_host: true, seat: 1 },
  },
  serverInfo: null, connectionStatus: "connected", voiceHostEnabled: true,
  wakeLockActive: true, canInstallPwa: false, isIosInstallHint: false,
  ttsPersonas: [{ id: "yunjian", label: "暗夜低沉男声 · 云健", style: "沉稳" }],
  selectedVoice: "yunjian", setSelectedVoice() {},
  testVoice() {}, installPwa() {},
  localUi: {}, setLocalUi() {}, unlockAudio() {}, notify() {}, send() {},
  copyText() {}, openDisplayTab() {}, leaveRoom() {}, setVoiceHostEnabled() {},
  getJoinUrl: (c) => `https://play.moonveil.app/?room=${c}`,
});
if (!elLobbyStudio.innerHTML.includes("voice-studio") || !elLobbyStudio.innerHTML.includes("暗夜低沉男声")) {
  throw new Error("Lobby missing voice-studio persona pills");
}

print("JSC_CLOUD_MOBILE_OK");
"""
        proc = subprocess.run(
            [str(JSC_BIN), "-m", "-e", script],
            cwd=str(PROJECT_ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(
            proc.returncode,
            0,
            f"JSC mobile reliability suite failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
        )
        self.assertIn("JSC_CLOUD_MOBILE_OK", proc.stdout)


class TestNeuralTTSAndArtwork(unittest.IsolatedAsyncioTestCase):
    async def test_mocked_edge_tts_personas_cache_prewarm_and_http_mpeg(self) -> None:
        calls: list = []
        fail_once = {"flag": True}

        class FakeCommunicate:
            def __init__(self, text: str, voice: str, rate: str = "+0%", pitch: str = "+0Hz") -> None:
                self.text = text
                self.voice = voice
                self.rate = rate
                self.pitch = pitch
                calls.append((text, voice, rate, pitch))

            async def stream(self):
                if self.text == "FAIL_TRANSIENT" and fail_once["flag"]:
                    fail_once["flag"] = False
                    raise RuntimeError("transient network hiccup")
                payload = f"ID3-MP3:{self.voice}:{self.rate}:{self.pitch}:{self.text}".encode("utf-8")
                yield {"type": "audio", "data": payload[:12]}
                yield {"type": "WordBoundary", "data": b""}
                yield {"type": "audio", "data": payload[12:]}

        fake_edge = types.SimpleNamespace(Communicate=FakeCommunicate)

        with tempfile.TemporaryDirectory(prefix="moonveil_tts_test_") as tmp_dir:
            with mock.patch.object(tts_mod, "edge_tts", fake_edge):
                tts = JudgeTTS(disk_cache_dir=Path(tmp_dir))
                self.assertTrue(tts.available)
                self.assertEqual(tts.engine, "edge_tts")
                status = tts.status()
                self.assertEqual(status["engine"], "edge_tts")
                self.assertEqual(status["voice"], "yunjian")
                self.assertEqual({p["id"] for p in status["personas"]}, set(VOICE_PERSONAS.keys()))

                # 1. All 4 personas synthesize MP3 with audio/mpeg
                for pid, meta in VOICE_PERSONAS.items():
                    data, mime = await tts.synthesize_with_type("天黑请闭眼", voice=pid)
                    self.assertEqual(mime, "audio/mpeg")
                    self.assertIn(meta["voice"].encode("utf-8"), data)
                    self.assertIn(meta["pitch"].encode("utf-8"), data)

                # 2. Rate clamping & invalid voice 400
                data_fast, _ = await tts.synthesize_with_type("加速测试", voice="yunjian", rate=999)
                self.assertIn(b"+19%", data_fast)
                with self.assertRaises(TTSError) as ctx:
                    await tts.synthesize_with_type("测试", voice="not_a_voice")
                self.assertEqual(ctx.exception.status_code, 400)

                # 3. In-memory LRU cache hit avoids re-calling edge_tts
                before_calls = len(calls)
                data_cached, mime_cached = await tts.synthesize_with_type("天黑请闭眼", voice="yunjian")
                self.assertEqual(mime_cached, "audio/mpeg")
                self.assertEqual(len(calls), before_calls)

                # 4. Cross-instance disk cache hit avoids re-calling edge_tts
                tts2 = JudgeTTS(disk_cache_dir=Path(tmp_dir))
                data_disk, mime_disk = await tts2.synthesize_with_type("天黑请闭眼", voice="yunjian")
                self.assertEqual(data_disk, data_cached)
                self.assertEqual(mime_disk, "audio/mpeg")
                self.assertEqual(len(calls), before_calls)

                # 5. Resilient prewarm swallows transient errors & warms PREWARM_PHRASES
                warmed = await tts.prewarm(["FAIL_TRANSIENT", PREWARM_PHRASES[0], PREWARM_PHRASES[1]])
                self.assertEqual(warmed, 2)

                # 6. Live HTTP /api/tts serves audio/mpeg + Cache-Control: public, max-age=86400
                #    AND all 11 static/img/*.jpg artworks serve 200 OK image/jpeg!
                server = WerewolfServer(host="127.0.0.1", port=0, tts=tts, tick_interval=0.2)
                await server.start()
                try:
                    st, hdrs, body = await http_request(
                        "127.0.0.1",
                        server.port,
                        "GET",
                        "/api/tts?text=%E5%A4%A9%E9%BB%91%E8%AF%B7%E9%97%AD%E7%9C%BC&voice=xiaoxiao",
                    )
                    self.assertEqual(st, 200)
                    self.assertEqual(hdrs.get("content-type"), "audio/mpeg")
                    self.assertIn("max-age=86400", hdrs.get("cache-control", ""))
                    self.assertIn(b"zh-CN-XiaoxiaoNeural", body)

                    for img_path in (
                        "/static/img/hero-bg.jpg",
                        "/static/img/cards/back.jpg",
                        "/static/img/cards/werewolf.jpg",
                        "/static/img/cards/wolf_king.jpg",
                        "/static/img/cards/white_wolf_king.jpg",
                        "/static/img/cards/seer.jpg",
                        "/static/img/cards/witch.jpg",
                        "/static/img/cards/hunter.jpg",
                        "/static/img/cards/guard.jpg",
                        "/static/img/cards/idiot.jpg",
                        "/static/img/cards/villager.jpg",
                    ):
                        st_i, hdrs_i, raw_i = await http_request("127.0.0.1", server.port, "GET", img_path)
                        self.assertEqual(st_i, 200, f"Failed serving {img_path}")
                        self.assertEqual(hdrs_i.get("content-type"), "image/jpeg")
                        self.assertTrue(raw_i.startswith(b"\xff\xd8\xff"))
                finally:
                    await server.stop()


if __name__ == "__main__":
    unittest.main()
