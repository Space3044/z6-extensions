#include "crop_core.h"

/* GRID v5 generation-time crop mark; contract in crop_core.h. */

/* ---------- small helpers (no libc, no float) ---------- */
static i64 div_i64(i64 num, i64 den) {  /* pixel/cal_core.c */
    u64 n, d, q = 0;
    int neg = 0, i;
    if (den == 0) return 0;
    if (num < 0) { neg ^= 1; n = (u64)(-num); } else n = (u64)num;
    if (den < 0) { neg ^= 1; d = (u64)(-den); } else d = (u64)den;
    for (i = 63; i >= 0; i--) {
        if ((d << i) >> i != d) continue;
        if (n >= (d << i)) { n -= (d << i); q |= (u64)1 << i; }
    }
    return neg ? -(i64)q : (i64)q;
}

/* ---------- frame / coordinates / XMP text ---------- */
static const u8 RATIOS[4][2] = { {21,9}, {65,25}, {4,3}, {47,20} };

void grd_frame(int w, int h, int ratio, int out[4]) {
    int num, den, fw, fh;
    if (ratio < 0 || ratio > 3) ratio = 0;
    num = RATIOS[ratio][0]; den = RATIOS[ratio][1];
    if (w * den > h * num) { fw = h * num / den; fh = h; }
    else { fw = w; fh = w * den / num; }
    fw &= ~1; fh &= ~1;
    if (fw < 2) fw = 2;
    if (fh < 2) fh = 2;
    out[0] = fw; out[1] = fh;
    out[2] = ((w - fw) / 2) & ~1;
    out[3] = ((h - fh) / 2) & ~1;
}
static int micro_of(int v, int total) {
    if (total <= 0) return 0;
    if (v <= 0) return 0;
    if (v >= total) return 1000000;
    return (int)div_i64((i64)v * 1000000 + total / 2, total);
}
void grd_crop_micro(int w, int h, int ratio, int out[4]) {
    int f[4];
    grd_frame(w, h, ratio, f);
    out[0] = micro_of(f[2], w);
    out[1] = micro_of(f[3], h);
    out[2] = micro_of(f[2] + f[0], w);
    out[3] = micro_of(f[3] + f[1], h);
}
static char *put_s(char *p, const char *s) {
    while (*s) *p++ = *s++;
    return p;
}
static char *put_micro(char *p, int v) {    /* 0.123456 / 1.000000 */
    int i, d = 100000;
    if (v < 0) v = 0;
    if (v > 1000000) v = 1000000;
    *p++ = (char)('0' + v / 1000000);
    *p++ = '.';
    v %= 1000000;
    for (i = 0; i < 6; i++) { *p++ = (char)('0' + v / d); v %= d; d /= 10; }
    return p;
}
int grd_xmp_text(const int micro[4], char *buf) {
    /* Element set/order = WL-Z30 v44 camera-verified shape
     * (xmp_crop.py); no crs:AlreadyApplied -- WL embedded
     * packets without it are what ACR/Lightroom were proven
     * to apply, so v1 does not invent a variant. */
    /* no pointer table: it would land in .data.rel.ro and
     * the blob is .text only */
    static const char KEYS[4][12] =
        { "CropTop", "CropLeft", "CropBottom", "CropRight" };
    static const u8 ORDER[4] = { 1, 0, 3, 2 };
    char *p = buf;
    int i;
    p = put_s(p, "<rdf:Description rdf:about=\"\" "
                 "xmlns:crs=\"http://ns.adobe.com/camera-raw-"
                 "settings/1.0/\">"
                 "<crs:HasCrop>True</crs:HasCrop>");
    for (i = 0; i < 4; i++) {
        p = put_s(p, "<crs:"); p = put_s(p, KEYS[i]); *p++ = '>';
        p = put_micro(p, micro[ORDER[i]]);
        p = put_s(p, "</crs:"); p = put_s(p, KEYS[i]); *p++ = '>';
    }
    p = put_s(p, "<crs:CropAngle>0</crs:CropAngle>"
                 "<crs:CropConstrainToWarp>0"
                 "</crs:CropConstrainToWarp></rdf:Description>");
    *p = 0;
    return (int)(p - buf);
}

/* ---------- generation-time guards and emit ---------- */
int grd_xmp_check(const u32 *state, const u32 buf[3], u32 p_e8,
                  u32 p_e4, u32 p_cc, const u16 rect[4],
                  int micro[4]) {
    int w, h;
    if (!state || state[GRD_ST_ASPECT] != 1
        || state[GRD_ST_MARK] != 1 || state[GRD_ST_RATIO] > 3)
        return 0;
    if (!buf[0] || buf[2] != 0 || buf[1] < GRD_MIN_REMAINING)
        return 0;
    if (p_e8 - p_e4 != 0x30u || p_e8 - p_cc != 0xCB0u
        || p_e8 <= 0x1028u)
        return 0;
    if (rect[2] <= rect[0] || rect[3] <= rect[1])
        return 0;
    w = rect[2] - rect[0];
    h = rect[3] - rect[1];
    if (w < 1000 || w > 7000 || h < 1000 || h > 7000
        || rect[0] >= w || rect[1] >= h)
        return 0;
    grd_crop_micro(w, h, (int)state[GRD_ST_RATIO], micro);
    return 1;
}
void grd_xmp_emit(GrdAppend append, void *buf, const int micro[4]) {
    /* Order Top/Left/Bottom/Right, exactly grd_xmp_text. */
    append(buf,
           "<rdf:Description rdf:about=\"\" "
           "xmlns:crs=\"http://ns.adobe.com/camera-raw-"
           "settings/1.0/\">"
           "<crs:HasCrop>True</crs:HasCrop>"
           "<crs:CropTop>%u.%06u</crs:CropTop>"
           "<crs:CropLeft>%u.%06u</crs:CropLeft>"
           "<crs:CropBottom>%u.%06u</crs:CropBottom>"
           "<crs:CropRight>%u.%06u</crs:CropRight>"
           "<crs:CropAngle>0</crs:CropAngle>"
           "<crs:CropConstrainToWarp>0"
           "</crs:CropConstrainToWarp></rdf:Description>",
           (unsigned)(micro[1] / 1000000),
           (unsigned)(micro[1] % 1000000),
           (unsigned)(micro[0] / 1000000),
           (unsigned)(micro[0] % 1000000),
           (unsigned)(micro[3] / 1000000),
           (unsigned)(micro[3] % 1000000),
           (unsigned)(micro[2] / 1000000),
           (unsigned)(micro[2] % 1000000));
}
void grd_xmp_fn(const u32 *state, u32 *buf, const u8 *meta_ctx,
                GrdAppend append) {
    u32 p_e8, p_e4, p_cc;
    const u16 *rect;
    int micro[4];
    if (!state || !buf || !meta_ctx || !append)
        return;
    p_e8 = *(const u32 *)(meta_ctx + 0xE8);
    p_e4 = *(const u32 *)(meta_ctx + 0xE4);
    p_cc = *(const u32 *)(meta_ctx + 0xCC);
    /* Pointer guards before dereferencing the record: on any
     * other layout the rectangle address means nothing. */
    if (p_e8 - p_e4 != 0x30u || p_e8 - p_cc != 0xCB0u
        || p_e8 <= 0x1028u)
        return;
    rect = (const u16 *)(unsigned long)(p_e8 - 0x1028u + 0x182u);
    if (grd_xmp_check(state, buf, p_e8, p_e4, p_cc, rect, micro))
        grd_xmp_emit(append, buf, micro);
}
