/* Z6 pixel-shift in-camera calibration core (v33).
 * Freestanding C, fixed-point only (no float, no 64-bit
 * division libcalls): compiled for Thumb and embedded in
 * PIXEL.PATCH; the same source is host-tested against
 * synthetic NEFs (test_cal_host.c).
 *
 * Registration: green-sublattice patches (one CFA green
 * parity, spacing 2 raw px), Lucas-Kanade translation
 * with an offset term, median over patches.  Shifts are
 * image-content shift in px, Q8 fixed point: frame B
 * content = frame A content shifted by (dx,dy), i.e.
 * B(p) ~= A(p - s).  Command x>0 measured dx<0 on the
 * real camera, command y>0 measured dy>0 (v21-v26 logs).
 */
#ifndef CAL_CORE_H
#define CAL_CORE_H

typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
typedef int i32;
typedef long long i64;
typedef unsigned long long u64;

typedef struct {
    void *ctx;
    int (*open)(void *ctx, const char *path);          /* fd>=0 / <0 */
    int (*read)(void *ctx, int fd, void *buf, int len);/* bytes / <0 */
    int (*seek)(void *ctx, int fd, int off, int whence);/* pos / <0 */
    int (*close)(void *ctx, int fd);
    void *(*alloc)(void *ctx, int size);               /* 0 = fail */
    void (*log)(void *ctx, const char *s);
    void (*logi)(void *ctx, int v);                    /* signed dec */
    /* v33: flush = write accumulated log to card NOW
     * (progress must survive a hang/power-off mid-
     * analysis; v32 buffered CALREG lines in RAM and
     * flushed only after the whole round, so the real
     * log stopped at CALNEW).  delay = task sleep ms,
     * called between patches so the worker yields
     * during the long registration compute.  Either
     * may be NULL (host tests). */
    void (*flush)(void *ctx);
    void (*delay)(void *ctx, int ms);
} CalIO;

/* Register frames[1..n-1] against frames[0].
 * paths: n NEF paths (n = count+1, last = centre frame).
 * ideal_q8: n*2 ideal content shift per frame (Q8 px).
 * meas_q8 / err_q8: n*2 outputs, zeroed first.
 * Drift-corrected meas, err = meas - ideal; centre
 * meas is corrected to 0 and centre err carries the
 * raw drift (Q8) for logging.  On a late failure the
 * completed frames' meas/err stay valid (raw err,
 * drift-corrected when the drift gate itself failed).
 * Returns 0 ok, <0 fail reason:
 *  -1 open, -2 tiff parse, -3 no raw IFD, -4 alloc,
 *  -5 read, -7 bad args, -8 <2 patches in window,
 *  -9 patch spread >64 Q8, -10 drift >48 Q8
 *  (3/16 px, v37 = Z7II drift limit), -11 LK texture/singular
 *  on >=3 of 4 patches.  (-6 retired in v31.) */
int cal_register(const CalIO *io, const char *const *paths, int n,
                 const int *ideal_q8, int *meas_q8, int *err_q8);

/* Adjust command positions (n*2 bytes, frame0 and centre
 * stay 0,0) from this round's errors.  v43: the 32-shot
 * frame 17 (index 16, origin repeated, Z7II standard
 * order) is adjusted independently like any other
 * non-anchor frame and counts in maxerr; commands are
 * u8 clamped 0..80, so a correction that would need a
 * negative command saturates at 0 (no negative drive).  Sign (real
 * camera): command x>0 -> content dx<0, so pos.x moves
 * with err.x; command y>0 -> dy>0, so pos.y moves
 * against err.y.  Deadband |err|<=32 Q8, step
 * err*20/256 units (~28 units/px x, ~29 y, damped),
 * clamped +-4/round, pos 0..80.
 * Returns max |err| Q8 over frames 1..count-1. */
int cal_adjust(const u8 *pos_in, u8 *pos_out, int count,
               const int *meas_q8, const int *err_q8);

#endif

/* ---- v28 orchestration (rounds / table / diff) ---- */
typedef struct {
    char name[16];
    int sub;             /* dir index, 0xff = DCIM root */
    int attr, date, time;
    unsigned size_lo, size_hi;
} CalRecord;             /* 40 bytes, matches asm scan */

typedef struct CalWs {
    u8 cur_pos[66];      /* +0x00 frame loop reads this */
    u8 pos_out[66];
    u8 tables[3][32];    /* 4/8/16 saved positions (v1 file) */
    u8 tab32[64];        /* v43: 32-shot table (file ext) */
    int valid_mask;      /* bit0..2 = 4/8/16, bit3 = 32 */
    int count, idx, snap_cal;
    int ideal_q8[66];
    int meas_q8[66];
    int err_q8[66];
    const char *paths[33];
    char path_bufs[33][64];
    CalRecord baseline[64];
    char base_dirs[12][16];
    int base_count, base_ndirs;
    CalRecord current[64];
    char cur_dirs[12][16];
    int cur_count, cur_ndirs;
    int new_idx[33];
    u8 file_buf[192];    /* 112 v1 + 72 ext = 184 */
    /* v47 NEF marker plans (appended: every earlier
     * offset, valid_mask +292 included, is unchanged).
     * One per frame: what prevalidation proved about the
     * file and where its marker will go, so a mid-group
     * failure can put committed pointers back. */
    struct {
        u32 size;        /* scandir size == lseek END */
        u32 ptr_at;      /* EXIF MakerNote entry +4 */
        u32 note_off, note_len;   /* stock note */
        u32 start;       /* append offset (even) */
        int committed;   /* pointer now points at new note */
        u32 root;        /* stock IFD0 offset (TIFF header +4) */
        u32 nx_root;     /* appended no-XMP IFD0, 8/32 only */
        int nx_state;    /* 0 stock dir, 1 switched, 2 no XMP */
    } mark[32];
} CalWs;

/* Extended IO for orchestration; cal_register uses the
 * first fields only.  open mode: 0 read, 1 write-truncate,
 * 2 read/write existing file, no create, no truncate
 * (stock flags=2, decoded 2026-12-17; v47 NEF marker). */
typedef struct {
    CalIO io;
    int (*open_mode)(void *ctx, const char *path, int mode);
    int (*write)(void *ctx, int fd, const void *buf, int len);
    /* scan DCIM NEFs into records/dirs; 0 ok */
    int (*scan)(void *ctx, CalRecord *recs, int max,
                int *count, char (*dirs)[16], int *ndirs);
    /* run one series; returns abort<<8 | frames done */
    int (*series)(void *ctx);
    void (*prepare_round)(void *ctx, int round);
    void (*finish)(void *ctx);
    /* calibration UI prompt (may be NULL), Z7II wording:
     * 50 preparing, 1..6 shooting round n, 101..106
     * analysing round n, 3001 saving, 1000 saved,
     * 2001 drift / 2002 registration (RAW alignment
     * unreliable), 2003 not converged, 2004 capture/
     * scan failed, 2005 canceled, 2006 save failed.
     * Called only at prepare/round/analysis/save/final
     * boundaries, never between a move and its capture. */
    void (*ui)(void *ctx, int code);
    /* v53 unified cancel (may be NULL): nonzero once the
     * package's cancel latch is set (half/full press, menu
     * re-entry, video).  cal_run checks it only at round
     * boundaries -- before a round, after its series and
     * after analysis, before any adjust or table save --
     * so an exposure or an analysis is never cut in the
     * middle, and a cancel pressed during analysis can
     * neither be swallowed by the next round nor save a
     * table the user just cancelled. */
    int (*canceled)(void *ctx);
} CalOps;

/* Load PIXELCAL.DAT (if valid), fill cur_pos/ideal for
 * count idx (0/1/2/3 = 4/8/16/32) from saved table or the
 * supplied defaults.  Returns frames to shoot
 * (count, or count+1 when snap_cal). */
int cal_prepare(const CalOps *ops, CalWs *ws, int idx, int count,
                const u8 *default_pos, const int *ideal_q8,
                int snap_cal);

/* Full calibration: baseline scan, up to 6 rounds of
 * series + diff + register + adjust; saves the table
 * for this count only when a round >=2 passes with
 * max |err| <= 0.125 px.  Waste frames are NOT deleted.
 * Returns cal_status 1 saved / 2 skip / 3 fail. */
int cal_run(const CalOps *ops, CalWs *ws);

/* v47 in-camera NEF pixel-shift marker (normal series
 * only; calibration waste frames are never marked).
 * nef_mark_baseline scans DCIM before the series and
 * snapshots it; 1 = marking may run afterwards, 0 =
 * scan failed (shoot anyway, mark nothing).
 * nef_mark_series, after a fully successful series:
 * rescans (the asm scan waits for capture idle and
 * FAILS on its 10 s bound, so a card still writing
 * marks nothing), diffs exactly count new NEFs,
 * prevalidates EVERY file before writing any, then
 * per file appends an expanded MakerNote copy at EOF,
 * closes, reopens, verifies size + old pointer +
 * appended bytes, and only then rewrites the 8-byte
 * EXIF MakerNote count/offset (Z7II two-stage shape).
 * Stock 0x51 is kept byte for byte; only 0x56 (group +
 * frame) and 0x5e (mode + slot) are added.  Modes are
 * Nikon's 1/2/3/4 with true grid cells (16 snake
 * converted; 8 = the 4 whole-pixel cells shot twice,
 * frame 1..8, slot 1..4 then 17..20, the Z7II
 * reference values).  8/32 then get a second, separate
 * stage (NX Studio derives 8/32 noise reduction from
 * XMP through a model table the Z6 is not in): with
 * the marker already committed and verified, an IFD0
 * copy without tag 700 is appended at EOF, read back
 * byte for byte, and only then the 4-byte TIFF header
 * pointer is switched to it -- the copy still points
 * at the stock EXIF, so RAW/EXIF/marker bytes never
 * move, and the stock IFD0 and XMP stay in the file
 * unreferenced (in-camera crop marks in that XMP no
 * longer apply to 8/32).  4/16 keep the stock
 * directory.  A marker failure stops the group and
 * rolls committed note pointers back; a directory
 * failure restores every switched header and leaves
 * the whole group marked with the stock directory
 * (valid photos, PC merge unaffected) -- never a
 * half-switched group.  Appended tails stay as
 * orphans either way.  No card log is written (the
 * trace is RAM-only).
 * v52: IO chunking only -- directories read whole and
 * the appended-note readback in 16KB pieces through a
 * fixed scratch after the note copy (same gates, same
 * byte-for-byte range, same order; details and the
 * arena arithmetic in cal_core.c).
 * Returns 1 = whole group marked, 0 = nothing marked
 * (or rolled back; the RAM trace says which). */
int nef_mark_baseline(const CalOps *ops, CalWs *ws);
int nef_mark_series(const CalOps *ops, CalWs *ws, int count);
