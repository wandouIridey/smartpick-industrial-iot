"""Modbus RTU 公共协议工具。

本模块只处理帧级逻辑和课程仿真使用的固定参数。节点、总线和主站状态
分别保留在 :mod:`rtu` 与 :mod:`smartpick` 中，便于单独测试 CRC 和帧校验。
"""

BAUD = 19200
TIMEOUT = 100
READ, WRITE = 3, 6


def crc16(data: bytes) -> int:
    """计算 Modbus RTU CRC-16，返回整数值。"""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ (0xA001 if crc & 1 else 0)
    return crc


def frame(body: bytes) -> bytes:
    """给无 CRC 的报文体追加低字节在前的 CRC。"""
    return body + crc16(body).to_bytes(2, "little")


def checked_body(packet: bytes) -> bytes:
    """校验报文长度和 CRC，并返回不含 CRC 的报文体。"""
    if len(packet) < 4 or crc16(packet[:-2]) != int.from_bytes(packet[-2:], "little"):
        raise ValueError("CRC 错误")
    return packet[:-2]
