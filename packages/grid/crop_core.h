/* GRID crop-mark core (v4).
 *
 * After a capture episode (stock capture-busy bytes or a full
 * shutter press, then 1.5 s of stable idle), the worker task
 * rescans DCIM, diffs against the baseline taken when the
 * aspect frame + crop mark became active, and patches each new
 * NEF's embedded XMP packet IN PLACE: one rdf:Description with
 * the Adobe crs: crop (HasCrop / CropTop/Left/Bottom/Right /
 * CropAngle 0 / CropConstrainToWarp 0, the exact element shape
 * WonderLantern Z30 v44 camera-verified in ACR/Lightroom),
 * inserted before </rdf:RDF> and paid for out of the packet's
 * own whitespace/zero padding.  File size, every TIFF offset
 * and all stock bytes outside the XMP tag stay untouched; a
 * packet without enough padding is left alone.
 * JPEGs are not touched (NEF only).
 *
 * No card log (v4, same rule as PIXEL/AF/REMOTE): the v3
 * diagnostic GRID.LOG is gone -- never created, written or
 * touched, an old one on the card is left alone, and the
 * only files this core opens are the NEFs it marks.
 *
 * Coordinates are normalised per axis to the MakerNote
 * CropArea (0x0045) width/height read from the file itself --
 * Adobe's default crop of the stock RAW plane, the WL-Z30
 * assumption -- in sensor orientation, so portrait needs no
 * special case.  The frame is the same even-aligned inscribed
 * centred rectangle the live-view handler draws
 * (grd_frame_calc in grid_pkg.py).
 *
 * Freestanding C, no float, no 64-bit division libcalls
 * (div_i64 copied from pixel/cal_core.c).  All stock calls go
 * through GrdOps assembly wrappers (they preserve r4-r11);
 * the same source is host-tested in tests/test_grid_crop_host.c.
 */
#ifndef CROP_CORE_H
#define CROP_CORE_H

typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
typedef int i32;
typedef long long i64;
typedef unsigned long long u64;

#define GRD_MAX_RECS 128        /* newest-window records */
#define GRD_MAX_DIRS 12         /* largest DCIM subdirs (PIXEL) */
#define GRD_MAX_PENDING 32
#define GRD_XMP_CAP 16384       /* real Z6 tag is 12288 B */
#define GRD_WS_BYTES 65536u     /* worker malloc; asserted below */

typedef struct {
    char dir[16];               /* "" = DCIM root */
    char name[16];
    u32 size;
    u16 date, time;
} GrdRecord;                    /* 40 bytes */

typedef struct {
    void *ctx;                  /* package state */
    /* mode: 0 read, 1 write-truncate/create, 2 read/write
     * existing, no create, no truncate (PIXEL v47 contract;
     * this core only ever opens mode 2) */
    int (*open_mode)(void *ctx, const char *path, int mode);
    int (*read)(void *ctx, int fd, void *buf, int len);
    int (*write)(void *ctx, int fd, const void *buf, int len);
    int (*seek)(void *ctx, int fd, int off, int whence);
    int (*close)(void *ctx, int fd);
    /* stock scandir (path, attr mask, cb); cb is the assembly
     * trampoline into grd_scan_cb(ws, entry) */
    int (*scandir)(void *ctx, const char *path, int mask);
    void (*delay)(void *ctx, int ms);
    u32 (*now)(void *ctx);      /* stock millisecond clock */
    /* out = aspect_on, ratio idx, mark_on */
    void (*config)(void *ctx, u32 out[3]);
    /* packed capture state: busy bytes +1/+8/+0xe in bits
     * 0/8/16, bit24 capture-pending byte nonzero, bit25 full
     * shutter press (normal or vertical) */
    u32 (*busy)(void *ctx);
} GrdOps;

#define GRD_BUSY_MASK 0x01FFFFFFu   /* busy bytes + pending byte */
#define GRD_FULL_BIT  0x02000000u

typedef struct {
    GrdRecord baseline[GRD_MAX_RECS];
    GrdRecord current[GRD_MAX_RECS];
    int base_count, cur_count, baseline_valid;
    char dirs[GRD_MAX_DIRS][16];
    int ndirs;
    /* scandir callback state (callback runs in FILESVC task:
     * copy/validate only, no file/delay calls) */
    int scan_mode;              /* 0 subdirs, 1 NEF */
    char scan_dir[16];
    int scan_calls, scan_fail;
    struct {
        GrdRecord rec;
        int ratio, tries;
        u32 next_ms;
    } pending[GRD_MAX_PENDING];
    int npending;
    u8 xmp[GRD_XMP_CAP];
    u8 xmp_orig[GRD_XMP_CAP];
} GrdWs;

_Static_assert(sizeof(GrdWs) <= GRD_WS_BYTES, "ws fits malloc");
_Static_assert(sizeof(GrdRecord) == 40, "record 40B");

/* ---- pure logic (host-tested) ---- */
/* Even-aligned inscribed centred frame, mirror of the asm
 * grd_frame_calc: out = fw, fh, xoff, yoff. */
void grd_frame(int w, int h, int ratio, int out[4]);
/* Micro-units (1e6 = 1.0) left, top, right, bottom. */
void grd_crop_micro(int w, int h, int ratio, int out[4]);
/* crs: Description text for micro coords; returns length
 * (no NUL counted; buf NUL-terminated, >= 448 B). */
int grd_xmp_text(const int micro[4], char *buf);
/* Insert text before the last </rdf:RDF>, consuming textlen
 * bytes of the longest whitespace/zero run after it (at least
 * one padding byte must remain).  Same total length.
 * Returns 0 patched, 1 already has
 * crs:HasCrop, -1 no </rdf:RDF>, -2 padding too small. */
int grd_xmp_patch(u8 *buf, int len, const char *text, int textlen);
/* Indices of cur[] not in base[] by (dir, name, size). */
int grd_diff(const GrdRecord *base, int nbase,
             const GrdRecord *cur, int ncur, int *out_idx, int max);

/* ---- worker ---- */
int grd_scan_cb(GrdWs *ws, const u8 *entry);
int grd_scan_all(const GrdOps *ops, GrdWs *ws); /* 0 ok */
/* Mark one NEF.  0 marked, 1 already marked, <0 failure:
 * -1 open, -2 size != scandir size, -3 TIFF/EXIF parse,
 * -4 no XMP tag or CropArea, -5 XMP shape/padding,
 * -6 write/readback (original restore attempted).
 * -1/-2/-6 are retryable, the rest deterministic. */
int grd_mark_file(const GrdOps *ops, GrdWs *ws, const char *path,
                  u32 size, int ratio);
void grd_worker(const GrdOps *ops, GrdWs *ws);  /* never returns */

#endif
