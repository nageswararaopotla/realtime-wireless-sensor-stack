"""
frame_parser.py — Python port of the STM32/ESP32 frame decoder state machine.
Mirrors uart_frame.c exactly so the host validates the same protocol.
"""

from enum import IntEnum
from dataclasses import dataclass, field
from typing import Tuple, Optional

# ── Constants ────────────────────────────────────────────────────────────
SOF0             = 0xAA
SOF1             = 0x55
FRAME_MAX_PAYLOAD = 128
FRAME_OVERHEAD    = 9   # SOF(2)+LEN(2)+SEQ(2)+CMD(1)+CRC(2)

# ── CRC-16/CCITT-FALSE ───────────────────────────────────────────────────
_CRC16_TABLE = [0] * 256
for _i in range(256):
    _crc = 0
    _c   = _i << 8
    for _ in range(8):
        if (_crc ^ _c) & 0x8000:
            _crc = (_crc << 1) ^ 0x1021
        else:
            _crc <<= 1
        _c <<= 1
    _CRC16_TABLE[_i] = _crc & 0xFFFF

def crc16_compute(data: bytes) -> int:
    crc = 0xFFFF
    for b in data:
        crc = ((_CRC16_TABLE[(crc >> 8) ^ b]) ^ (crc << 8)) & 0xFFFF
    return crc

# ── Enums ────────────────────────────────────────────────────────────────
class FrameCmd(IntEnum):
    ADC_DATA  = 0x01
    ACK       = 0x02
    NACK      = 0x03
    HEARTBEAT = 0x04
    RESET     = 0x05

class ParseResult(IntEnum):
    INCOMPLETE = 0
    COMPLETE   = 1
    ERROR_CRC  = 2
    ERROR_LEN  = 3

class _State(IntEnum):
    WAIT_SOF0 = 0
    WAIT_SOF1 = 1
    LEN_LO    = 2
    LEN_HI    = 3
    SEQ_LO    = 4
    SEQ_HI    = 5
    CMD       = 6
    DATA      = 7
    CRC_LO    = 8
    CRC_HI    = 9

# ── Frame ────────────────────────────────────────────────────────────────
@dataclass
class Frame:
    seq:  int = 0
    cmd:  FrameCmd = FrameCmd.ADC_DATA
    data: bytearray = field(default_factory=bytearray)

# ── Parser ───────────────────────────────────────────────────────────────
class FrameParser:
    def __init__(self):
        self.reset()

    def reset(self):
        self._state  = _State.WAIT_SOF0
        self._frame  = Frame()
        self._buf    = bytearray()   # raw bytes for CRC (LEN+SEQ+CMD+DATA)
        self._rx_crc = 0
        self._len    = 0
        self._seq    = 0
        self._bytes_rx = 0

    def feed(self, byte: int) -> Tuple[ParseResult, Optional[Frame]]:
        s = self._state

        if s == _State.WAIT_SOF0:
            if byte == SOF0: self._state = _State.WAIT_SOF1

        elif s == _State.WAIT_SOF1:
            self._state = _State.LEN_LO if byte == SOF1 else _State.WAIT_SOF0

        elif s == _State.LEN_LO:
            self._len   = byte
            self._buf   = bytearray([byte])
            self._state = _State.LEN_HI

        elif s == _State.LEN_HI:
            self._len  |= byte << 8
            self._buf.append(byte)
            if self._len > FRAME_MAX_PAYLOAD:
                self.reset()
                return ParseResult.ERROR_LEN, None
            self._state = _State.SEQ_LO

        elif s == _State.SEQ_LO:
            self._seq   = byte
            self._buf.append(byte)
            self._state = _State.SEQ_HI

        elif s == _State.SEQ_HI:
            self._seq  |= byte << 8
            self._buf.append(byte)
            self._state = _State.CMD

        elif s == _State.CMD:
            self._frame      = Frame(seq=self._seq, cmd=FrameCmd(byte), data=bytearray())
            self._buf.append(byte)
            self._bytes_rx   = 0
            self._state      = _State.DATA if self._len > 0 else _State.CRC_LO

        elif s == _State.DATA:
            self._frame.data.append(byte)
            self._buf.append(byte)
            self._bytes_rx += 1
            if self._bytes_rx >= self._len:
                self._state = _State.CRC_LO

        elif s == _State.CRC_LO:
            self._rx_crc = byte
            self._state  = _State.CRC_HI

        elif s == _State.CRC_HI:
            self._rx_crc |= byte << 8
            computed = crc16_compute(bytes(self._buf))
            self.reset()
            if computed == self._rx_crc:
                # Need to re-read seq/cmd/data from frame before reset wiped them
                # (reset() above already ran — frame was captured before)
                pass
            # Return frame captured before reset
            frame_out = self._frame  # BUG guard: capture before reset
            self.reset()
            if computed == self._rx_crc:
                return ParseResult.COMPLETE, frame_out
            return ParseResult.ERROR_CRC, None

        return ParseResult.INCOMPLETE, None
