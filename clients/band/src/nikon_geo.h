/* nikon_geo.h - Nikon Z6 BLE 2006 (time, 10B) / 2007 (location, 41B)
 * payload encoders. Pure integer logic: no heap, no OS, no float
 * arithmetic (AP ET_REL module has no libm/soft-float helpers to bind).
 * Layouts follow the stock validators (2007: 0x10529aac;
 * 2006 on air is 10B). */
#ifndef NIKON_GEO_H
#define NIKON_GEO_H

#include <stdint.h>

#define NIKON_TIME_LEN 10
#define NIKON_GEO_LEN  41

/* UTC civil time */
typedef struct {
    uint16_t year;   /* 2000..2099 for geo publish gate */
    uint8_t month, day, hour, minute, second, centisecond;
} utc_t;

/* epoch seconds (UTC) -> civil. Returns 0 ok, -1 out of range. */
int epoch_to_utc(int64_t epoch_s, uint32_t centisecond, utc_t *out);
/* civil -> epoch seconds, -1 if invalid fields. */
int64_t utc_to_epoch(const utc_t *t);

/* IEEE754 binary32 bits -> signed microdegrees (deg * 1e6), rounded.
 * Returns 0 ok, -1 for NaN/Inf/|deg|>360. Integer only. */
int f32bits_to_microdeg(uint32_t bits, int32_t *microdeg);

/* Encode one coordinate into Nikon deg/min/submin form.
 * microdeg: signed; is_lat selects N/S vs E/W and range check.
 * out4 = {deg, min, submin_hi, submin_lo}, *dir = 'N'/'S'/'E'/'W'.
 * Rounding: nearest 1e-4 minute with carry into min/deg.
 * Returns 0 ok, -1 out of range. */
int encode_coord(int32_t microdeg, int is_lat, uint8_t *dir, uint8_t out4[4]);

typedef struct {
    int32_t lat_microdeg;
    int32_t lon_microdeg;
    uint8_t satellites;      /* validator does not range-check */
    int16_t altitude_m;      /* always 0: no altitude source is used */
    utc_t   utc;             /* GPS fix time, UTC */
} geo_fix_t;

/* 2007 payload, header 0x007F, valid=1, "WGS-84". 0 ok, -1 invalid. */
int nikon_geo_encode(const geo_fix_t *fix, uint8_t out[NIKON_GEO_LEN]);

/* 2006 real-time sync payload: UTC + tz. dst_enum in {0,2,4,8,0xff}
 * (validator 0x10529991); tz_hours signed, tz_minutes 0..59.
 * The caller passes dst=0 and the band's total UTC offset.
 * 0 ok, -1 invalid. */
int nikon_time_encode(const utc_t *utc, uint8_t dst_enum,
                      int8_t tz_hours, uint8_t tz_minutes,
                      uint8_t out[NIKON_TIME_LEN]);

/* 2006 shutter code payload, earlier 2099 form, declared for
 * reference only (z6cam.c sends the fixed 2100 frame; no encoder
 * is compiled): hour = command (1 = full press),
 * minute = second = 59, tail bytes zero (dst 0 is validator-legal).
 * Must pass the stock 2006 validator so it reaches the dispatch hook. */
#define NIKON_CMD_HALF 0
#define NIKON_CMD_FULL 1
#define NIKON_CMD_RELEASE 2
int nikon_shutter_code_encode(uint8_t cmd, uint8_t out[NIKON_TIME_LEN]);

#endif
