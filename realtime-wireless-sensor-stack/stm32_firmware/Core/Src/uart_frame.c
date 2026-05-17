/**
 * uart_frame.c — Frame encoder + byte-by-byte decoder state machine
 *
 * Designed for STM32 UART RX interrupt / DMA half-transfer callback.
 * Feed each received byte into frame_parser_feed(); it returns
 * PARSE_RESULT_COMPLETE when a full, CRC-verified frame is ready.
 */
#include "uart_frame.h"
#include "crc16.h"
#include <string.h>

/* ── Encoder ──────────────────────────────────────────────────────────── */

size_t frame_encode(const uart_frame_t *frame, uint8_t *buf)
{
    if (frame->len > FRAME_MAX_PAYLOAD) return 0;

    size_t idx = 0;

    buf[idx++] = FRAME_SOF0;
    buf[idx++] = FRAME_SOF1;
    buf[idx++] = (uint8_t)(frame->len & 0xFF);
    buf[idx++] = (uint8_t)(frame->len >> 8);
    buf[idx++] = (uint8_t)(frame->seq & 0xFF);
    buf[idx++] = (uint8_t)(frame->seq >> 8);
    buf[idx++] = (uint8_t)frame->cmd;
    memcpy(&buf[idx], frame->data, frame->len);
    idx += frame->len;

    /* CRC covers LEN + SEQ + CMD + DATA */
    uint16_t crc = crc16_compute(&buf[FRAME_OFF_LEN], 5 + frame->len);
    buf[idx++] = (uint8_t)(crc & 0xFF);
    buf[idx++] = (uint8_t)(crc >> 8);

    return idx;   /* total bytes written */
}

/* ── Decoder ──────────────────────────────────────────────────────────── */

void frame_parser_init(frame_parser_t *p)
{
    memset(p, 0, sizeof(*p));
    p->state = PARSE_WAIT_SOF0;
}

parse_result_t frame_parser_feed(frame_parser_t *p, uint8_t byte)
{
    switch (p->state) {

    case PARSE_WAIT_SOF0:
        if (byte == FRAME_SOF0) p->state = PARSE_WAIT_SOF1;
        break;

    case PARSE_WAIT_SOF1:
        p->state = (byte == FRAME_SOF1) ? PARSE_LEN_LO : PARSE_WAIT_SOF0;
        break;

    case PARSE_LEN_LO:
        p->frame.len = byte;
        p->state     = PARSE_LEN_HI;
        break;

    case PARSE_LEN_HI:
        p->frame.len |= (uint16_t)(byte << 8);
        if (p->frame.len > FRAME_MAX_PAYLOAD) {
            p->state = PARSE_WAIT_SOF0;
            return PARSE_RESULT_ERROR_LEN;
        }
        p->state = PARSE_SEQ_LO;
        break;

    case PARSE_SEQ_LO:
        p->frame.seq = byte;
        p->state     = PARSE_SEQ_HI;
        break;

    case PARSE_SEQ_HI:
        p->frame.seq |= (uint16_t)(byte << 8);
        p->state      = PARSE_CMD;
        break;

    case PARSE_CMD:
        p->frame.cmd     = (frame_cmd_t)byte;
        p->bytes_received = 0;
        p->state = (p->frame.len > 0) ? PARSE_DATA : PARSE_CRC_LO;
        break;

    case PARSE_DATA:
        p->frame.data[p->bytes_received++] = byte;
        if (p->bytes_received >= p->frame.len) p->state = PARSE_CRC_LO;
        break;

    case PARSE_CRC_LO:
        p->rx_crc = byte;
        p->state  = PARSE_CRC_HI;
        break;

    case PARSE_CRC_HI: {
        p->rx_crc |= (uint16_t)(byte << 8);

        /* Reconstruct the bytes CRC was computed over: LEN(2)+SEQ(2)+CMD(1)+DATA */
        uint8_t header[5] = {
            (uint8_t)(p->frame.len & 0xFF), (uint8_t)(p->frame.len >> 8),
            (uint8_t)(p->frame.seq & 0xFF), (uint8_t)(p->frame.seq >> 8),
            (uint8_t)p->frame.cmd
        };
        uint16_t crc = crc16_compute(header, 5);
        crc = 0xFFFF; /* restart — compute properly in one pass */

        uint8_t tmp[5 + FRAME_MAX_PAYLOAD];
        tmp[0] = (uint8_t)(p->frame.len & 0xFF);
        tmp[1] = (uint8_t)(p->frame.len >> 8);
        tmp[2] = (uint8_t)(p->frame.seq & 0xFF);
        tmp[3] = (uint8_t)(p->frame.seq >> 8);
        tmp[4] = (uint8_t)p->frame.cmd;
        memcpy(&tmp[5], p->frame.data, p->frame.len);

        crc = crc16_compute(tmp, 5 + p->frame.len);

        p->state = PARSE_WAIT_SOF0;
        if (crc == p->rx_crc) return PARSE_RESULT_COMPLETE;
        return PARSE_RESULT_ERROR_CRC;
    }

    default:
        p->state = PARSE_WAIT_SOF0;
        break;
    }

    return PARSE_RESULT_INCOMPLETE;
}
