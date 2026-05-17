/**
 * main.c — ESP32 WiFi Gateway Firmware (ESP-IDF v5.x)
 *
 * Tasks:
 *   uart_rx_task  — receives bytes from STM32, feeds frame parser
 *   tcp_tx_task   — sends complete frames over TCP to Python host
 *   ack_tx_task   — sends ACK/NACK back to STM32 via UART
 *
 * Config via menuconfig:  Component config → Sensor Stack Config
 *   CONFIG_WIFI_SSID, CONFIG_WIFI_PASSWORD, CONFIG_HOST_IP, CONFIG_HOST_PORT
 */

#include <stdio.h>
#include <string.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/queue.h"
#include "driver/uart.h"
#include "esp_log.h"
#include "wifi_manager.h"
#include "tcp_client.h"
#include "frame_parser.h"

static const char *TAG = "GATEWAY";

#define UART_PORT        UART_NUM_2
#define UART_BAUD        921600
#define UART_TX_PIN      17
#define UART_RX_PIN      16
#define UART_BUF_SIZE    1024

#define FRAME_QUEUE_LEN  8

/* Queue: complete frames from UART task → TCP task */
static QueueHandle_t frame_queue;

/* Queue: ACK/NACK responses → UART TX task */
static QueueHandle_t ack_queue;

/* ── UART init ──────────────────────────────────────────────────────── */
static void uart_init(void)
{
    uart_config_t cfg = {
        .baud_rate  = UART_BAUD,
        .data_bits  = UART_DATA_8_BITS,
        .parity     = UART_PARITY_DISABLE,
        .stop_bits  = UART_STOP_BITS_1,
        .flow_ctrl  = UART_HW_FLOWCTRL_DISABLE,
    };
    uart_driver_install(UART_PORT, UART_BUF_SIZE, UART_BUF_SIZE, 0, NULL, 0);
    uart_param_config(UART_PORT, &cfg);
    uart_set_pin(UART_PORT, UART_TX_PIN, UART_RX_PIN, UART_PIN_NO_CHANGE, UART_PIN_NO_CHANGE);
}

/* ── Task: receive bytes from STM32, parse frames ───────────────────── */
static void uart_rx_task(void *arg)
{
    frame_parser_t parser;
    frame_parser_init(&parser);

    uint8_t byte;
    while (1) {
        int len = uart_read_bytes(UART_PORT, &byte, 1, pdMS_TO_TICKS(10));
        if (len != 1) continue;

        parse_result_t result = frame_parser_feed(&parser, byte);

        if (result == PARSE_RESULT_COMPLETE) {
            /* Deep-copy complete frame onto heap and enqueue */
            uart_frame_t *f = malloc(sizeof(uart_frame_t));
            if (f) {
                memcpy(f, &parser.frame, sizeof(uart_frame_t));
                if (xQueueSend(frame_queue, &f, 0) != pdTRUE) {
                    ESP_LOGW(TAG, "Frame queue full — dropping SEQ %u", f->seq);
                    free(f);
                }
            }

            /* Send ACK back to STM32 */
            uint8_t ack_cmd = CMD_ACK;
            xQueueSend(ack_queue, &parser.frame.seq, 0);

        } else if (result == PARSE_RESULT_ERROR_CRC) {
            ESP_LOGW(TAG, "CRC error — sending NACK");
            uint16_t nack_seq = 0xFFFF;
            xQueueSend(ack_queue, &nack_seq, 0);
        }
    }
}

/* ── Task: send ACK/NACK to STM32 via UART ─────────────────────────── */
static void ack_tx_task(void *arg)
{
    uart_frame_t  ack_frame;
    uint8_t       raw[FRAME_MAX_TOTAL];
    uint16_t      seq;

    while (1) {
        if (xQueueReceive(ack_queue, &seq, portMAX_DELAY) == pdTRUE) {
            ack_frame.seq = seq;
            ack_frame.cmd = (seq == 0xFFFF) ? CMD_NACK : CMD_ACK;
            ack_frame.len = 0;
            size_t n = frame_encode(&ack_frame, raw);
            uart_write_bytes(UART_PORT, (char *)raw, n);
        }
    }
}

/* ── Task: forward frames over TCP ─────────────────────────────────── */
static void tcp_tx_task(void *arg)
{
    /* Wait until WiFi is up */
    wifi_wait_connected();
    ESP_LOGI(TAG, "WiFi connected — connecting to host TCP server");

    while (1) {
        int sock = tcp_connect(CONFIG_HOST_IP, CONFIG_HOST_PORT);
        if (sock < 0) {
            ESP_LOGE(TAG, "TCP connect failed, retrying in 2s");
            vTaskDelay(pdMS_TO_TICKS(2000));
            continue;
        }
        ESP_LOGI(TAG, "TCP connected to %s:%d", CONFIG_HOST_IP, CONFIG_HOST_PORT);

        uart_frame_t *frame;
        uint8_t raw[FRAME_MAX_TOTAL];

        while (1) {
            if (xQueueReceive(frame_queue, &frame, pdMS_TO_TICKS(100)) == pdTRUE) {
                size_t n = frame_encode(frame, raw);
                free(frame);

                if (tcp_send(sock, raw, n) < 0) {
                    ESP_LOGW(TAG, "TCP send failed — reconnecting");
                    break;
                }
            }
        }
        tcp_close(sock);
    }
}

/* ── App entry ───────────────────────────────────────────────────────── */
void app_main(void)
{
    ESP_LOGI(TAG, "Sensor Gateway starting");

    uart_init();
    wifi_manager_init(CONFIG_WIFI_SSID, CONFIG_WIFI_PASSWORD);

    frame_queue = xQueueCreate(FRAME_QUEUE_LEN, sizeof(uart_frame_t *));
    ack_queue   = xQueueCreate(FRAME_QUEUE_LEN, sizeof(uint16_t));

    xTaskCreate(uart_rx_task, "uart_rx", 4096, NULL, 10, NULL);
    xTaskCreate(ack_tx_task,  "ack_tx",  2048, NULL,  9, NULL);
    xTaskCreate(tcp_tx_task,  "tcp_tx",  4096, NULL,  8, NULL);
}
