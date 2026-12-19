/* nikon_geo.c - see nikon_geo.h. Integer only. */
#include "nikon_geo.h"


/* u64 / u32 without __aeabi_uldivmod (no libgcc binding in module) */
static uint64_t div_u64_u32(uint64_t n, uint32_t d, uint32_t *rem)
{
    uint64_t q = 0;
    uint32_t r = 0;
    int i;
    for (i = 63; i >= 0; i--) {
        r = (r << 1) | (uint32_t)((n >> i) & 1);
        if (r >= d) { r -= d; q |= 1ULL << i; }
    }
    if (rem) *rem = r;
    return q;
}

static int is_leap(int y) { return (y % 4 == 0 && y % 100 != 0) || y % 400 == 0; }
static const uint8_t k_mdays[12] = {31,28,31,30,31,30,31,31,30,31,30,31};

int epoch_to_utc(int64_t epoch_s, uint32_t centisecond, utc_t *out)
{
    int64_t days, rem;
    int year, month;
    if (!out || epoch_s < 946684800LL /*2000-01-01*/ ||
        epoch_s >= 4102444800LL /*2100-01-01*/ || centisecond > 99)
        return -1;
    { uint32_t r; days = (int64_t)div_u64_u32((uint64_t)epoch_s, 86400, &r);
      rem = r; }
    /* civil-from-days (Howard Hinnant algorithm, integer form) */
    days += 719468;
    {
        int32_t dd = (int32_t)days;
        int32_t era = dd / 146097;
        int32_t doe = dd - era * 146097;
        int32_t yoe = (doe - doe/1460 + doe/36524 - doe/146096) / 365;
        int64_t y = yoe + era * 400;
        int32_t doy = doe - (365*yoe + yoe/4 - yoe/100);
        int32_t mp = (5*doy + 2) / 153;
        int64_t d = doy - (153*mp + 2)/5 + 1;
        int64_t m = mp + (mp < 10 ? 3 : -9);
        y += (m <= 2);
        year = (int)y; month = (int)m;
        out->day = (uint8_t)d;
    }
    out->year = (uint16_t)year;
    out->month = (uint8_t)month;
    out->hour = (uint8_t)(rem / 3600);
    out->minute = (uint8_t)((rem % 3600) / 60);
    out->second = (uint8_t)(rem % 60);
    out->centisecond = (uint8_t)centisecond;
    return 0;
}

int64_t utc_to_epoch(const utc_t *t)
{
    int64_t days = 0;
    int y, m;
    if (!t || t->year < 2000 || t->year > 2099 ||
        t->month < 1 || t->month > 12 || t->hour > 23 ||
        t->minute > 59 || t->second > 59)
        return -1;
    {
        int md = k_mdays[t->month - 1] +
                 (t->month == 2 && is_leap(t->year) ? 1 : 0);
        if (t->day < 1 || t->day > md) return -1;
    }
    for (y = 1970; y < t->year; y++) days += is_leap(y) ? 366 : 365;
    for (m = 1; m < t->month; m++) {
        days += k_mdays[m - 1];
        if (m == 2 && is_leap(t->year)) days += 1;
    }
    days += t->day - 1;
    return days * 86400 + t->hour * 3600 + t->minute * 60 + t->second;
}

int f32bits_to_microdeg(uint32_t bits, int32_t *microdeg)
{
    uint32_t sign = bits >> 31;
    int exp = (int)((bits >> 23) & 0xff) - 127;
    uint32_t mant = bits & 0x7fffff;
    uint64_t m;      /* value = m * 2^(exp-23), m in [2^23, 2^24) */
    int64_t micro;
    if (!microdeg) return -1;
    if (exp == 128) return -1;              /* NaN / Inf */
    if (exp == -127) {                      /* zero / subnormal ~ 0 */
        *microdeg = 0;
        return 0;
    }
    if (exp > 8) return -1;                 /* |deg| >= 512 */
    m = (uint64_t)(mant | 0x800000);
    /* micro = round(m * 1e6 * 2^(exp-23)) */
    {
        uint64_t num = m * 1000000ULL;      /* < 2^24 * 1e6 < 2^44 */
        int shift = 23 - exp;
        if (shift >= 64) { micro = 0; }
        else if (shift > 0) micro = (int64_t)((num + (1ULL << (shift - 1))) >> shift);
        else micro = (int64_t)(num << (-shift));
    }
    if (micro > 360000000LL) return -1;
    *microdeg = sign ? -(int32_t)micro : (int32_t)micro;
    return 0;
}

int encode_coord(int32_t microdeg, int is_lat, uint8_t *dir, uint8_t out4[4])
{
    int64_t total;   /* units of 1e-4 minute; 1 deg = 600000 */
    int32_t a = microdeg < 0 ? -microdeg : microdeg;
    int64_t deg, rem;
    if (!dir || !out4) return -1;
    if (a > (is_lat ? 90000000 : 180000000)) return -1;
    *dir = is_lat ? (microdeg < 0 ? 'S' : 'N')
                  : (microdeg < 0 ? 'W' : 'E');
    /* total = round(a * 600000 / 1e6) = round(a * 3 / 5) */
    total = ((int64_t)a * 3 + 2) / 5;
    { uint32_t r; deg = (int64_t)div_u64_u32((uint64_t)total, 600000, &r);
      rem = r; }
    if (deg > (is_lat ? 90 : 180)) return -1;
    if (deg == (is_lat ? 90 : 180) && rem != 0) return -1;
    out4[0] = (uint8_t)deg;
    out4[1] = (uint8_t)(rem / 10000);            /* minutes 0..59 */
    out4[2] = (uint8_t)((rem % 10000) / 100);    /* submin hi */
    out4[3] = (uint8_t)(rem % 100);              /* submin lo */
    return 0;
}

int nikon_geo_encode(const geo_fix_t *fix, uint8_t out[NIKON_GEO_LEN])
{
    int i;
    uint16_t alt;
    if (!fix || !out) return -1;
    if (utc_to_epoch(&fix->utc) < 0 || fix->utc.centisecond > 99)
        return -1;
    for (i = 0; i < NIKON_GEO_LEN; i++) out[i] = 0;
    out[0] = 0x7f; out[1] = 0x00;                 /* header 0x007F LE */
    if (encode_coord(fix->lat_microdeg, 1, &out[2], &out[3]) != 0)
        return -1;
    if (encode_coord(fix->lon_microdeg, 0, &out[7], &out[8]) != 0)
        return -1;
    out[12] = fix->satellites;
    out[13] = fix->altitude_m < 0 ? 'M' : 'P';
    alt = (uint16_t)(fix->altitude_m < 0 ? -fix->altitude_m
                                          : fix->altitude_m);
    out[14] = (uint8_t)(alt & 0xff);
    out[15] = (uint8_t)(alt >> 8);
    out[16] = (uint8_t)(fix->utc.year & 0xff);
    out[17] = (uint8_t)(fix->utc.year >> 8);
    out[18] = fix->utc.month;
    out[19] = fix->utc.day;
    out[20] = fix->utc.hour;
    out[21] = fix->utc.minute;
    out[22] = fix->utc.second;
    out[23] = fix->utc.centisecond;
    out[24] = 1;                                  /* valid */
    out[25] = 'W'; out[26] = 'G'; out[27] = 'S';
    out[28] = '-'; out[29] = '8'; out[30] = '4';
    /* [31..40] zero pad = rest of 16B datum field */
    return 0;
}

int nikon_time_encode(const utc_t *utc, uint8_t dst_enum,
                      int8_t tz_hours, uint8_t tz_minutes,
                      uint8_t out[NIKON_TIME_LEN])
{
    if (!utc || !out) return -1;
    if (utc->year < 1582 || utc->year > 9999 || utc->month < 1 ||
        utc->month > 12 || utc->day < 1 || utc->day > 31 ||
        utc->hour > 23 || utc->minute > 59 || utc->second > 59)
        return -1;
    if (!(dst_enum == 0 || dst_enum == 2 || dst_enum == 4 ||
          dst_enum == 8 || dst_enum == 0xff))
        return -1;
    if (tz_hours < -12 || tz_hours > 14 || tz_minutes > 59)
        return -1;
    out[0] = (uint8_t)(utc->year & 0xff);
    out[1] = (uint8_t)(utc->year >> 8);
    out[2] = utc->month;
    out[3] = utc->day;
    out[4] = utc->hour;
    out[5] = utc->minute;
    out[6] = utc->second;
    out[7] = dst_enum;
    out[8] = (uint8_t)tz_hours;
    out[9] = tz_minutes;
    return 0;
}

/* No shutter encoder here: z6cam.c sends fixed 2100 bytes; slot is tight. */
