#include "crop_core.h"

/* GRID v4 crop mark; contract and rationale in crop_core.h.
 * No card log: the v3 diagnostic GRID.LOG came out after
 * camera verification, same rule as PIXEL/AF/REMOTE. */

#define POLL_MS 50
#define IDLE_STABLE_MS 1500
#define BASELINE_RETRY_MS 2000
#define PENDING_RETRY_MS 2000
#define PENDING_MAX_TRIES 5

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
static void memzero(void *p, int n) {
    u8 *b = (u8 *)p;
    while (n-- > 0) *b++ = 0;
}
static void memcopy(void *dst, const void *src, int n) {
    u8 *d = (u8 *)dst; const u8 *s = (const u8 *)src;
    while (n-- > 0) *d++ = *s++;
}
static int slen(const char *s) { int n = 0; while (s[n]) n++; return n; }
static int fold(int c) { return (c >= 'a' && c <= 'z') ? c - 32 : c; }
/* Case-folded compare of NUL-padded 16B names. */
static int name_cmp(const char *a, const char *b) {
    int i;
    for (i = 0; i < 16; i++) {
        int x = fold((u8)a[i]), y = fold((u8)b[i]);
        if (x != y) return x < y ? -1 : 1;
        if (!x) return 0;
    }
    return 0;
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
static int find_bytes(const u8 *buf, int len, const char *s, int last) {
    int n = slen(s), i, j, found = -1;
    for (i = 0; i + n <= len; i++) {
        for (j = 0; j < n; j++)
            if (buf[i + j] != (u8)s[j]) break;
        if (j == n) { found = i; if (!last) return i; }
    }
    return found;
}
int grd_xmp_patch(u8 *buf, int len, const char *text, int textlen) {
    int ins, i, run = -1, run_len = 0, cur = -1, cur_len = 0;
    if (find_bytes(buf, len, "crs:HasCrop", 0) >= 0) return 1;
    ins = find_bytes(buf, len, "</rdf:RDF>", 1);
    if (ins < 0 || find_bytes(buf, ins, "<rdf:RDF", 0) < 0) return -1;
    /* Longest whitespace/zero run at or after the insert point.
     * Adobe packets pad before <?xpacket end?>; Nikon may also
     * zero-fill the fixed tag -- either is expendable, and the
     * run is measured in the real file, never assumed. */
    for (i = ins; i <= len; i++) {
        int c = i < len ? buf[i] : -1;
        if (c == ' ' || c == '\t' || c == '\r' || c == '\n' || c == 0) {
            if (cur < 0) { cur = i; cur_len = 0; }
            cur_len++;
        } else {
            if (cur >= 0 && cur_len > run_len) { run = cur; run_len = cur_len; }
            cur = -1; cur_len = 0;
        }
    }
    if (run < 0 || run_len < textlen + 1) return -2;
    /* Shift [ins, run) right by textlen into the run; bytes
     * after the run (xpacket end etc.) do not move. */
    for (i = run - 1; i >= ins; i--) buf[i + textlen] = buf[i];
    memcopy(buf + ins, text, textlen);
    return 0;
}
int grd_diff(const GrdRecord *base, int nbase,
             const GrdRecord *cur, int ncur, int *out_idx, int max) {
    int i, j, n = 0;
    for (i = 0; i < ncur; i++) {
        int seen = 0;
        for (j = 0; j < nbase; j++)
            if (cur[i].size == base[j].size &&
                !name_cmp(cur[i].dir, base[j].dir) &&
                !name_cmp(cur[i].name, base[j].name)) { seen = 1; break; }
        if (!seen && n < max) out_idx[n++] = i;
    }
    return n;
}

/* ---------- DCIM scan (PIXEL scandir shape, window 128) ---------- */
static int rec_newer(const GrdRecord *a, const GrdRecord *b) {
    if (a->date != b->date) return a->date > b->date;
    if (a->time != b->time) return a->time > b->time;
    return name_cmp(a->name, b->name) > 0;
}
int grd_scan_cb(GrdWs *ws, const u8 *e) {
    /* FILESVC task.  Entry: shortname +0 [14], attr +0x20e,
     * date +0x210, time +0x212, size u64 +0x218 (PIXEL v27,
     * camera-proven).  Copy/validate only. */
    int n = 0, i, attr;
    char name[16];
    if (++ws->scan_calls > (ws->scan_mode ? 16384 : 4096)) {
        ws->scan_fail |= 2;
        return 1;                               /* stop */
    }
    memzero(name, 16);
    while (n < 13 && e[n]) {
        int c = e[n];
        if (c < 0x21 || c > 0x7e || c == '\\' || c == '/' || c == ':' ||
            c == '*' || c == '?' || c == '"' || c == '<' || c == '>' ||
            c == '|') return 0;
        name[n] = (char)c; n++;
    }
    if (!n || (n == 13 && e[13])) return 0;
    attr = e[0x20e];
    if (!ws->scan_mode) {                       /* subdirectories */
        int slot;
        if (!(attr & 0x10)) return 0;
        if (name[0] == '.' && (!name[1] || (name[1] == '.' && !name[2])))
            return 0;
        for (i = 0; i < ws->ndirs; i++)
            if (!name_cmp(name, ws->dirs[i])) return 0;
        if (ws->ndirs < GRD_MAX_DIRS) {
            slot = ws->ndirs++;
        } else {        /* keep the largest names (current folder) */
            slot = 0;
            for (i = 1; i < ws->ndirs; i++)
                if (name_cmp(ws->dirs[i], ws->dirs[slot]) < 0) slot = i;
            if (name_cmp(name, ws->dirs[slot]) <= 0) return 0;
        }
        memcopy(ws->dirs[slot], name, 16);
        return 0;
    }
    if ((attr & 0x10) || n < 5 || name[n - 4] != '.' ||
        fold((u8)name[n - 3]) != 'N' || fold((u8)name[n - 2]) != 'E' ||
        fold((u8)name[n - 1]) != 'F')
        return 0;
    {
        GrdRecord r;
        int slot;
        memzero(&r, sizeof(r));
        memcopy(r.dir, ws->scan_dir, 16);
        memcopy(r.name, name, 16);
        r.date = (u16)(e[0x210] | (e[0x211] << 8));
        r.time = (u16)(e[0x212] | (e[0x213] << 8));
        r.size = (u32)e[0x218] | ((u32)e[0x219] << 8) |
                 ((u32)e[0x21a] << 16) | ((u32)e[0x21b] << 24);
        if (e[0x21c] | e[0x21d] | e[0x21e] | e[0x21f])
            return 0;                           /* >4GB: not a Z6 NEF */
        for (i = 0; i < ws->cur_count; i++)
            if (!name_cmp(r.dir, ws->current[i].dir) &&
                !name_cmp(r.name, ws->current[i].name))
                return 0;                       /* 0x27/0x07 dedup */
        if (ws->cur_count < GRD_MAX_RECS) {
            slot = ws->cur_count++;
        } else {
            slot = 0;
            for (i = 1; i < ws->cur_count; i++)
                if (rec_newer(&ws->current[slot], &ws->current[i])) slot = i;
            if (!rec_newer(&r, &ws->current[slot])) return 0;
        }
        ws->current[slot] = r;
    }
    return 0;
}
static void build_path(char *dst, const char *dir, const char *name) {
    char *p = put_s(dst, "A:\\DCIM");
    if (dir && dir[0]) { *p++ = '\\'; p = put_s(p, dir); }
    if (name && name[0]) { *p++ = '\\'; p = put_s(p, name); }
    *p = 0;
}
static int scan_pass(const GrdOps *ops, GrdWs *ws, const char *dir,
                     int mask, int mode) {
    char path[48];
    int rc;
    memzero(ws->scan_dir, 16);
    if (dir) memcopy(ws->scan_dir, dir, 16);
    ws->scan_mode = mode;
    ws->scan_calls = 0;
    build_path(path, dir, 0);
    rc = ops->scandir(ops->ctx, path, mask);
    return rc == 0 || (u32)rc == 0x80000030u;   /* stock complete */
}
int grd_scan_all(const GrdOps *ops, GrdWs *ws) {
    int i;
    ws->ndirs = 0; ws->cur_count = 0;
    ws->scan_fail = 0;
    if (!scan_pass(ops, ws, 0, 0x10, 0)) return -1;
    if (!scan_pass(ops, ws, 0, 0x27, 1)) ws->scan_fail |= 1;
    if (!scan_pass(ops, ws, 0, 0x07, 1)) ws->scan_fail |= 1;
    for (i = 0; i < ws->ndirs; i++) {
        /* scan_dir is copied out of dirs[i] before the pass, and
         * NEF mode never writes dirs, so the loop is stable */
        if (!scan_pass(ops, ws, ws->dirs[i], 0x27, 1)) ws->scan_fail |= 1;
        if (!scan_pass(ops, ws, ws->dirs[i], 0x07, 1)) ws->scan_fail |= 1;
    }
    return ws->scan_fail ? -1 : 0;
}

/* ---------- NEF parse + in-place XMP patch ---------- */
typedef struct { const GrdOps *ops; int fd; u32 size; } Nef;

static int read_at(Nef *f, u32 off, void *buf, int len) {
    u8 *b = (u8 *)buf;
    if (off > f->size || (u32)len > f->size - off) return -1;
    if (f->ops->seek(f->ops->ctx, f->fd, (int)off, 0) < 0) return -1;
    while (len > 0) {
        int got = f->ops->read(f->ops->ctx, f->fd, b, len);
        if (got <= 0) return -1;
        b += got; len -= got;
    }
    return 0;
}
static int write_all(const GrdOps *ops, int fd, const u8 *b, int len) {
    while (len > 0) {           /* stock write may come back short */
        int got = ops->write(ops->ctx, fd, b, len);
        if (got <= 0) return -1;
        b += got; len -= got;
    }
    return 0;
}
static u16 le16(const u8 *p) { return (u16)(p[0] | (p[1] << 8)); }
static u32 le32(const u8 *p) {
    return (u32)p[0] | ((u32)p[1] << 8) | ((u32)p[2] << 16) |
           ((u32)p[3] << 24);
}
/* Find tag in the IFD at off; copies the 12B entry. 0 found. */
static int ifd_find(Nef *f, u32 off, int tag, u8 e[12]) {
    u8 hdr[2];
    int count, i;
    if (!off || read_at(f, off, hdr, 2)) return -1;
    count = le16(hdr);
    if (count <= 0 || count > 256) return -1;
    for (i = 0; i < count; i++) {
        if (read_at(f, off + 2 + (u32)i * 12, e, 12)) return -1;
        if (le16(e) == tag) return 0;
    }
    return 1;
}
int grd_mark_file(const GrdOps *ops, GrdWs *ws, const char *path,
                  u32 size, int ratio) {
    Nef f;
    u8 hdr[8], e[12], note_hdr[18], vals[8];
    u32 ifd0, xmp_off = 0, xmp_len = 0, exif, note;
    int w = 0, h = 0, micro[4], rc, textlen, i;
    char text[448];
    f.ops = ops; f.size = size;
    f.fd = ops->open_mode(ops->ctx, path, 2);   /* RW existing */
    if (f.fd < 0) return -1;
    rc = -3;
    /* Still being written (or replaced) => not this round.
     * size 0 = pending retry: the scandir size was the stale
     * one, so adopt the current end (the file has had the
     * retry interval to finish; every parse gate still runs). */
    {
        int end = ops->seek(ops->ctx, f.fd, 0, 2);
        if (end <= 0) { rc = -2; goto out; }
        if (!size) { size = (u32)end; f.size = size; }
        else if (end != (int)size) { rc = -2; goto out; }
    }
    if (read_at(&f, 0, hdr, 8) || hdr[0] != 'I' || hdr[1] != 'I' ||
        le16(hdr + 2) != 42)
        goto out;                               /* Z6 NEF is LE */
    ifd0 = le32(hdr + 4);
    if (ifd_find(&f, ifd0, 0x02BC, e)) { rc = -4; goto out; }
    xmp_len = le32(e + 4);
    xmp_off = le32(e + 8);
    if (le16(e + 2) != 1 || xmp_len < 512 || xmp_len > GRD_XMP_CAP ||
        xmp_off > size || xmp_len > size - xmp_off) { rc = -4; goto out; }
    if (ifd_find(&f, ifd0, 0x8769, e)) goto out;
    exif = le32(e + 8);
    if (ifd_find(&f, exif, 0x927C, e)) goto out;
    note = le32(e + 8);
    if (read_at(&f, note, note_hdr, 18) || note_hdr[0] != 'N' ||
        note_hdr[1] != 'i' || note_hdr[2] != 'k' || note_hdr[3] != 'o' ||
        note_hdr[4] != 'n')
        goto out;
    /* Inner IFD at note+18, value offsets relative note+10
     * (PIXEL parse_makernote, camera-proven).  CropArea
     * 0x0045: SHORT[4] left, top, width, height. */
    if (ifd_find(&f, note + 18, 0x0045, e)) { rc = -4; goto out; }
    if (le16(e + 2) != 3 || le32(e + 4) != 4 ||
        read_at(&f, note + 10 + le32(e + 8), vals, 8)) { rc = -4; goto out; }
    w = le16(vals + 4); h = le16(vals + 6);
    if (w < 500 || w > 12000 || h < 500 || h > 12000) { rc = -4; goto out; }
    if (read_at(&f, xmp_off, ws->xmp, (int)xmp_len)) goto out;
    memcopy(ws->xmp_orig, ws->xmp, (int)xmp_len);
    grd_crop_micro(w, h, ratio, micro);
    textlen = grd_xmp_text(micro, text);
    rc = grd_xmp_patch(ws->xmp, (int)xmp_len, text, textlen);
    if (rc == 1) { rc = 1; goto out; }          /* already marked */
    if (rc) { rc = -5; goto out; }
    /* One same-length write, then readback byte for byte; any
     * failure tries to put the stock packet back. */
    rc = -6;
    if (ops->seek(ops->ctx, f.fd, (int)xmp_off, 0) >= 0 &&
        !write_all(ops, f.fd, ws->xmp, (int)xmp_len)) {
        u8 chunk[1024];
        int done = 0, ok = 1;
        while (done < (int)xmp_len && ok) {
            int n = (int)xmp_len - done;
            if (n > 1024) n = 1024;
            if (read_at(&f, xmp_off + (u32)done, chunk, n)) ok = 0;
            for (i = 0; ok && i < n; i++)
                if (chunk[i] != ws->xmp[done + i]) ok = 0;
            done += n;
        }
        if (ok && ops->seek(ops->ctx, f.fd, 0, 2) == (int)size) rc = 0;
    }
    if (rc) {
        if (ops->seek(ops->ctx, f.fd, (int)xmp_off, 0) >= 0)
            write_all(ops, f.fd, ws->xmp_orig, (int)xmp_len);
    }
out:
    ops->close(ops->ctx, f.fd);
    return rc;
}

/* ---------- worker state machine ---------- */
static void take_baseline(const GrdOps *ops, GrdWs *ws) {
    if (!grd_scan_all(ops, ws)) {
        memcopy(ws->baseline, ws->current,
                ws->cur_count * (int)sizeof(GrdRecord));
        ws->base_count = ws->cur_count;
        ws->baseline_valid = 1;
    }
}
static int mark_one(const GrdOps *ops, GrdWs *ws, const GrdRecord *r,
                    int ratio, int adopt_size) {
    char path[48];
    build_path(path, r->dir, r->name);
    return grd_mark_file(ops, ws, path, adopt_size ? 0 : r->size, ratio);
}
static int retryable(int rc) { return rc == -1 || rc == -2 || rc == -6; }

static void process_episode(const GrdOps *ops, GrdWs *ws, int ratio) {
    int idx[GRD_MAX_RECS], n, i;
    if (grd_scan_all(ops, ws))
        return;         /* unreliable diff: keep the old baseline,
                         * the next episode rescans everything */
    n = grd_diff(ws->baseline, ws->base_count, ws->current,
                 ws->cur_count, idx, GRD_MAX_RECS);
    for (i = 0; i < n; i++) {
        const GrdRecord *r = &ws->current[idx[i]];
        int mrc = mark_one(ops, ws, r, ratio, 0);
        if (retryable(mrc) && ws->npending < GRD_MAX_PENDING) {
            ws->pending[ws->npending].rec = *r;
            ws->pending[ws->npending].ratio = ratio;
            ws->pending[ws->npending].tries = 1;
            ws->pending[ws->npending].next_ms =
                ops->now(ops->ctx) + PENDING_RETRY_MS;
            ws->npending++;
        }               /* pending full: dropped */
    }
    /* Baseline always follows, marked or not: retries live in
     * pending[], and a file must never be diffed twice. */
    memcopy(ws->baseline, ws->current,
            ws->cur_count * (int)sizeof(GrdRecord));
    ws->base_count = ws->cur_count;
}
static void process_pending(const GrdOps *ops, GrdWs *ws) {
    int i = 0;
    while (i < ws->npending) {
        u32 now = ops->now(ops->ctx);
        int rc;
        if ((i32)(now - ws->pending[i].next_ms) < 0) { i++; continue; }
        rc = mark_one(ops, ws, &ws->pending[i].rec,
                      ws->pending[i].ratio, 1);
        ws->pending[i].tries++;
        if (retryable(rc) && ws->pending[i].tries < PENDING_MAX_TRIES) {
            ws->pending[i].next_ms = now + PENDING_RETRY_MS;
            i++;
        } else {        /* done, deterministic, or gave up */
            ws->pending[i] = ws->pending[--ws->npending];
        }
    }
}

void grd_worker(const GrdOps *ops, GrdWs *ws) {
    u32 cfg[3], idle_since = 0, next_baseline = 0;
    int episode = 0, snap_ratio = 0;
    for (;;) {
        u32 busy, now;
        int active;
        ops->config(ops->ctx, cfg);
        active = cfg[0] && cfg[2];      /* frame on + mark on */
        if (!active) {
            /* Inactive = no scans at all; the baseline is
             * retaken on activation, so photos shot while the
             * frame/mark was off can never be marked later.
             * A pending retry from an active episode still
             * finishes (its snapshot was taken at the shot). */
            ws->baseline_valid = 0;
            episode = 0;
            if (ws->npending && !(ops->busy(ops->ctx) & GRD_BUSY_MASK))
                process_pending(ops, ws);
            ops->delay(ops->ctx, 500);
            continue;
        }
        busy = ops->busy(ops->ctx);
        now = ops->now(ops->ctx);
        if (!ws->baseline_valid) {
            if (!(busy & GRD_BUSY_MASK) &&
                (i32)(now - next_baseline) >= 0) {
                take_baseline(ops, ws);
                next_baseline = ops->now(ops->ctx) + BASELINE_RETRY_MS;
            }
            ops->delay(ops->ctx, POLL_MS);
            continue;
        }
        if (busy & (GRD_BUSY_MASK | GRD_FULL_BIT)) {
            if (!episode) {
                /* Snapshot at the first edge: the ratio the
                 * photographer shot with, by switch intent --
                 * never gated on the frame having been drawn. */
                episode = 1;
                snap_ratio = (int)cfg[1];
            }
            idle_since = 0;
        } else if (episode) {
            if (!idle_since) idle_since = now ? now : 1;
            if ((i32)(now - idle_since) >= IDLE_STABLE_MS) {
                episode = 0; idle_since = 0;
                process_episode(ops, ws, snap_ratio);
            }
        } else if (ws->npending) {
            process_pending(ops, ws);
        }
        ops->delay(ops->ctx, POLL_MS);
    }
}
