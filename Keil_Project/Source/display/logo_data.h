#ifndef LOGO_DATA_H
#define LOGO_DATA_H

#include <stdint.h>

#define LOGO_WIDTH                    64U
#define LOGO_HEIGHT                   13U
#define LOGO_ROW_BYTES                8U

extern const uint8_t LogoBitmap[LOGO_ROW_BYTES * LOGO_HEIGHT];

#endif
