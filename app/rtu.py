"""阶段 1 的 CRC、帧校验与阶段 2 的寄存器协议。单位均为 0.1 g、ms。"""
import struct
from collections import deque
from statistics import median

BAUD = 19200
TIMEOUT = 100
READ, WRITE = 3, 6


def crc16(data: bytes) -> int:
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ (0xA001 if crc & 1 else 0)
    return crc


def frame(body):
    return body + crc16(body).to_bytes(2, "little")


def checked_body(packet):
    if len(packet) < 4 or crc16(packet[:-2]) != int.from_bytes(packet[-2:], "little"):
        raise ValueError("CRC 错误")
    return packet[:-2]


class Node:
    def __init__(self, addr, tare, unit, stock, full_scale=20000):
        self.addr, self.tare, self.unit = addr, tare, unit
        self.stock = stock
        self.full_scale = full_scale
        self.reg = [0] * 6
        self.samples = deque(maxlen=3)
        self.tick = 0
        self.last_contact = 0
        self.fault = ""
        self.offset = 0
        self.watchdog = False

    def invalidate(self):
        # 物料动作与下一次采样间不能沿用旧稳定标志。
        self.samples.clear()
        self.reg[1] = 0

    def sample_until(self, now):
        while self.tick * 100 <= now:
            # 可重放的采样噪声，每三个连续样本的中值为真实重量。
            noise = (-1, 0, 1)[self.tick % 3]
            if self.fault == "shake":
                noise += 50 if self.tick % 2 else -50
            value = self.tare + self.stock * self.unit + noise + self.offset
            self.samples.append(value)
            stable = len(self.samples) == 3 and max(self.samples) - min(self.samples) <= 3
            flags = {"sensor": 1, "range": 2, "cal": 4}.get(self.fault, 0)
            if min(self.samples) < 0 or max(self.samples) > min(65535, self.full_scale):
                flags |= 2
            raw = min(65535, max(0, int(median(self.samples))))
            self.reg[:3] = [raw, int(stable and not flags), flags]
            self.tick += 1
        if now - self.last_contact >= 3000:
            self.watchdog = True
            self.reg[4:6] = [4, 0]

    def reply(self, packet, now):
        self.sample_until(now)
        if self.fault == "offline":
            return None
        try:
            body = checked_body(packet)
        except ValueError:
            return None
        if body[0] != self.addr:
            return None
        fn = body[1]

        def error(code):
            return frame(bytes([self.addr, fn | 0x80, code]))

        if fn not in (READ, WRITE):
            return error(1)
        if len(body) != 6:
            return error(3)
        start, arg = struct.unpack(">HH", body[2:])
        if fn == READ:
            if not 1 <= arg <= 125:
                return error(3)
            if start + arg > 6:
                return error(2)
            payload = struct.pack(f">{arg}H", *self.reg[start:start + arg])
            result = frame(bytes([self.addr, fn, len(payload)]) + payload)
        else:
            if start not in (3, 4, 5):
                return error(2)
            if arg > (255, 4, 2)[start - 3]:
                return error(3)
            self.reg[start] = arg
            result = packet
        self.last_contact, self.watchdog = now, False
        return result


class Bus:
    """单事务串行推进仿真时钟。超时从请求发送完毕起算。"""
    def __init__(self, nodes, baud=BAUD):
        if baud not in (9600, 19200):
            raise ValueError("仿真支持 9600 或 19200 bit/s")
        self.baud = baud
        self.char = 10000 / baud  # 8N1，每字节 10 位
        self.gap = 3.5 * self.char
        self.nodes = nodes
        self.now = 0.0
        self.log = deque(maxlen=2000)
        self.recent_errors = deque(maxlen=20)
        self.total = self.errors = 0

    def exchange(self, addr, fn, start, arg):
        node = self.nodes[addr - 1]
        for attempt in (1, 2):
            t = self.now
            index = 0xffff if node.fault == "address" else start
            req = frame(struct.pack(">BBHH", addr, fn, index, arg))
            self.now += len(req) * self.char
            res = node.reply(req, self.now)
            if node.fault == "lost":
                res = None
            if res and node.fault == "crc":
                res = res[:-1] + bytes([res[-1] ^ 1])
            self.now += self.gap + len(res) * self.char if res else TIMEOUT
            error = ""
            data = ()
            try:
                if not res:
                    raise ValueError("应答超时")
                body = checked_body(res)
                if body[0] != addr:
                    raise ValueError("站址错误")
                if body[1] == fn | 0x80:
                    if len(body) != 3:
                        raise ValueError("异常帧长度错误")
                    raise ValueError(f"异常码 {body[2]:02X}")
                if body[1] != fn:
                    raise ValueError("功能码错误")
                if fn == READ:
                    if len(body) != 3 + arg * 2 or body[2] != arg * 2:
                        raise ValueError("长度错误")
                    data = struct.unpack(f">{arg}H", body[3:])
                elif req != res:
                    raise ValueError("写入回显错误")
            except ValueError as ex:
                self.errors += 1
                error = str(ex)
            self.total += 1
            self.log.append(dict(seq=self.total, time=round(t, 2), addr=addr, fn=fn,
                                 tx=req.hex(" ").upper(), rx=(res or b"").hex(" ").upper(),
                                 ms=round(self.now-t, 2), attempt=attempt, error=error,
                                 crc=None if not res else error != "CRC 错误"))
            if error:
                self.recent_errors.append(self.log[-1])
            self.now += self.gap
            if not error:
                return data
        return None
