/* Host test: synthetic packed-14 NEFs with known shifts. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <unistd.h>
#include "cal_core.h"

#define W 4000
#define H 2000
#define STRIDE ((W * 14 + 7) / 8)

static double scene(double x, double y) {
    double v = 7000
        + 1150 * sin(x * 0.037 + y * 0.011)
        + 850 * sin(x * 0.009 - y * 0.057 + 1.7)
        + 580 * sin((x + y) * 0.14 + 0.6)
        + 360 * sin(x * 0.31 - y * 0.19)
        + 220 * sin(x * 0.53 + y * 0.37 + 2.9);
    /* blocky texture, bilinear */
    int bx = (int)(x / 37), by = (int)(y / 41);
    double fx = x / 37 - bx, fy = y / 41 - by;
    double h[4];
    int i;
    for (i = 0; i < 4; i++) {
        unsigned s = (unsigned)(bx + (i & 1)) * 2654435761u ^
                     (unsigned)(by + (i >> 1)) * 40503u;
        s ^= s >> 13; s *= 0x5bd1e995u; s ^= s >> 15;
        h[i] = (int)(s & 1023) - 512;
    }
    v += 1.0 * ((h[0] * (1 - fx) + h[1] * fx) * (1 - fy) +
                (h[2] * (1 - fx) + h[3] * fx) * fy);
    if (v < 200) v = 200;
    if (v > 16000) v = 16000;
    return v;
}
static void put16(FILE *f, int v) { fputc(v & 255, f); fputc(v >> 8, f); }
static void put32(FILE *f, unsigned v) {
    fputc(v & 255, f); fputc((v >> 8) & 255, f);
    fputc((v >> 16) & 255, f); fputc((v >> 24) & 255, f);
}
static void entry(FILE *f, int tag, int type, int count, unsigned val) {
    put16(f, tag); put16(f, type); put32(f, count); put32(f, val);
}
static int nef_flat;          /* v31 gate tests */
static int nef_periodic;      /* v32 alias test */
static int nef_split;
static double nef_dx_right;
static int nef_affine;        /* v34 field gradient */
static int nef_quad;          /* v34 one-patch outlier */
/* layout: hdr8, IFD0@8 (3 entries), subarr, exif, note, rawIFD, strip */
static int write_nef_real(const char *path, double dx, double dy);
static int write_nef(const char *path, double dx, double dy) {
    char cache[128];
    extern int nef_cache_on;
    if (!nef_cache_on || nef_flat || nef_periodic ||
        nef_split || nef_affine || nef_quad)
        return write_nef_real(path, dx, dy);
    snprintf(cache, sizeof(cache), "/tmp/calcache_%d_%d.NEF",
             (int)lrint(dx * 1000), (int)lrint(dy * 1000));
    if (strcmp(cache, path)) {
        FILE *in = fopen(cache, "rb");
        if (!in) {
            if (write_nef_real(cache, dx, dy)) return -1;
            in = fopen(cache, "rb");
            if (!in) return -1;
        }
        fclose(in);
        unlink(path);   /* hardlink: /tmp is small */
        return link(cache, path) ? -1 : 0;
    }
    return write_nef_real(path, dx, dy);
}
static int write_nef_real(const char *path, double dx, double dy) {
    FILE *f = fopen(path, "wb");
    int ifd0 = 8, subarr = ifd0 + 2 + 3 * 12 + 4;
    int exif = subarr + 8, note = exif + 2 + 12 + 4;
    int raw = note + 18 + 2 + 2 * 12 + 4 + 16;
    int strip = raw + 2 + 11 * 12 + 4;
    int x, y;
    if (!f) return -1;
    fputs("II", f); put16(f, 42); put32(f, ifd0);
    put16(f, 3);
    entry(f, 0x014A, 4, 2, subarr);
    entry(f, 0x8769, 4, 1, exif);
    entry(f, 0x0112, 3, 1, 1);
    put32(f, 0);
    put32(f, raw); put32(f, raw); /* sub[0]=sub[1]=raw (test) */
    put16(f, 1); entry(f, 0x927C, 7, 64, note); put32(f, 0);
    /* MakerNote */
    fwrite("Nikon\0\x02\x11\x00\x00II*\0\x08\x00\x00\x00", 1, 18, f);
    put16(f, 2);
    entry(f, 0x0093, 3, 1, 10);
    entry(f, 0x0045, 3, 4, 18 + 2 + 2 * 12 + 4 - 10); /* rel note+10 */
    put32(f, 0);
    put16(f, 8); put16(f, 8); put16(f, 6048); put16(f, 4024);
    while (ftell(f) < raw) fputc(0, f);
    put16(f, 11);
    entry(f, 0x00FE, 4, 1, 0);
    entry(f, 0x0100, 4, 1, W);
    entry(f, 0x0101, 4, 1, H);
    entry(f, 0x0102, 3, 1, 14);
    entry(f, 0x0103, 3, 1, 1);
    entry(f, 0x0106, 3, 1, 32803);
    entry(f, 0x0111, 4, 1, strip);
    entry(f, 0x0115, 3, 1, 1);
    entry(f, 0x0116, 4, 1, H);
    entry(f, 0x0117, 4, 1, STRIDE * H);
    entry(f, 0x828E, 1, 4, 0x02010100);
    put32(f, 0);
    for (y = 0; y < H; y++) {
        unsigned char row[STRIDE + 8];
        if (y < 330 || (y > 670 && y < 1330) || y > 1670) {
            fseek(f, STRIDE, SEEK_CUR); continue;
        }
        memset(row, 0, sizeof(row));
        for (x = 0; x < W; x++) {
            double edx = (nef_split &&
                          ((x >= 2000) != (y >= 1000)))
                         ? nef_dx_right : dx;
            double edy = dy;
            if (nef_affine) {
                edx += 0.30 * (y - 1000) / 1000.0;
                edy += 0.20 * (x - 2000) / 2000.0;
            }
            if (nef_quad && x >= 2800 && y < 700)
                edx += 0.40;
            int v = nef_flat ? 7000
                  : nef_periodic
                    ? (int)scene(x - edx, y - edy)
                      + (int)(800 * sin((x - edx) * 0.5712)
                            + 800 * sin((y - edy) * 0.4833))
                    : (int)scene(x - edx, y - edy);
            int bit = x * 14, byte = bit >> 3, sh = bit & 7;
            unsigned cur = row[byte] | (row[byte + 1] << 8) |
                           (row[byte + 2] << 16);
            cur |= (unsigned)v << sh;
            row[byte] = cur; row[byte + 1] = cur >> 8;
            row[byte + 2] = cur >> 16;
        }
        fwrite(row, 1, STRIDE, f);
    }
    fclose(f);
    return 0;
}
static FILE *fds[16];
static int h_open(void *c, const char *p) {
    int i; char buf[128]; const char *base = strrchr(p, '\\');
    (void)c;
    if (base) { snprintf(buf, sizeof(buf), "/tmp/calrun_%s", base + 1); p = buf; }
    for (i = 0; i < 16; i++) if (!fds[i]) {
        fds[i] = fopen(p, "rb"); return fds[i] ? i : -1; }
    return -1;
}
static int h_read(void *c, int fd, void *b, int n) {
    (void)c; return (int)fread(b, 1, n, fds[fd]);
}
static int h_seek(void *c, int fd, int off, int wh) {
    (void)c; if (fseek(fds[fd], off, wh)) return -1;
    return (int)ftell(fds[fd]);
}
static int h_close(void *c, int fd) {
    int r; (void)c; r = fclose(fds[fd]); fds[fd] = 0; return r;
}
static void *h_alloc(void *c, int n) { (void)c; return malloc(n); }
static void h_log(void *c, const char *s) { (void)c; fputs(s, stdout); }
static void h_logi(void *c, int v) { (void)c; printf("%d", v); }
static int h_flushes, h_delays;
static void h_flush(void *c) { (void)c; h_flushes++; }
static void h_delay(void *c, int ms) { (void)c; (void)ms; h_delays++; }


/* v31 gates: real-log drift replay + distinct rc codes.
 * Real 2026-12-16 4-shot round1 raw meas Q8 was
 * f1(-334,-72) f2(-262,216) f3(-18,140) centre(18,-102)
 * vs ideal (-256,0)(-256,256)(0,256)(0,0); the old
 * 48 Q8 drift gate rejected it (rc=-6, ex/ey all 0).
 * Drift-corrected errors: f1(-82,-47) f2(-15,+11)
 * f3(-31,-40).  Adjust must move f1 x down (dx too
 * negative) and y up, f3 y up (dy short): pos.x with
 * err.x, pos.y against err.y. */
static int run_gate_tests(CalIO *io) {
    static const int ideal[10] = {0,0, -256,0, -256,256,
                                  0,256, 0,0};
    static const double real[5][2] = {
        {0,0}, {-334/256.0,-72/256.0}, {-262/256.0,216/256.0},
        {-18/256.0,140/256.0}, {18/256.0,-102/256.0}};
    const char *paths[5];
    char names[5][64];
    int meas[10], err[10], i, rc, fail = 0;
    for (i = 0; i < 5; i++) {
        snprintf(names[i], 64, "/tmp/calgate_real%d.NEF", i);
        if (write_nef(names[i], real[i][0], real[i][1]))
            return 1;
        paths[i] = names[i];
    }
    rc = cal_register(io, paths, 5, ideal, meas, err);
    printf("gate real-drift rc=%d err f1=(%d,%d) f2=(%d,%d) "
           "f3=(%d,%d) centre meas=(%d,%d) drift=(%d,%d)\n",
           rc, err[2], err[3], err[4], err[5], err[6], err[7],
           meas[8], meas[9], err[8], err[9]);
    if (rc != -10) fail = 1; /* v37 drift gate 48 */
    if (abs(err[2] + 82) > 14 || abs(err[3] + 47) > 14 ||
        abs(err[4] + 15) > 14 || abs(err[5] - 11) > 14 ||
        abs(err[6] + 31) > 14 || abs(err[7] + 40) > 14)
        fail = 1;
    if (meas[8] || meas[9] || abs(err[8] - 18) > 14 ||
        abs(err[9] + 102) > 14) fail = 1;
    {
        unsigned char pos[10] = {0,0, 28,0, 28,29, 0,29, 0,0};
        unsigned char out[10];
        int mx = cal_adjust(pos, out, 4, meas, err);
        printf("gate adjust maxerr=%d pos=%d,%d %d,%d %d,%d\n",
               mx, out[2], out[3], out[4], out[5],
               out[6], out[7]);
        if (!(out[2] < 28 && out[3] > 0 &&
              out[6] == 0 && out[7] > 29)) fail = 1;
    }
    /* drift beyond 48 Q8 (but inside the +-192 LK
     * window): rc=-10, err still filled */
    {
        static const double big[5][2] = {
            {0,0}, {-1,0}, {-1,1}, {0,1}, {0,-0.70}};
        for (i = 0; i < 5; i++) {
            snprintf(names[i], 64, "/tmp/calgate_big%d.NEF", i);
            if (write_nef(names[i], big[i][0], big[i][1]))
                return 1;
            paths[i] = names[i];
        }
        rc = cal_register(io, paths, 5, ideal, meas, err);
        printf("gate big-drift rc=%d err f1=(%d,%d) "
               "drift=(%d,%d)\n", rc, err[2], err[3],
               err[8], err[9]);
        if (rc != -10 || err[3] < 32 ||
            abs(err[9] + 179) > 14) fail = 1;
    }
    /* texture: flat frame1 -> rc=-11 */
    nef_flat = 1;
    if (write_nef("/tmp/calgate_flat.NEF", -1, 0)) return 1;
    nef_flat = 0;
    paths[0] = "/tmp/calgate_real0.NEF";
    paths[1] = "/tmp/calgate_flat.NEF";
    rc = cal_register(io, paths, 5, ideal, meas, err);
    printf("gate texture rc=%d\n", rc);
    if (rc != -11) fail = 1;
    /* divergence: checkerboard halves 0.5 px apart
     * (non-affine, two+ patches disagree) -> rc=-9,
     * meas + err filled for the failing frame */
    nef_split = 1; nef_dx_right = -0.5;
    if (write_nef("/tmp/calgate_split.NEF", -1, 0)) return 1;
    nef_split = 0;
    paths[1] = "/tmp/calgate_split.NEF";
    rc = cal_register(io, paths, 5, ideal, meas, err);
    printf("gate spread rc=%d meas f1=(%d,%d) err=(%d,%d)\n",
           rc, meas[2], meas[3], err[2], err[3]);
    if (rc != -9 || err[2] < 32) fail = 1;
    /* valid<2: frame2 far out of the +-320 window
     * (v35; unshifted is now inside it) -> rc=-8,
     * frame1 err (injected +0.2 px) filled before failure */
    if (write_nef("/tmp/calgate_f1err.NEF", -0.8, 0))
        return 1;
    if (write_nef("/tmp/calgate_far.NEF", 0.5, -0.5))
        return 1;
    paths[1] = "/tmp/calgate_f1err.NEF";
    paths[2] = "/tmp/calgate_far.NEF";
    rc = cal_register(io, paths, 5, ideal, meas, err);
    printf("gate valid rc=%d err f1=(%d,%d) meas f3=(%d,%d)\n",
           rc, err[2], err[3], meas[6], meas[7]);
    /* v32: frame3 (ideal (0,256)) is
     * still measured after frame2 fails */
    if (rc != -8 || err[2] < 32 || abs(meas[7] - 256) > 20)
        fail = 1;
    /* v32 periodic texture (period 7x9 px, aliases on
     * the green sublattice): two-scale + multi-seed
     * must still register the 4-shot ideals */
    {
        static const double per[5][2] = {
            {0,0}, {-1.1,0.2}, {-1.05,0.85}, {0.05,0.9},
            {0.02,-0.05}};
        nef_periodic = 1;
        for (i = 0; i < 5; i++) {
            snprintf(names[i], 64, "/tmp/calgate_per%d.NEF", i);
            if (write_nef(names[i], per[i][0], per[i][1]))
                return 1;
            paths[i] = names[i];
        }
        nef_periodic = 0;
        rc = cal_register(io, paths, 5, ideal, meas, err);
        printf("gate periodic rc=%d err f1=(%d,%d) "
               "f2=(%d,%d) f3=(%d,%d)\n", rc,
               err[2], err[3], err[4], err[5], err[6], err[7]);
        if (rc != 0 || abs(err[2] + 26) > 20 ||
            abs(err[3] - 51) > 20 || abs(err[4] + 13) > 20 ||
            abs(err[5] + 38) > 20 || abs(err[7] + 26) > 20)
            fail = 1;
    }
    /* v33 real v32 round2 replay: common-mode offset
     * ~(+140,+65) Q8 on every frame vs frame0 (patches
     * agreed, window around ideal rejected them,
     * valid=1 rc=-8).  Centre-first drift seeding must
     * register all frames (meas filled; v37 drift
     * gate 48 then rejects the round rc=-10). */
    {
        static const double off[5][2] = {
            {0,0}, {-1+0.55,0.25}, {-1+0.55,1.25},
            {0.55,1.25}, {0.55,0.25}};
        for (i = 0; i < 5; i++) {
            snprintf(names[i], 64, "/tmp/calgate_off%d.NEF", i);
            if (write_nef(names[i], off[i][0], off[i][1]))
                return 1;
            paths[i] = names[i];
        }
        rc = cal_register(io, paths, 5, ideal, meas, err);
        printf("gate common-offset rc=%d drift=(%d,%d) "
               "meas f1=(%d,%d)\n", rc, err[8], err[9],
               meas[2], meas[3]);
        if (rc != -10 || abs(err[8] - 141) > 20 ||
            abs(meas[2] + 151) > 25) fail = 1;
    }
    /* v34 real v33 text-target replay: valid=6 every
     * frame but top/bottom rows differed 30-70 Q8
     * (stable affine gradient), old spread gate rc=-9.
     * Centre fit must register rc=0 with err ~0. */
    {
        static const double aff[5][2] = {
            {0,0}, {-1,0}, {-1,1}, {0,1}, {0,0}};
        for (i = 0; i < 5; i++) {
            snprintf(names[i], 64, "/tmp/calgate_aff%d.NEF", i);
            nef_affine = i > 0;
            if (write_nef(names[i], aff[i][0], aff[i][1]))
                return 1;
            paths[i] = names[i];
        }
        nef_affine = 0;
        rc = cal_register(io, paths, 5, ideal, meas, err);
        printf("gate affine rc=%d err f1=(%d,%d) f2=(%d,%d) "
               "f3=(%d,%d) drift=(%d,%d)\n", rc,
               err[2], err[3], err[4], err[5],
               err[6], err[7], err[8], err[9]);
        if (rc != 0 || abs(err[2]) > 16 || abs(err[3]) > 16 ||
            abs(err[4]) > 16 || abs(err[5]) > 16 ||
            abs(err[6]) > 16 || abs(err[7]) > 16) fail = 1;
    }
    /* v34 single-patch outlier (top-right +0.4 px):
     * drop-one clustering must still register rc=0 */
    {
        static const double aff[5][2] = {
            {0,0}, {-1,0}, {-1,1}, {0,1}, {0,0}};
        for (i = 0; i < 5; i++) {
            snprintf(names[i], 64, "/tmp/calgate_quad%d.NEF", i);
            nef_quad = i > 0;
            if (write_nef(names[i], aff[i][0], aff[i][1]))
                return 1;
            paths[i] = names[i];
        }
        nef_quad = 0;
        rc = cal_register(io, paths, 5, ideal, meas, err);
        printf("gate quad-outlier rc=%d err f1=(%d,%d)\n",
               rc, err[2], err[3]);
        if (rc != 0 || abs(err[2]) > 16 || abs(err[3]) > 16)
            fail = 1;
    }
    /* v35 real v34 round1 replay (PIXEL-3241c9ac.LOG):
     * centre drift (+111,-49), f1 patches coherent at
     * ~(-315,+208) = 220 Q8 from the drift seed, old
     * +-192 window valid=0 rc=-8.  Window 320 must
     * measure all frames (v37 drift gate then rc=-10);
     * f1 err ~(-87,+220) is suspect
     * (>160) so cal_adjust leaves f1 pos unchanged,
     * adjusts f2/f3, maxerr>32 (no save this round). */
    {
        static const double v35[5][2] = {
            {0,0}, {-315/256.0,208/256.0},
            {-253/256.0,290/256.0}, {114/256.0,285/256.0},
            {111/256.0,-49/256.0}};
        unsigned char pos[10] = {0,0, 28,0, 28,29, 0,29, 0,0};
        unsigned char out[10];
        int mx;
        for (i = 0; i < 5; i++) {
            snprintf(names[i], 64, "/tmp/calgate_v35_%d.NEF", i);
            if (write_nef(names[i], v35[i][0], v35[i][1]))
                return 1;
            paths[i] = names[i];
        }
        rc = cal_register(io, paths, 5, ideal, meas, err);
        mx = cal_adjust(pos, out, 4, meas, err);
        printf("gate v35-window rc=%d err f1=(%d,%d) "
               "f2=(%d,%d) f3=(%d,%d) drift=(%d,%d) "
               "maxerr=%d pos=%d,%d %d,%d %d,%d\n", rc,
               err[2], err[3], err[4], err[5], err[6], err[7],
               err[8], err[9], mx, out[2], out[3],
               out[4], out[5], out[6], out[7]);
        if (rc != -10 || abs(err[3] - 220) > 20 ||
            abs(err[8] - 111) > 20 || mx <= 32 ||
            out[2] != 28 || out[3] != 0 ||
            out[4] >= 28 || out[7] >= 29) fail = 1;
    }
    printf("gate tests %s\n", fail ? "FAIL" : "ok");
    return fail;
}
int main(void) {
    /* 8-frame ideal + injected errors + drift */
    static const double ideal[9][2] = {
        {0,0},{-1,0},{-1,1},{0,1},{-.5,.5},{-1.5,.5},{-1.5,1.5},{-.5,1.5},{0,0}};
    static const double inj[9][2] = {
        {0,0},{.10,-.04},{.06,.12},{-.02,.20},{.18,-.15},
        {-.09,-.08},{.05,.03},{.22,.10},{0,0}};
    const char *paths[9];
    char names[9][64];
    int ideal_q8[18], meas[18], err[18], i, rc, fail = 0;
    CalIO io = {0, h_open, h_read, h_seek, h_close, h_alloc, h_log, h_logi,
                h_flush, h_delay};
    for (i = 0; i < 9; i++) {
        double dx = ideal[i][0] + inj[i][0] + 0.06 * i / 8;
        double dy = ideal[i][1] + inj[i][1] - 0.04 * i / 8;
        snprintf(names[i], 64, "/tmp/caltest%d.NEF", i);
        if (!fopen(names[i],"rb") && write_nef(names[i], dx, dy)) { puts("write fail"); return 1; }
        paths[i] = names[i];
        ideal_q8[2 * i] = (int)lrint(ideal[i][0] * 256);
        ideal_q8[2 * i + 1] = (int)lrint(ideal[i][1] * 256);
    }
    rc = cal_register(&io, paths, 9, ideal_q8, meas, err);
    printf("rc=%d flushes=%d delays=%d\n", rc, h_flushes, h_delays);
    if (rc) fail = 1;
    /* v33: progress flushed per frame + yield per patch */
    if (h_flushes < 9 || h_delays < 32) fail = 1;
    for (i = 1; i < 8; i++) {
        double ex = err[2 * i] / 256.0, ey = err[2 * i + 1] / 256.0;
        printf("f%d err=(%+.3f,%+.3f) injected=(%+.2f,%+.2f)\n",
               i, ex, ey, inj[i][0], inj[i][1]);
        if (fabs(ex - inj[i][0]) > 0.04 || fabs(ey - inj[i][1]) > 0.04)
            fail = 1;
    }
    /* adjust sign check */
    {
        unsigned char pos[18] = {0,0, 28,0, 28,29, 0,29, 23,23,
                                 40,23, 40,44, 23,44, 0,0};
        unsigned char out[18];
        int mx = cal_adjust(pos, out, 8, meas, err);
        printf("maxerr_q8=%d pos1=(%d,%d) pos4=(%d,%d) pos7=(%d,%d)\n",
               mx, out[2], out[3], out[8], out[9], out[14], out[15]);
        /* f1 ex>0 -> x up; f4 ex>0,ey<0 -> x up, y up */
        if (!(out[2] == 28 && out[8] > 23 && out[9] > 23)) fail = 1;
    }
    if (run_gate_tests(&io)) fail = 1;
    /* ---- cal_run orchestration mock ---- */
    {
        extern int run_cal_mock(void);
        extern int run_pixel32_tests(void);
        if (run_cal_mock()) fail = 1;
        if (run_pixel32_tests()) fail = 1;
    }
    puts(fail ? "FAIL" : "PASS");
    return fail;
}

/* mock ops: series creates NEFs with sensor model
 * dx=-pos.x/26, dy=pos.y/31; scan lists created files */
static CalWs mock_ws;
static char mock_names[512][16];
static int mock_nfiles, mock_serial, mock_series_calls;
static int m_open_mode(void *c, const char *p, int mode) {
    char buf[128]; const char *base = strrchr(p, '\\');
    (void)c;
    snprintf(buf, sizeof(buf), "/tmp/calrun_%s", base ? base + 1 : p);
    if (mode == 1) {
        FILE *f = fopen(buf, "wb");
        if (!f) return -1;
        fclose(f);
        /* reopen via fd table write path below */
        {
            int i; for (i = 0; i < 16; i++) if (!fds[i]) {
                fds[i] = fopen(buf, "r+b"); return fds[i] ? i : -1; }
        }
        return -1;
    }
    return h_open(c, buf);
}
static int m_write(void *c, int fd, const void *b, int n) {
    (void)c; return (int)fwrite(b, 1, n, fds[fd]);
}
static void m_flush(void *c) { (void)c; }
static int m_scan(void *c, CalRecord *recs, int max, int *count,
                  char (*dirs)[16], int *ndirs) {
    int i, start; (void)c; (void)dirs;
    *ndirs = 0;
    *count = mock_nfiles < max ? mock_nfiles : max;
    start = mock_nfiles - *count;   /* newest window, v29 */
    for (i = 0; i < *count; i++) {
        memset(&recs[i], 0, sizeof(CalRecord));
        strcpy(recs[i].name, mock_names[start + i]);
        recs[i].sub = 0xff; recs[i].date = 1;
        recs[i].time = start + i;
    }
    return 0;
}
static int mock_model32, mock_no_drift;
static double level_px(int v, const int *pts) {
    /* pts: command levels for 0/.5/1/1.5 px */
    int i;
    if (v <= 0) return 0;
    for (i = 1; i < 4; i++)
        if (v <= pts[i])
            return 0.5 * (i - 1) + 0.5 * (v - pts[i - 1]) /
                   (pts[i] - pts[i - 1]);
    return 1.5 + 0.5 * (v - pts[3]) / (pts[3] - pts[2]);
}
static int m_series(void *c) {
    int i; (void)c;
    for (i = 0; i <= mock_ws.count; i++) {
        char path[128];
        static const int lx[4] = {0, 23, 28, 40};
        static const int ly[4] = {0, 23, 29, 44};
        double dx = mock_model32
            ? -level_px(mock_ws.cur_pos[2 * i], lx)
            : -mock_ws.cur_pos[2 * i] / 26.0;
        double dy = mock_model32
            ? level_px(mock_ws.cur_pos[2 * i + 1], ly)
            : mock_ws.cur_pos[2 * i + 1] / 31.0;
        /* v36: first round closing drift -0.8px (rc=-10)
         * must retry, not abort; later rounds clean */
        if (mock_series_calls == 0 && !mock_no_drift)
            dy -= 0.8 * i / mock_ws.count;
        snprintf(mock_names[mock_nfiles], 16, "DSC_%04d.NEF",
                 ++mock_serial);
        snprintf(path, sizeof(path), "/tmp/calrun_%s",
                 mock_names[mock_nfiles]);
        if (write_nef(path, dx, dy)) return 9 << 8;
        mock_nfiles++;
    }
    mock_series_calls++;
    return mock_ws.count + 1;
}
static void m_prep(void *c, int r) { (void)c; (void)r; }
static int mock_ui[64], mock_nui;
static void m_ui(void *c, int code) {
    (void)c;
    if (mock_nui < 64) mock_ui[mock_nui++] = code;
}
static void m_fin(void *c) { (void)c; }
static int read_all(const char *, unsigned char *, int);
static void write_all(const char *, const unsigned char *, int);
static int h_crc16(const unsigned char *, int);
int run_cal_mock(void) {
    /* v56 Nikon 8: 4 cells twice (frame 5 = origin
     * again, adjusted independently like 32's frame 17) */
    static const unsigned char defpos[16] = {
        0,0, 28,0, 28,29, 0,29, 0,0, 28,0, 28,29, 0,29};
    static const int ideal[18] = {
        0,0, -256,0, -256,256, 0,256, 0,0,
        -256,0, -256,256, 0,256, 0,0};
    CalOps ops;
    int frames, status, i;
    memset(&ops, 0, sizeof(ops));
    ops.io.open = h_open; ops.io.read = h_read;
    ops.io.seek = h_seek; ops.io.close = h_close;
    ops.io.alloc = h_alloc; ops.io.log = h_log; ops.io.logi = h_logi;
    ops.io.flush = h_flush; ops.io.delay = h_delay;
    ops.open_mode = m_open_mode; ops.write = m_write;
    ops.scan = m_scan; ops.series = m_series;
    ops.prepare_round = m_prep; ops.finish = m_fin; ops.ui = m_ui;
    /* /tmp is small: gate NEFs would fill it mid-mock */
    if (system("rm -f /tmp/calgate_*.NEF /tmp/caltest*.NEF "
               "/tmp/calrun_DSC_*.NEF /tmp/calcache_*.NEF"))
        return 1;
    remove("/tmp/calrun_PIXELCAL.DAT");
    memset(&mock_ws, 0, sizeof(mock_ws));
    mock_nfiles = 0; mock_serial = 0; mock_series_calls = 0;
    frames = cal_prepare(&ops, &mock_ws, 1, 8, defpos, ideal, 1);
    printf("prepare frames=%d tabmask=%d\n", frames, mock_ws.valid_mask);
    if (frames != 9) return 1;
    status = cal_run(&ops, &mock_ws);
    printf("cal_run status=%d tabmask=%d files=%d pos=",
           status, mock_ws.valid_mask, mock_nfiles);
    for (i = 0; i < 8; i++)
        printf("%d,%d ", mock_ws.tables[1][2*i], mock_ws.tables[1][2*i+1]);
    printf("\n");
    if (status != 1 || !(mock_ws.valid_mask & 2)) return 1;
    /* v38 UI: shooting/analysing per round (round 1
     * drift-retries), prepare 50 first + before rounds
     * 2+, saving 3001 before final saved 1000 */
    {
        int j, ok = mock_nui >= 5 && mock_ui[mock_nui - 1] == 1000;
        printf("cal ui codes:");
        for (j = 0; j < mock_nui; j++) printf(" %d", mock_ui[j]);
        printf("\n");
        if (mock_ui[0] != 50 || mock_ui[1] != 1 ||
            mock_ui[2] != 101) ok = 0;
        if (mock_nui < 2 || mock_ui[mock_nui - 2] != 3001)
            ok = 0;
        for (j = 0; j + 1 < mock_nui; j++)
            if (mock_ui[j] >= 1 && mock_ui[j] <= 6 &&
                mock_ui[j + 1] != 100 + mock_ui[j]) ok = 0;
        if (!ok) return 1;
    }
    if (mock_series_calls < 3) return 1; /* retry + 2 valid */
    /* auto-load: fresh ws prepare picks saved table */
    {
        CalWs ws2; memset(&ws2, 0, sizeof(ws2));
        frames = cal_prepare(&ops, &ws2, 1, 8, defpos, ideal, 0);
        printf("reload frames=%d tabmask=%d pos1=%d,%d\n",
               frames, ws2.valid_mask, ws2.cur_pos[2], ws2.cur_pos[3]);
        if (frames != 8 || !(ws2.valid_mask & 2) ||
            ws2.cur_pos[2] != mock_ws.tables[1][2]) return 1;
    }
    /* v56: the same file with byte6 cleared is a diagonal
     * table -- bit dropped, defaults drive, 4/16 intact */
    {
        unsigned char b[184];
        int n = read_all("/tmp/calrun_PIXELCAL.DAT", b, sizeof(b)), crc;
        CalWs ws3;
        if (n < 112 || b[6] != 2) return 1;
        b[6] = 0;
        crc = h_crc16(b, 110);
        b[110] = (unsigned char)(crc >> 8);
        b[111] = (unsigned char)crc;
        write_all("/tmp/calrun_PIXELCAL.DAT", b, n);
        memset(&ws3, 0, sizeof(ws3));
        cal_prepare(&ops, &ws3, 1, 8, defpos, ideal, 0);
        printf("diagonal table dropped: mask=%d pos1=%d,%d\n",
               ws3.valid_mask, ws3.cur_pos[2], ws3.cur_pos[3]);
        if ((ws3.valid_mask & 2) || ws3.cur_pos[2] != defpos[2])
            return 1;
    }
    return 0;
}

/* ---- v43: 32 shots + PIXELCAL.DAT tail extension ---- */
int nef_cache_on;
static int h_crc16(const unsigned char *p, int n) {
    int crc = 0, i, b;
    for (i = 0; i < n; i++) {
        crc ^= p[i] << 8;
        for (b = 0; b < 8; b++) {
            crc = (crc & 0x8000) ? ((crc << 1) ^ 0x1021)
                                 : (crc << 1);
            crc &= 0xFFFF;
        }
    }
    return crc;
}
static int read_all(const char *path, unsigned char *buf, int max) {
    FILE *f = fopen(path, "rb"); int n;
    if (!f) return -1;
    n = (int)fread(buf, 1, max, f); fclose(f); return n;
}
static void write_all(const char *path, const unsigned char *buf,
                      int n) {
    FILE *f = fopen(path, "wb");
    fwrite(buf, 1, n, f); fclose(f);
}
static void mock_ops(CalOps *ops) {
    memset(ops, 0, sizeof(*ops));
    ops->io.open = h_open; ops->io.read = h_read;
    ops->io.seek = h_seek; ops->io.close = h_close;
    ops->io.alloc = h_alloc; ops->io.log = h_log;
    ops->io.logi = h_logi; ops->io.flush = h_flush;
    ops->io.delay = h_delay;
    ops->open_mode = m_open_mode; ops->write = m_write;
    ops->scan = m_scan; ops->series = m_series;
    ops->prepare_round = m_prep; ops->finish = m_fin;
    ops->ui = m_ui;
}
/* Z7II standard order x2 (make_menu_host_patches.py) */
static const unsigned char def32[64] = {
    0,0, 28,0, 28,29, 0,29, 23,0, 40,0, 40,29, 23,29,
    23,23, 40,23, 40,44, 23,44, 0,23, 28,23, 28,44, 0,44,
    0,0, 28,0, 28,29, 0,29, 23,0, 40,0, 40,29, 23,29,
    23,23, 40,23, 40,44, 23,44, 0,23, 28,23, 28,44, 0,44};
static const int ideal32[66] = {
    0,0, -256,0, -256,256, 0,256, -128,0, -384,0, -384,256,
    -128,256, -128,128, -384,128, -384,384, -128,384, 0,128,
    -256,128, -256,384, 0,384,
    0,0, -256,0, -256,256, 0,256, -128,0, -384,0, -384,256,
    -128,256, -128,128, -384,128, -384,384, -128,384, 0,128,
    -256,128, -256,384, 0,384, 0,0};
int run_pixel32_tests(void) {
    static const unsigned char def4[8] = {0,0, 28,0, 28,29, 0,29};
    static const int ideal4[10] = {0,0, -256,0, -256,256,
                                   0,256, 0,0};
    /* real-camera 4-shot table (v42, 2026-12-17) */
    static const unsigned char saved4[8] = {0,0, 28,0, 28,26, 0,26};
    unsigned char v1[112], buf[256], ext0[72];
    CalOps ops; CalWs ws; int i, n, status, fail = 0;
    /* /tmp is small and the earlier tests left ~40 NEFs */
    if (system("rm -f /tmp/calgate_*.NEF /tmp/caltest*.NEF "
               "/tmp/calrun_DSC_*.NEF")) return 1;
    nef_cache_on = 1;
    mock_ops(&ops);
    /* adjust: frame 17 (index 16) counts in maxerr,
     * negative correction saturates at 0 (u8 clamp),
     * positive correction moves it independently */
    {
        unsigned char pos[66], out[66];
        int err[66], meas[66];
        memset(pos, 0, sizeof(pos)); memcpy(pos, def32, 64);
        memset(err, 0, sizeof(err)); memset(meas, 0, sizeof(meas));
        err[32] = -120; err[33] = 120;
        if (cal_adjust(pos, out, 32, meas, err) != 120 ||
            out[32] || out[33]) fail = 1;
        err[32] = 100; err[33] = -100;
        if (cal_adjust(pos, out, 32, meas, err) != 100 ||
            out[32] != 4 || out[33] != 4 ||
            out[0] || out[1] || out[64] || out[65]) fail = 1;
        printf("v43 adjust frame17 clamp/independent %s\n",
               fail ? "FAIL" : "ok");
    }
    /* old 112B v1 fixture */
    memset(v1, 0, sizeof(v1));
    memcpy(v1, "Z6PC", 4); v1[4] = 1; v1[5] = 1;
    memcpy(v1 + 8, saved4, 8);
    i = h_crc16(v1, 110); v1[110] = i >> 8; v1[111] = i;
    write_all("/tmp/calrun_PIXELCAL.DAT", v1, 112);
    memset(&ws, 0, sizeof(ws));
    if (cal_prepare(&ops, &ws, 0, 4, def4, ideal4, 0) != 4 ||
        ws.valid_mask != 1 || memcmp(ws.cur_pos, saved4, 8))
        fail = 1;
    memset(&ws, 0, sizeof(ws));
    if (cal_prepare(&ops, &ws, 3, 32, def32, ideal32, 1) != 33 ||
        ws.valid_mask != 1 || memcmp(ws.cur_pos, def32, 64) ||
        ws.cur_pos[64] || ws.cur_pos[65]) fail = 1;
    printf("v43 old112: 4 table intact, 32 = defaults %s\n",
           fail ? "FAIL" : "ok");
    /* 33-shot calibration over a 50-photo card (64-record
     * newest window shifts every round), exact level
     * model; the saved 4 table must survive byte-exact */
    memset(&mock_ws, 0, sizeof(mock_ws));
    mock_nfiles = 0; mock_serial = 0; mock_series_calls = 0;
    mock_model32 = 1; mock_no_drift = 1; mock_nui = 0;
    for (i = 0; i < 50; i++)
        snprintf(mock_names[mock_nfiles++], 16, "DSC_%04d.NEF",
                 ++mock_serial);
    if (cal_prepare(&ops, &mock_ws, 3, 32, def32, ideal32, 1)
            != 33) fail = 1;
    status = cal_run(&ops, &mock_ws);
    printf("v43 cal32 status=%d tabmask=%d rounds=%d files=%d\n",
           status, mock_ws.valid_mask, mock_series_calls,
           mock_nfiles);
    if (status != 1 || mock_ws.valid_mask != 9) fail = 1;
    n = read_all("/tmp/calrun_PIXELCAL.DAT", buf, sizeof(buf));
    v1[6] = 2;   /* v56 pattern byte joins on any save */
    i = h_crc16(v1, 110); v1[110] = i >> 8; v1[111] = i;
    if (n != 184 || memcmp(buf, v1, 112)) fail = 1;
    if (memcmp(buf + 112, "Z6P2", 4) || buf[116] != 8 ||
        buf[117] || h_crc16(buf + 112, 70) !=
            ((buf[182] << 8) | buf[183])) fail = 1;
    memcpy(ext0, buf + 112, 72);
    /* v42 parser on the new file: first 112 only */
    if (memcmp(buf, "Z6PC", 4) || buf[4] != 1 ||
        (buf[5] & 7) != 1 ||
        h_crc16(buf, 110) != ((buf[110] << 8) | buf[111]) ||
        memcmp(buf + 8, saved4, 8)) fail = 1;
    memset(&ws, 0, sizeof(ws));
    if (cal_prepare(&ops, &ws, 3, 32, def32, ideal32, 0) != 32 ||
        ws.valid_mask != 9 ||
        memcmp(ws.cur_pos, buf + 118, 64)) fail = 1;
    printf("v43 save184: v1 byte-exact + ext, reload32 %s\n",
           fail ? "FAIL" : "ok");
    /* calibrating 4 afterwards must not drop the 32 table */
    memset(&mock_ws, 0, sizeof(mock_ws));
    mock_nfiles = 0; mock_serial = 0; mock_series_calls = 0;
    if (cal_prepare(&ops, &mock_ws, 0, 4, def4, ideal4, 1) != 5)
        fail = 1;
    status = cal_run(&ops, &mock_ws);
    n = read_all("/tmp/calrun_PIXELCAL.DAT", buf, sizeof(buf));
    printf("v43 recal4 status=%d tabmask=%d len=%d\n",
           status, mock_ws.valid_mask, n);
    if (status != 1 || n != 184 || memcmp(buf + 112, ext0, 72) ||
        buf[5] != 1) fail = 1;
    /* corrupt / truncated extension: v1 stands alone */
    buf[130] ^= 0x40;
    write_all("/tmp/calrun_PIXELCAL.DAT", buf, 184);
    memset(&ws, 0, sizeof(ws));
    cal_prepare(&ops, &ws, 3, 32, def32, ideal32, 0);
    if (ws.valid_mask != 1 || memcmp(ws.cur_pos, def32, 64))
        fail = 1;
    memset(&ws, 0, sizeof(ws));
    cal_prepare(&ops, &ws, 0, 4, def4, ideal4, 0);
    if (ws.valid_mask != 1 ||
        memcmp(ws.cur_pos, mock_ws.tables[0], 8)) fail = 1;
    buf[130] ^= 0x40;
    write_all("/tmp/calrun_PIXELCAL.DAT", buf, 150);
    memset(&ws, 0, sizeof(ws));
    cal_prepare(&ops, &ws, 3, 32, def32, ideal32, 0);
    if (ws.valid_mask != 1 || memcmp(ws.cur_pos, def32, 64))
        fail = 1;
    printf("v43 bad ext rejects only ext %s\n",
           fail ? "FAIL" : "ok");
    mock_model32 = 0; mock_no_drift = 0; nef_cache_on = 0;
    return fail;
}
