"""SmartPick 本机演示服务。Python 3.10+，仅使用标准库。"""
import argparse
import asyncio
import base64
import hashlib
import json
import struct
import webbrowser
from uuid import uuid4
from pathlib import Path
from smartpick import BAUD, Master

ROOT = Path(__file__).resolve().parent
ASSETS = {"/": ("index.html", "text/html"), "/style.css": ("style.css", "text/css"),
          "/app.js": ("app.js", "text/javascript")}
GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def encode(data, opcode=1):
    size = len(data)
    length = (bytes([size]) if size < 126 else
              b"\x7e" + struct.pack(">H", size) if size < 65536 else
              b"\x7f" + struct.pack(">Q", size))
    return bytes([128 | opcode]) + length + data


async def receive(reader, tag):
    # 本地页面仅发送单帧、带掩码、最多 1 KiB 的 JSON 指令。
    size = (await reader.readexactly(1))[0]
    if tag not in (0x81, 0x88, 0x89, 0x8a) or not size & 128:
        raise ValueError("帧格式错误")
    size &= 127
    if size == 126:
        size = int.from_bytes(await reader.readexactly(2), "big")
    elif size == 127:
        raise ValueError("指令过长")
    if size > 1024 or (tag != 0x81 and size > 125):
        raise ValueError("指令过长")
    key = await reader.readexactly(4)
    payload = await reader.readexactly(size)
    return tag, bytes(v ^ key[i % 4] for i, v in enumerate(payload))


class App:
    def __init__(self, port, baud=BAUD):
        self.host = f"127.0.0.1:{port}"
        self.master = Master(baud)
        self.session = uuid4().hex
        self.task = 0
        self.wake = asyncio.Event()

    def apply(self, cmd):
        if not isinstance(cmd, dict):
            raise ValueError("无效操作")
        if cmd.get("session") != self.session or cmd.get("task") != self.task:
            raise ValueError("工位已切换任务，请核对当前配方后再操作")
        op = cmd.get("op")
        self.master.action(op, cmd.get("i", 0), cmd.get("value"))
        if op == "reset":
            self.session = uuid4().hex
        if op in ("product", "start", "finish", "cancel", "reset"):
            self.task += 1
        self.wake.set()

    async def poll(self):
        while True:
            self.wake.clear()
            try:
                await asyncio.wait_for(self.wake.wait(), self.master.cycle / 1000)
            except asyncio.TimeoutError:
                self.master.poll()

    async def stream(self, reader, writer):
        last, message = -1, ""
        while True:
            if last != (self.session, self.master.rounds) or message:
                last = (self.session, self.master.rounds)
                state = self.master.snapshot()
                state.update(message=message, session=self.session, task=self.task)
                message = ""
                writer.write(encode(json.dumps(state, ensure_ascii=False, separators=(",", ":")).encode()))
                await asyncio.wait_for(writer.drain(), 5)
            try:
                tag = (await asyncio.wait_for(reader.readexactly(1), 0.065))[0]
            except asyncio.TimeoutError:
                continue
            tag, payload = await asyncio.wait_for(receive(reader, tag), 5)
            if tag == 0x88:
                writer.write(encode(b"", 8))
                break
            if tag == 0x89:
                writer.write(encode(payload, 10))
            if tag != 0x81:
                continue
            try:
                self.apply(json.loads(payload))
                last = -1
            except (ValueError, TypeError) as ex:
                message = str(ex)

    async def handle(self, reader, writer):
        try:
            header = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 5)
            first, *lines = header.decode("latin1").split("\r\n")
            method, path, _ = first.split()
            h = {k.lower(): v.strip() for k, v in (line.split(":", 1) for line in lines if ":" in line)}
            if method != "GET" or h.get("host") != self.host:
                return
            if (path == "/ws" and h.get("upgrade", "").lower() == "websocket"
                    and h.get("origin") == "http://" + self.host and h.get("sec-websocket-version") == "13"):
                key = h["sec-websocket-key"] + GUID
                accept = base64.b64encode(hashlib.sha1(key.encode()).digest()).decode()
                writer.write(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n"
                              f"Connection: Upgrade\r\nSec-WebSocket-Accept: {accept}\r\n\r\n").encode())
                await self.stream(reader, writer)
            elif path == "/records.json":
                m = self.master
                data = json.dumps(dict(simulation=True, baud=m.bus.baud, session=self.session,
                                       time_ms=round(m.bus.now), jobs=m.jobs, events=m.events),
                                  ensure_ascii=False, indent=2).encode()
                writer.write(("HTTP/1.1 200 OK\r\nContent-Type: application/json; charset=utf-8\r\n"
                              "Content-Disposition: attachment; filename=SmartPick-records.json\r\n"
                              f"Content-Length: {len(data)}\r\nCache-Control: no-store\r\n"
                              "Connection: close\r\n\r\n").encode() + data)
            elif path in ASSETS:
                filename, mime = ASSETS[path]
                data = (ROOT / filename).read_bytes()
                writer.write((f"HTTP/1.1 200 OK\r\nContent-Type: {mime}; charset=utf-8\r\n"
                              f"Content-Length: {len(data)}\r\nCache-Control: no-store\r\n"
                              "Connection: close\r\n\r\n").encode() + data)
            else:
                writer.write(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\n\r\n")
            await writer.drain()
        except (OSError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, asyncio.TimeoutError,
                ValueError, KeyError):
            pass
        finally:
            writer.close()


async def run(port, browser, baud):
    app = App(port, baud)
    switched_port = False
    try:
        server = await asyncio.start_server(app.handle, "127.0.0.1", port, limit=8192)
    except OSError as ex:
        # Windows reports WSAEADDRINUSE as winerror 10048.  Linux and macOS
        # use errno 98 and 48 respectively.  A previous demo process is easy
        # to leave running after closing the browser, so fall back to an OS-
        # assigned free port instead of showing a traceback on double-click.
        in_use = (getattr(ex, "winerror", None) == 10048
                  or getattr(ex, "errno", None) in (48, 98, 10048))
        if not in_use:
            raise
        server = await asyncio.start_server(app.handle, "127.0.0.1", 0, limit=8192)
        switched_port = True
    actual_port = server.sockets[0].getsockname()[1]
    app.host = f"127.0.0.1:{actual_port}"
    if switched_port:
        print(f"端口 {port} 已被占用，已自动切换到 {actual_port}", flush=True)
    url = "http://" + app.host
    print(f"SmartPick 本地仿真  {url}   按 Ctrl+C 停止", flush=True)
    if browser:
        webbrowser.open(url)
    async with server:
        await app.poll()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--baud", type=int, choices=(9600, 19200), default=BAUD)
    parser.add_argument("--open", action="store_true")
    args = parser.parse_args()
    try:
        asyncio.run(run(args.port, args.open, args.baud))
    except KeyboardInterrupt:
        pass
