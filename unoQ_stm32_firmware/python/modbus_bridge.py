"""UNO Q Host Modbus RTU Bridge: calls STM32 `modbus_cmd` over /var/run/arduino-router.sock.

Usage examples:
  sudo python3 modbus_bridge.py read-holding 1 0 4
  sudo python3 modbus_bridge.py read-input   1 0 2
  sudo python3 modbus_bridge.py write-reg    1 0 250
  sudo python3 modbus_bridge.py read-coils   1 0 4
  sudo python3 modbus_bridge.py write-coil   1 0 1
"""

from __future__ import annotations

import os
import socket
import struct
import sys
from typing import Any

ROUTER_SOCKET_PATH = os.getenv("ARDUINO_ROUTER_SOCKET", "/var/run/arduino-router.sock")


def _pack_int(val: int) -> bytes:
    if 0 <= val <= 0x7F:
        return bytes([val])
    if val <= 0xFFFFFFFF:
        return b"\xce" + struct.pack(">I", val)
    raise ValueError(f"Unsupported integer: {val}")


def _pack_str(text: str) -> bytes:
    raw = text.encode("utf-8")
    n = len(raw)
    if n <= 31:
        return bytes([0xA0 | n]) + raw
    if n <= 0xFF:
        return b"\xd9" + bytes([n]) + raw
    if n <= 0xFFFF:
        return b"\xda" + struct.pack(">H", n) + raw
    raise ValueError(f"String too long: {n}")


def pack_rpc_request(msgid: int, method: str, arg: str) -> bytes:
    return b"\x94" + _pack_int(0) + _pack_int(msgid) + _pack_str(method) + b"\x91" + _pack_str(arg)


def _unpack_one(data: bytes, pos: int) -> tuple[Any, int]:
    b = data[pos]
    pos += 1
    if b <= 0x7F:
        return b, pos
    if b >= 0xE0:
        return b - 256, pos
    if 0x90 <= b <= 0x9F:
        arr = []
        for _ in range(b & 0x0F):
            v, pos = _unpack_one(data, pos)
            arr.append(v)
        return arr, pos
    if 0xA0 <= b <= 0xBF:
        n = b & 0x1F
        return data[pos : pos + n].decode("utf-8", errors="replace"), pos + n
    if b == 0xC0:
        return None, pos
    if b == 0xC2:
        return False, pos
    if b == 0xC3:
        return True, pos
    if b == 0xCC:
        return data[pos], pos + 1
    if b == 0xCD:
        return struct.unpack(">H", data[pos : pos + 2])[0], pos + 2
    if b == 0xCE:
        return struct.unpack(">I", data[pos : pos + 4])[0], pos + 4
    if b == 0xD9:
        n = data[pos]
        return data[pos + 1 : pos + 1 + n].decode("utf-8", errors="replace"), pos + 1 + n
    if b == 0xDA:
        n = struct.unpack(">H", data[pos : pos + 2])[0]
        return data[pos + 2 : pos + 2 + n].decode("utf-8", errors="replace"), pos + 2 + n
    raise ValueError(f"Unsupported msgpack tag 0x{b:02x}")


def call_modbus(cmd: str, timeout_sec: float = 2.0) -> str:
    frame = pack_rpc_request(1, "modbus_cmd", cmd)
    buf = bytearray()
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(timeout_sec)
        sock.connect(ROUTER_SOCKET_PATH)
        sock.sendall(frame)
        while True:
            chunk = sock.recv(4096)
            if not chunk:
                break
            buf.extend(chunk)
            try:
                msg, _ = _unpack_one(bytes(buf), 0)
                break
            except IndexError:
                continue
    if not buf:
        raise RuntimeError("Empty response from arduino-router")
    msg, _ = _unpack_one(bytes(buf), 0)
    if not isinstance(msg, list) or len(msg) < 4:
        raise RuntimeError(f"Unexpected RPC response: {msg!r}")
    _, _, err, result = msg[:4]
    if err is not None:
        raise RuntimeError(f"Router RPC error: {err}")
    return str(result)


def main(argv: list[str]) -> int:
    if len(argv) != 5:
        print("Usage: modbus_bridge.py <read-holding|read-input|write-reg|read-coils|write-coil> <slave> <addr> <count|val>")
        return 2

    op_map = {
        "read-holding": "read_holding",
        "read-input": "read_input",
        "write-reg": "write_reg",
        "read-coils": "read_coils",
        "write-coil": "write_coil",
    }
    op = op_map.get(argv[1])
    if not op:
        print(f"Unknown operation: {argv[1]}")
        return 2

    cmd = f"{op},{argv[2]},{argv[3]},{argv[4]}"
    resp = call_modbus(cmd)
    print(resp)
    return 0 if resp.startswith("OK") else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
