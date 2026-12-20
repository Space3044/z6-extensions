/* Host tests for grid/crop_core.c (GRID v5, generation-time).
 * Coordinates against hand-computed values, crs text shape and
 * fixed 372-byte length, every fail-closed guard on plain
 * values, and the format-call emit byte-identical to the text
 * reference (vsnprintf here; the real stock append and its
 * %06u support are exercised in test_grid_xmp_unicorn.py).
 * Synthetic only: proves nothing about the camera or Adobe. */
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
#include "../grid/crop_core.h"

static int fails;
#define CHECK(c) do { if (!(c)) { \
    printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); fails++; } } while (0)

static char emitted[512];
static int fake_append(void *buf, const char *format, ...) {
    va_list ap;
    int n;
    (void)buf;
    va_start(ap, format);
    n = vsnprintf(emitted, sizeof(emitted), format, ap);
    va_end(ap);
    return n;
}

int main(void) {
    int m[4], f[4], n, ratio;
    char text[448];
    static u32 state[128];
    u32 buf[3] = { 0xC2001028u, 1000, 0 };
    u32 e8 = 0xC2001028u, e4 = e8 - 0x30, cc = e8 - 0xCB0;
    u16 rect[4] = { 16, 12, 16 + 6048, 12 + 4024 };

    /* FX 6048x4024, hand-computed (even frame, per-axis) */
    grd_frame(6048, 4024, 0, f);
    CHECK(f[0] == 6048 && f[1] == 2592 && f[2] == 0 && f[3] == 716);
    grd_crop_micro(6048, 4024, 0, m);
    CHECK(m[0] == 0 && m[1] == 177932 && m[2] == 1000000 && m[3] == 822068);
    grd_crop_micro(6048, 4024, 1, m);           /* 65:25 */
    CHECK(m[0] == 0 && m[1] == 210736 && m[3] == 788767);
    grd_crop_micro(6048, 4024, 2, m);           /* 4:3 */
    CHECK(m[0] == 56548 && m[1] == 0 && m[2] == 943452 && m[3] == 1000000);
    grd_crop_micro(6048, 4024, 3, m);           /* 2.35:1 */
    CHECK(m[1] == 180417 && m[3] == 819583);
    grd_crop_micro(3936, 2624, 0, m);           /* DX */
    CHECK(m[1] == 178354 && m[3] == 820884);
    grd_crop_micro(3936, 2624, 2, m);
    CHECK(m[0] == 55386 && m[2] == 944106);

    for (ratio = 0; ratio < 4; ratio++) {
        grd_crop_micro(6048, 4024, ratio, m);
        n = grd_xmp_text(m, text);
        CHECK(n == GRD_CRS_BYTES && n == (int)strlen(text));
        CHECK(!strchr(text, '%'));
        grd_xmp_emit(fake_append, 0, m);
        CHECK(!strcmp(emitted, text));   /* format call == text */
    }
    grd_crop_micro(6048, 4024, 0, m);
    grd_xmp_text(m, text);
    CHECK(strstr(text, "<crs:HasCrop>True</crs:HasCrop>"));
    CHECK(strstr(text, "<crs:CropTop>0.177932</crs:CropTop>"));
    CHECK(strstr(text, "<crs:CropLeft>0.000000</crs:CropLeft>"));
    CHECK(strstr(text, "<crs:CropBottom>0.822068</crs:CropBottom>"));
    CHECK(strstr(text, "<crs:CropRight>1.000000</crs:CropRight>"));

    /* guards: one good case, then each refusal alone */
    state[GRD_ST_ASPECT] = 1; state[GRD_ST_MARK] = 1;
    state[GRD_ST_RATIO] = 0;
    CHECK(grd_xmp_check(state, buf, e8, e4, cc, rect, m) == 1);
    CHECK(m[1] == 177932 && m[3] == 822068);
    state[GRD_ST_ASPECT] = 0;
    CHECK(!grd_xmp_check(state, buf, e8, e4, cc, rect, m));
    state[GRD_ST_ASPECT] = 1; state[GRD_ST_MARK] = 0;
    CHECK(!grd_xmp_check(state, buf, e8, e4, cc, rect, m));
    state[GRD_ST_MARK] = 1; state[GRD_ST_RATIO] = 4;
    CHECK(!grd_xmp_check(state, buf, e8, e4, cc, rect, m));
    state[GRD_ST_RATIO] = 0;
    buf[1] = 373;                       /* remaining must exceed */
    CHECK(!grd_xmp_check(state, buf, e8, e4, cc, rect, m));
    buf[1] = 374;
    CHECK(grd_xmp_check(state, buf, e8, e4, cc, rect, m) == 1);
    buf[1] = 1000; buf[2] = 1;          /* stock overflow already */
    CHECK(!grd_xmp_check(state, buf, e8, e4, cc, rect, m));
    buf[2] = 0; buf[0] = 0;
    CHECK(!grd_xmp_check(state, buf, e8, e4, cc, rect, m));
    buf[0] = e8;
    CHECK(!grd_xmp_check(state, buf, e8, e4 + 4, cc, rect, m));
    CHECK(!grd_xmp_check(state, buf, e8, e4, cc + 4, rect, m));
    { u16 z[4] = { 0, 0, 0, 0 };        /* rectangle not filled */
      CHECK(!grd_xmp_check(state, buf, e8, e4, cc, z, m)); }
    { u16 z[4] = { 0, 0, 999, 4024 };   /* too small */
      CHECK(!grd_xmp_check(state, buf, e8, e4, cc, z, m)); }
    { u16 z[4] = { 0, 0, 7001, 4024 };  /* too large */
      CHECK(!grd_xmp_check(state, buf, e8, e4, cc, z, m)); }
    { u16 z[4] = { 6048, 0, 12096, 4024 }; /* origin outside */
      CHECK(!grd_xmp_check(state, buf, e8, e4, cc, z, m)); }
    { u16 z[4] = { 100, 0, 100, 4024 }; /* unordered */
      CHECK(!grd_xmp_check(state, buf, e8, e4, cc, z, m)); }
    /* 1:1 and 16:9 shaped rectangles are just rectangles */
    { u16 z[4] = { 0, 0, 4016, 4016 };
      CHECK(grd_xmp_check(state, buf, e8, e4, cc, z, m) == 1); }
    { u16 z[4] = { 0, 0, 6048, 3400 };
      CHECK(grd_xmp_check(state, buf, e8, e4, cc, z, m) == 1);
      CHECK(m[1] == 118824); }
    printf(fails ? "grid crop host: %d FAILURES\n"
                 : "grid crop host: all ok\n", fails);
    return fails != 0;
}
