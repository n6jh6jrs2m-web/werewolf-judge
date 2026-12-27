#!/usr/bin/env python3
"""CLI launcher for the offline Chinese Werewolf Judge server.

Usage:
    python3 run.py [--host 0.0.0.0] [--port 8765] [--no-open]
"""

from __future__ import annotations

import argparse
import asyncio
import os
import signal
import sys
import webbrowser
from typing import Optional, Sequence

from backend.server import APP_VERSION, WerewolfServer


def resolve_port(cli_port: Optional[int]) -> int:
    """Resolve port: CLI --port > env PORT > env WEREWOLF_PORT > 8765."""
    if cli_port is not None:
        return int(cli_port)
    for env_key in ("PORT", "WEREWOLF_PORT"):
        raw = os.environ.get(env_key, "").strip()
        if raw:
            try:
                return int(raw)
            except ValueError:
                pass
    return 8765


def should_disable_browser(cli_no_open: bool) -> bool:
    """Auto-disable opening a local browser in cloud/headless/CI environments."""
    if cli_no_open:
        return True
    for env_key in ("PORT", "DOCKER", "CI", "RENDER"):
        if os.environ.get(env_key, "").strip():
            return True
    if sys.platform != "darwin" and not os.environ.get("DISPLAY", "").strip():
        return True
    return False


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="月帷法官 · 线下狼人杀智能法官本地/云端服务器（零依赖）",
    )
    parser.add_argument(
        "--host",
        default="0.0.0.0",
        help="监听地址（默认 0.0.0.0，允许局域网手机或云端反代接入）",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=None,
        help="监听端口（优先级：--port > PORT > WEREWOLF_PORT > 8765）",
    )
    parser.add_argument(
        "--no-open",
        action="store_true",
        help="启动后不自动打开浏览器",
    )
    return parser.parse_args(argv)


def print_banner(server: WerewolfServer) -> None:
    tts = server.tts.status()
    tts_line = (
        f"可用（macOS say · {tts['voice'] or '默认中文'}）"
        if tts["available"]
        else "不可用（将自动使用浏览器内置语音）"
    )
    primary = server.primary_url
    display_url = f"{primary}/display"
    local_url = f"http://127.0.0.1:{server.port}/"

    print()
    print("=" * 58)
    print(f"  月帷法官 · 线下狼人杀面杀智能法官  v{APP_VERSION}")
    print("=" * 58)
    print(f"  本机打开:      {local_url}")
    print(f"  玩家扫码地址:  {primary}/")
    print(f"  桌中公放大屏:  {display_url}")
    print(f"  健康检查:      {local_url}healthz")
    if len(server.lan_urls) > 1:
        print("  其他局域网地址:")
        for url in server.lan_urls[1:]:
            print(f"    - {url}/")
    print(f"  离线语音合成:  {tts_line}")
    if server.room_ttl_seconds > 0:
        print(f"  空房回收 TTL:  {int(server.room_ttl_seconds)} 秒")
    print("-" * 58)
    print("  提示: 现场无 Wi-Fi 时，由任意一台手机开启个人热点，")
    print("        电脑与其他玩家连入同一热点即可 100% 离线开局。")
    print("  按 Ctrl+C 停止服务。")
    print("=" * 58)
    print()


async def async_main(args: argparse.Namespace) -> None:
    port = resolve_port(args.port)
    no_open = should_disable_browser(args.no_open)
    server = WerewolfServer(host=args.host, port=port)
    await server.start()
    print_banner(server)

    if not no_open:
        try:
            webbrowser.open(f"http://127.0.0.1:{server.port}/")
        except Exception:
            pass

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            pass

    try:
        await stop_event.wait()
    finally:
        print("\n正在关闭服务...")
        await server.stop()


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    try:
        asyncio.run(async_main(args))
    except KeyboardInterrupt:
        pass
    except OSError as exc:
        print(f"启动失败: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
