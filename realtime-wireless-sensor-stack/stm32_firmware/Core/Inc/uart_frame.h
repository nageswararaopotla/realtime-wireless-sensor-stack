#ifndef UART_FRAME_H
#define UART_FRAME_H

#include <stdint.h>
#include <stddef.h>
#include <stdbool.h>

/* ── Frame constants ─────────────────────────────────────────────────── */
#define FRAME_SOF0           0xAAU
#define FRAME_SOF1           0x55U
#define FRAME_OVERHEAD       9U          /* SOF(2)+LEN(2)+SEQ(2)+CMD(1)+CRC(2) */
#define FRAME_MAX_PAYLOAD    128U
#define FRAME_MAX_TOTAL      (FRAME_OVERHEAD + FRAME_MAX_PAYLOAD)

/* Byte offsets inside the raw stream */
#define FRAME_OFF_SOF0       0
#define FRAME_OFF_SOF1       1
#define FRAME_OFF_LEN        2
#define FRAME_OFF_SEQ        4
#define FRAME_OFF_CMD        6
#define FRAME_OFF_DATA       7

/* ── Command types ───────────────────────────────────────────────────── */
typedef enum {
    CMD_ADC_DATA   = 0x01,
    CMD_ACK        = 0x02,
    CMD_NACK       = 0x03,
    CMD_HEARTBEAT  = 0x04,
    CMD_RESET      = 0x05,
} frame_cmd_t;

/* ── Frame descriptor ────────────────────────────────────────────────── */
typedef struct {
    uint16_t    seq;
    frame_cmd_t cmd;
    uint16_t    len;
    uint8_t     data[FRAME_MAX_PAYLOAD];
} uart_frame_t;

/* ── ADC payload (20 bytes packed) ──────────────────────────────────── */
#define ADC_CHANNELS      8U
typedef struct __attribute__((packed)) {
    uint32_t timestamp_ms;
    uint16_t channel[ADC_CHANNELS];
} adc_payload_t;

/* ── Encoder ─────────────────────────────────────────────────────────── */
size_t frame_encode(const uart_frame_t *frame, uint8_t *buf);

/* ── Decoder state machine ───────────────────────────────────────────── */
typedef enum {
    PARSE_WAIT_SOF0,
    PARSE_WAIT_SOF1,
    PARSE_LEN_LO,
    PARSE_LEN_HI,
    PARSE_SEQ_LO,
    PARSE_SEQ_HI,
    PARSE_CMD,
    PARSE_DATA,
    PARSE_CRC_LO,
    PARSE_CRC_HI,
} parse_state_t;

typedef struct {
    parse_state_t state;
    uart_frame_t  frame;
    uint16_t      rx_crc;
    uint16_t      bytes_received;
} frame_parser_t;

typedef enum {
    PARSE_RESULT_INCOMPLETE,
    PARSE_RESULT_COMPLETE,
    PARSE_RESULT_ERROR_CRC,
    PARSE_RESULT_ERROR_LEN,
} parse_result_t;

void           frame_parser_init  (frame_parser_t *p);
parse_result_t frame_parser_feed  (frame_parser_t *p, uint8_t byte);

#endif /* UART_FRAME_H */
