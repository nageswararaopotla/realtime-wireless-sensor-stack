# Protocol Specification — Sensor Telemetry Frame Format

## 1. Physical Layer
| Parameter | Value |
|-----------|-------|
| Interface | UART (full-duplex) |
| Baud rate | 921,600 bps |
| Data bits | 8 |
| Parity    | None |
| Stop bits | 1 |
| Flow ctrl | None |

## 2. Frame Structure

```
Byte offset:  0     1     2-3      4-5      6       7 … (7+LEN-1)   (7+LEN) (8+LEN)
              ┌─────┬─────┬────────┬────────┬───────┬─────────────┬──────────────────┐
              │SOF0 │SOF1 │  LEN   │  SEQ   │  CMD  │   PAYLOAD   │     CRC-16       │
              │0xAA │0x55 │uint16LE│uint16LE│ uint8 │  LEN bytes  │    uint16LE      │
              └─────┴─────┴────────┴────────┴───────┴─────────────┴──────────────────┘
```

- **SOF**: Start-of-Frame magic `0xAA 0x55`
- **LEN**: Payload byte count (little-endian), max 128
- **SEQ**: Sequence number (little-endian), wraps 0 → 0xFFFF
- **CMD**: Frame type (see table below)
- **PAYLOAD**: Variable-length data
- **CRC**: CRC-16/CCITT-FALSE computed over `[LEN | SEQ | CMD | PAYLOAD]`

## 3. Command Types

| CMD  | Name      | Direction         | Description |
|------|-----------|-------------------|-------------|
| 0x01 | ADC_DATA  | STM32 → ESP32     | 8-channel ADC sample frame |
| 0x02 | ACK       | ESP32 → STM32     | Frame received and verified |
| 0x03 | NACK      | ESP32 → STM32     | CRC failure — request retransmit |
| 0x04 | HEARTBEAT | STM32 → ESP32     | Keep-alive (no payload) |
| 0x05 | RESET     | Either            | Reset sequence counter |

## 4. ADC Payload Layout (CMD=0x01, LEN=20)

```c
typedef struct __attribute__((packed)) {
    uint32_t timestamp_ms;      // HAL_GetTick() at sample time
    uint16_t channel[8];        // Raw 12-bit ADC values (0–4095)
} adc_payload_t;
```

Total: 4 + 8×2 = **20 bytes**

## 5. ARQ Mechanism (Stop-and-Wait)

```
STM32                          ESP32
  │──── [ADC_DATA, SEQ=N] ────►│
  │                             │  (CRC check)
  │◄─── [ACK,  SEQ=N]  ────────│  OK  → STM32 increments SEQ, sends next
  │◄─── [NACK, SEQ=0xFF] ──────│  ERR → STM32 retransmits same SEQ
  │                             │
  │  (no ACK within 50 ms)      │
  │──── [ADC_DATA, SEQ=N] ────►│  Timeout → retransmit (up to 5 attempts)
```

## 6. CRC-16/CCITT-FALSE Parameters

| Parameter | Value |
|-----------|-------|
| Polynomial | 0x1021 |
| Initial value | 0xFFFF |
| Input reflection | No |
| Output reflection | No |
| Final XOR | 0x0000 |

Verification string `"123456789"` → CRC = `0x29B1`
