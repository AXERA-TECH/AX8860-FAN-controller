#ifndef FAN_FRAMES_H
#define FAN_FRAMES_H

#include <stdint.h>

#define FAN_FRAME_COUNT               25U
#define FAN_FRAME_WIDTH               48U
#define FAN_FRAME_HEIGHT              48U
#define FAN_FRAME_ROW_BYTES           6U
#define FAN_FRAME_BYTES               288U

extern const uint8_t FanFrames[FAN_FRAME_COUNT][FAN_FRAME_BYTES];

#endif
