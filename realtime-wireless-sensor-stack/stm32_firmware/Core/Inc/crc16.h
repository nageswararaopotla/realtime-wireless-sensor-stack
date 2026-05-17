#ifndef CRC16_H
#define CRC16_H

#include <stdint.h>
#include <stddef.h>

/* CRC-16/CCITT-FALSE  |  Poly: 0x1021  |  Init: 0xFFFF  |  XorOut: 0x0000 */
uint16_t crc16_compute(const uint8_t *data, size_t len);
uint16_t crc16_update(uint16_t crc, uint8_t byte);

#endif /* CRC16_H */
