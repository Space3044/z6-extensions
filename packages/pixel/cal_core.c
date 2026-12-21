#include "cal_core.h"

/* ---------- small helpers (no libc, no float) ---------- */
static int iabs(int v) { return v < 0 ? -v : v; }
static int clampi(int v, int lo, int hi) {
    return v < lo ? lo : (v > hi ? hi : v);
}
/* signed 64/64 division by shift-subtract (few calls) */
static i64 div_i64(i64 num, i64 den) {
    u64 n, d, q = 0;
    int neg = 0, i;
    if (den == 0) return 0;
    if (num < 0) { neg ^= 1; n = (u64)(-num); } else n = (u64)num;
    if (den < 0) { neg ^= 1; d = (u64)(-den); } else d = (u64)den;
    for (i = 63; i >= 0; i--) {
        if ((d << i) >> i != d) continue; /* overflow guard */
        if (n >= (d << i)) { n -= (d << i); q |= (u64)1 << i; }
    }
    return neg ? -(i64)q : (i64)q;
}
static void memzero(void *p, int n) {
    u8 *b = (u8 *)p;
    while (n-- > 0) *b++ = 0;
}

/* ---------- TIFF / NEF parsing ---------- */
typedef struct {
    const CalIO *io;
    int fd;
    int little;
    int w, h, bits, comp, samples;
    int strip_off[64];
    int strip_bytes[64];
    int nstrips;
    int rows_per_strip;
    int stride;          /* bytes per raw row */
    int gx, gy;          /* green sublattice parity */
    int crop_l, crop_t;  /* -1 unknown */
    int nef_comp;        /* MakerNote 0x93, -1 unknown */
    u8 *row;             /* stride bytes */
} Raw;

static int read_at(Raw *r, int off, void *buf, int len) {
    u8 *b = (u8 *)buf;
    if (r->io->seek(r->io->ctx, r->fd, off, 0) < 0) return -1;
    while (len > 0) {
        int got = r->io->read(r->io->ctx, r->fd, b, len);
        if (got <= 0) return -1;
        b += got; len -= got;
    }
    return 0;
}
static u16 rd16(Raw *r, const u8 *p) {
    return r->little ? (u16)(p[0] | (p[1] << 8))
                     : (u16)((p[0] << 8) | p[1]);
}
static u32 rd32(Raw *r, const u8 *p) {
    return r->little ? (u32)p[0] | ((u32)p[1] << 8) |
                       ((u32)p[2] << 16) | ((u32)p[3] << 24)
                     : ((u32)p[0] << 24) | ((u32)p[1] << 16) |
                       ((u32)p[2] << 8) | (u32)p[3];
}
static int type_size(int t) {
    if (t == 1 || t == 2 || t == 6 || t == 7) return 1;
    if (t == 3 || t == 8) return 2;
    if (t == 4 || t == 9 || t == 11 || t == 13) return 4;
    if (t == 5 || t == 10 || t == 12) return 8;
    return 0;
}
/* Read up to maxn numeric values of an IFD entry.
 * base = offset added to out-of-line value offsets
 * (0 normal, MakerNote inner base otherwise). */
static int entry_values(Raw *r, const u8 *e, int base,
                        u32 *out, int maxn) {
    int type = rd16(r, e + 2);
    u32 count = rd32(r, e + 4);
    int ts = type_size(type);
    u8 buf[256];
    int total, i, n;
    if (!ts || count == 0 || count > 4096) return -1;
    total = ts * (int)count;
    n = (int)count < maxn ? (int)count : maxn;
    if (total <= 4) {
        memzero(buf, 4);
        for (i = 0; i < total; i++) buf[i] = e[8 + i];
    } else {
        if (total > (int)sizeof(buf)) {
            /* read only the first maxn values */
            int want = ts * n;
            if (want > (int)sizeof(buf)) return -1;
            if (read_at(r, base + (int)rd32(r, e + 8), buf, want))
                return -1;
            total = want;
        } else if (read_at(r, base + (int)rd32(r, e + 8), buf, total))
            return -1;
    }
    for (i = 0; i < n; i++) {
        const u8 *p = buf + i * ts;
        if (ts == 1) out[i] = p[0];
        else if (ts == 2) out[i] = rd16(r, p);
        else if (ts == 4) out[i] = rd32(r, p);
        else out[i] = 0;
    }
    return n;
}

typedef struct {
    int w, h, bits, comp, samples, photometric;
    int strip_off[64], strip_bytes[64], nstrips, rows_per_strip;
    int cfa[4], have_cfa;
    int sub[4], nsub, exif, next;
} Ifd;

static int parse_ifd(Raw *r, int off, Ifd *d) {
    u8 hdr[2], e[12], tail[4];
    int count, i;
    memzero(d, sizeof(*d));
    d->rows_per_strip = -1;
    if (off <= 0 || read_at(r, off, hdr, 2)) return -1;
    count = rd16(r, hdr);
    if (count <= 0 || count > 256) return -1;
    for (i = 0; i < count; i++) {
        u32 v[64];
        int tag, n;
        if (read_at(r, off + 2 + i * 12, e, 12)) return -1;
        tag = rd16(r, e);
        switch (tag) {
        case 0x0100: if (entry_values(r, e, 0, v, 1) > 0) d->w = v[0]; break;
        case 0x0101: if (entry_values(r, e, 0, v, 1) > 0) d->h = v[0]; break;
        case 0x0102: if (entry_values(r, e, 0, v, 1) > 0) d->bits = v[0]; break;
        case 0x0103: if (entry_values(r, e, 0, v, 1) > 0) d->comp = v[0]; break;
        case 0x0106: if (entry_values(r, e, 0, v, 1) > 0) d->photometric = v[0]; break;
        case 0x0115: if (entry_values(r, e, 0, v, 1) > 0) d->samples = v[0]; break;
        case 0x0116: if (entry_values(r, e, 0, v, 1) > 0) d->rows_per_strip = v[0]; break;
        case 0x0111:
            n = entry_values(r, e, 0, v, 64);
            if (n > 0) { int j; d->nstrips = n;
                for (j = 0; j < n; j++) d->strip_off[j] = v[j]; }
            break;
        case 0x0117:
            n = entry_values(r, e, 0, v, 64);
            if (n > 0) { int j;
                for (j = 0; j < n; j++) d->strip_bytes[j] = v[j]; }
            break;
        case 0x828E:
            n = entry_values(r, e, 0, v, 4);
            if (n == 4) { int j; d->have_cfa = 1;
                for (j = 0; j < 4; j++) d->cfa[j] = v[j]; }
            break;
        case 0x014A:
            n = entry_values(r, e, 0, v, 4);
            if (n > 0) { int j; d->nsub = n;
                for (j = 0; j < n; j++) d->sub[j] = v[j]; }
            break;
        case 0x8769: if (entry_values(r, e, 0, v, 1) > 0) d->exif = v[0]; break;
        default: break;
        }
    }
    if (read_at(r, off + 2 + count * 12, tail, 4) == 0)
        d->next = (int)rd32(r, tail);
    return 0;
}

static void copy_ifd(Ifd *dst, const Ifd *src) {
    u8 *d = (u8 *)dst; const u8 *s = (const u8 *)src;
    int i; for (i = 0; i < (int)sizeof(Ifd); i++) d[i] = s[i];
}
static int ifd_is_raw(const Ifd *d) {
    return d->w >= 4000 && d->h >= 2000 && d->samples == 1 &&
           d->bits == 14 && d->nstrips >= 1 &&
           (d->comp == 1 || d->comp == 34713) &&
           d->photometric == 32803;
}

/* MakerNote: NEFCompression + CropArea (best effort). */
static void parse_makernote(Raw *r, int exif_off) {
    u8 hdr[2], e[12], note_hdr[18];
    int count, i, note = 0;
    if (!exif_off || read_at(r, exif_off, hdr, 2)) return;
    count = rd16(r, hdr);
    if (count <= 0 || count > 256) return;
    for (i = 0; i < count; i++) {
        u32 v[4];
        if (read_at(r, exif_off + 2 + i * 12, e, 12)) return;
        if (rd16(r, e) == 0x927C &&
            entry_values(r, e, 0, v, 1) > 0)
            note = (int)v[0];
    }
    if (!note || read_at(r, note, note_hdr, 18)) return;
    if (note_hdr[0] != 'N' || note_hdr[1] != 'i' ||
        note_hdr[2] != 'k' || note_hdr[3] != 'o' ||
        note_hdr[4] != 'n') return;
    /* inner IFD at note+18, value offsets relative note+10 */
    if (read_at(r, note + 18, hdr, 2)) return;
    count = rd16(r, hdr);
    if (count <= 0 || count > 256) return;
    for (i = 0; i < count; i++) {
        u32 v[4];
        int tag;
        if (read_at(r, note + 20 + i * 12, e, 12)) return;
        tag = rd16(r, e);
        if (tag == 0x0093 && entry_values(r, e, note + 10, v, 1) > 0)
            r->nef_comp = (int)v[0];
        if (tag == 0x0045 && entry_values(r, e, note + 10, v, 4) == 4) {
            r->crop_l = (int)v[0];
            r->crop_t = (int)v[1];
        }
    }
}

/* rowbuf/rowcap: caller-owned row buffer reused across
 * frames (v33: the arena is bump-only, so allocating a
 * fresh ~10.6KB row per frame ate ~180KB of the 768KB
 * arena in a 16-shot round on top of ~563KB of patches;
 * reuse keeps the worst case ~574KB).  NULL = alloc. */
static int raw_open(Raw *r, const CalIO *io, const char *path,
                    u8 *rowbuf, int rowcap) {
    u8 hdr[8];
    Ifd d, best;
    int have_best = 0, off, i;
    memzero(r, sizeof(*r));
    r->io = io; r->fd = -1; r->crop_l = r->crop_t = -1;
    r->nef_comp = -1; r->gx = 1; r->gy = 0;
    r->fd = io->open(io->ctx, path);
    if (r->fd < 0) return -1;
    if (read_at(r, 0, hdr, 8)) return -2;
    if (hdr[0] == 'I' && hdr[1] == 'I') r->little = 1;
    else return -2; /* packed-14 bit order is little-endian */
    if (rd16(r, hdr + 2) != 42) return -2;
    off = (int)rd32(r, hdr + 4);
    memzero(&best, sizeof(best));
    for (i = 0; i < 4 && off; i++) {
        int j;
        if (parse_ifd(r, off, &d)) return -2;
        if (ifd_is_raw(&d) &&
            (!have_best || d.w * d.h > best.w * best.h)) {
            copy_ifd(&best, &d); have_best = 1;
        }
        for (j = 0; j < d.nsub; j++) {
            Ifd s;
            if (parse_ifd(r, d.sub[j], &s) == 0 && ifd_is_raw(&s) &&
                (!have_best || s.w * s.h > best.w * best.h)) {
                copy_ifd(&best, &s); have_best = 1;
            }
        }
        if (d.exif) parse_makernote(r, d.exif);
        off = d.next;
    }
    if (!have_best) return -3;
    if (r->nef_comp != -1 && r->nef_comp != 10) return -3;
    r->w = best.w; r->h = best.h; r->bits = best.bits;
    r->comp = best.comp; r->samples = best.samples;
    r->nstrips = best.nstrips;
    r->rows_per_strip = best.rows_per_strip > 0
                        ? best.rows_per_strip : best.h;
    for (i = 0; i < best.nstrips; i++) {
        r->strip_off[i] = best.strip_off[i];
        r->strip_bytes[i] = best.strip_bytes[i];
    }
    if (best.have_cfa) {
        for (i = 0; i < 4; i++)
            if (best.cfa[i] == 1) { r->gx = i & 1; r->gy = i >> 1; break; }
    }
    /* stride from strip byte counts */
    if (r->nstrips == 1 && r->strip_bytes[0] > 0 &&
        r->strip_bytes[0] % r->h == 0)
        r->stride = r->strip_bytes[0] / r->h;
    else if (r->rows_per_strip > 0 && r->strip_bytes[0] > 0 &&
             r->strip_bytes[0] % r->rows_per_strip == 0)
        r->stride = r->strip_bytes[0] / r->rows_per_strip;
    else
        r->stride = (r->w * 14 + 7) / 8;
    if (r->stride < (r->w * 14 + 7) / 8 ||
        r->stride > (r->w * 14 + 7) / 8 + 64)
        return -3;
    if (rowbuf && r->stride + 8 <= rowcap) r->row = rowbuf;
    else r->row = (u8 *)io->alloc(io->ctx, r->stride + 8);
    if (!r->row) return -4;
    return 0;
}
static void raw_close(Raw *r) {
    if (r->fd >= 0) r->io->close(r->io->ctx, r->fd);
    r->fd = -1;
}
/* unpack one packed-14 sample from a row buffer */
static int sample14(const u8 *row, int x) {
    int bit = x * 14, byte = bit >> 3, sh = bit & 7;
    u32 v = (u32)row[byte] | ((u32)row[byte + 1] << 8) |
            ((u32)row[byte + 2] << 16);
    return (int)((v >> sh) & 0x3FFF);
}
static int raw_row(Raw *r, int y) {
    int strip, off;
    if (y < 0 || y >= r->h) return -1;
    strip = y / r->rows_per_strip;
    if (strip >= r->nstrips) return -1;
    off = r->strip_off[strip] +
          (y - strip * r->rows_per_strip) * r->stride;
    return read_at(r, off, r->row, r->stride);
}

/* ---------- patches + LK ---------- */
/* v33: 6 patches of 128 (was 4x160).  Real v32 round2
 * log: diagonal patches p0/p3 texture-failed on every
 * frame (target coverage/focus), leaving valid=1-2.
 * 6 patches on a 3x2 grid tolerate two dead patches;
 * arena 6*81920+tmp+rowbuf ~= 537KB of 768KB. */
#define PATCH 128
#define NPATCH 6
typedef struct {
    u16 *ref[NPATCH], *cur[NPATCH], *tmp;
    u16 *refc[NPATCH], *curc[NPATCH]; /* 80x80 coarse */
    int px[NPATCH], py[NPATCH]; /* green-plane origins */
    int gw, gh;                 /* green plane dims */
} Patches;

static int extract(Raw *r, Patches *p, u16 **dst) {
    int k, v, u;
    for (k = 0; k < NPATCH; k++) {
        for (v = 0; v < PATCH; v++) {
            int y = r->gy + 2 * (p->py[k] + v);
            u16 *o = dst[k] + v * PATCH;
            if (raw_row(r, y)) return -5;
            for (u = 0; u < PATCH; u++)
                o[u] = (u16)sample14(r->row,
                                     r->gx + 2 * (p->px[k] + u));
        }
        /* separable [1,2,1] smooth via tmp */
        for (v = 0; v < PATCH; v++)
            for (u = 0; u < PATCH; u++) {
                int a = dst[k][v * PATCH + (u > 0 ? u - 1 : u)];
                int b = dst[k][v * PATCH + u];
                int c = dst[k][v * PATCH +
                               (u < PATCH - 1 ? u + 1 : u)];
                p->tmp[v * PATCH + u] = (u16)((a + 2 * b + c + 2) >> 2);
            }
        for (v = 0; v < PATCH; v++)
            for (u = 0; u < PATCH; u++) {
                int a = p->tmp[(v > 0 ? v - 1 : v) * PATCH + u];
                int b = p->tmp[v * PATCH + u];
                int c = p->tmp[(v < PATCH - 1 ? v + 1 : v) * PATCH + u];
                dst[k][v * PATCH + u] = (u16)((a + 2 * b + c + 2) >> 2);
            }
    }
    return 0;
}
/* bilinear sample, coords Q8 samples, stride=size */
static int bilinear(const u16 *img, int size, int xq, int yq) {
    int x0 = xq >> 8, y0 = yq >> 8, fx = xq & 255, fy = yq & 255;
    int a, b, c, d;
    if (x0 < 0) { x0 = 0; fx = 0; }
    if (y0 < 0) { y0 = 0; fy = 0; }
    if (x0 > size - 2) { x0 = size - 2; fx = 256; }
    if (y0 > size - 2) { y0 = size - 2; fy = 256; }
    a = img[y0 * size + x0];     b = img[y0 * size + x0 + 1];
    c = img[(y0 + 1) * size + x0]; d = img[(y0 + 1) * size + x0 + 1];
    return ((a * (256 - fx) + b * fx) * (256 - fy) +
            (c * (256 - fx) + d * fx) * fy + 32768) >> 16;
}
static void downsample(const u16 *src, u16 *dst) {
    int u, v;
    for (v = 0; v < PATCH / 2; v++)
        for (u = 0; u < PATCH / 2; u++) {
            const u16 *a = src + (2 * v) * PATCH + 2 * u;
            dst[v * (PATCH / 2) + u] =
                (u16)((a[0] + a[1] + a[PATCH] + a[PATCH + 1] + 2) >> 2);
        }
}
/* LK one patch at one scale.  s = content shift in
 * Q8 samples of THIS level (fine green sample = 2 px,
 * coarse sample = 4 px), in/out.  *res = mean |residual|
 * (>>3 units) at the last iteration.  Returns 0 ok,
 * -11 no texture / singular Hessian.  v32: two-scale
 * (coarse 80 then fine 160) -- single-scale LK seeded
 * at ideal diverged out of the +-192 window on >=3 of
 * 4 patches in the real 2026-12-16 v31 round (frame2
 * ideal (-256,256), rc=-8, frames 3-4 never measured);
 * printed-text texture aliases on the green sublattice
 * and the linearisation only holds well under half a
 * green sample, so the coarse level (extra 2x2 box
 * filter, half the shift in samples) must pull the
 * seed in first, like Z7II's filtered registration. */
/* step = pixel subsample stride (v33: fine level uses
 * step 2 -- 74x74 samples per patch is plenty for a
 * translation fit and cuts the dominant cost 4x; v32
 * full-density two-scale + up to 5 seeds made a round
 * take so long with no log flush / no yield that the
 * camera was off before CALREG ever reached the card).
 * Returns 1 when the iterate diverges >192 level-Q8
 * from the seed (out of the +-192 px-Q8 window anyway;
 * sx/sy hold the diverged estimate for diag). */
static __attribute__((noinline)) int lk_patch(const u16 *A, const u16 *B, int size,
                                              int step,
                                              int *sx, int *sy, int *res) {
    int iter, u, v, sx0 = *sx, sy0 = *sy;
    *res = 1 << 28;
    for (iter = 0; iter < 6; iter++) {
        i64 Sxx = 0, Sxy = 0, Syy = 0, Sx = 0, Sy = 0;
        i64 Sxd = 0, Syd = 0, Sd = 0, Sabs = 0;
        int n = 0;
        for (v = 6; v < size - 6; v += step)
            for (u = 6; u < size - 6; u += step) {
                int bx = (u << 8) + *sx, by = (v << 8) + *sy;
                int bv = bilinear(B, size, bx, by);
                int gx = (bilinear(B, size, bx + 256, by) -
                          bilinear(B, size, bx - 256, by)) >> 4;
                int gy = (bilinear(B, size, bx, by + 256) -
                          bilinear(B, size, bx, by - 256)) >> 4;
                int r = (bv - A[v * size + u]) >> 3;
                Sxx += (i64)gx * gx; Sxy += (i64)gx * gy;
                Syy += (i64)gy * gy; Sx += gx; Sy += gy;
                Sxd += (i64)gx * r; Syd += (i64)gy * r;
                Sd += r; Sabs += r < 0 ? -r : r; n++;
            }
        *res = (int)div_i64(Sabs, n);
        /* centre (offset term) + average */
        { i64 mx = div_i64(Sx, n), my = div_i64(Sy, n);
          i64 md = div_i64(Sd, n);
          Sxx = div_i64(Sxx, n) - mx * mx;
          Sxy = div_i64(Sxy, n) - mx * my;
          Syy = div_i64(Syy, n) - my * my;
          Sxd = div_i64(Sxd, n) - mx * md;
          Syd = div_i64(Syd, n) - my * md; }
        if (Sxx < 16 || Syy < 16) return -11; /* texture */
        while (Sxx >= (1 << 20) || Syy >= (1 << 20) ||
               Sxy >= (1 << 20) || Sxy <= -(1 << 20)) {
            Sxx >>= 1; Sxy >>= 1; Syy >>= 1; Sxd >>= 1; Syd >>= 1;
        }
        {
            i64 det = Sxx * Syy - Sxy * Sxy;
            i64 numx, numy;
            int dx, dy;
            if (det * 4 <= Sxx * Syy) return -11;
            /* G * delta = -res; gradients >>4 and
             * residual >>3 cancel to delta Q8 samples
             * = 256 * num/det (v31 fine-level maths) */
            numx = Syy * Sxd - Sxy * Syd;
            numy = Sxx * Syd - Sxy * Sxd;
            dx = clampi((int)div_i64(-numx * 256, det), -64, 64);
            dy = clampi((int)div_i64(-numy * 256, det), -64, 64);
            *sx += dx; *sy += dy;
            if (iabs(*sx - sx0) > 192 || iabs(*sy - sy0) > 192)
                return 1; /* diverged out of window */
            if (iabs(dx) < 1 && iabs(dy) < 1) break;
        }
    }
    return 0;
}
/* Register one patch coarse->fine from a px-Q8 seed.
 * Returns 0 and px-Q8 shift, or -11 texture. */
static __attribute__((noinline)) int reg_patch(Patches *p, int k,
                                               int seedx, int seedy,
                                               int *sx, int *sy, int *res) {
    int cx = seedx / 4, cy = seedy / 4, fx, fy, rc;
    rc = lk_patch(p->refc[k], p->curc[k], PATCH / 2, 1, &cx, &cy, res);
    if (rc < 0) return rc;
    if (rc == 1 || iabs(cx * 4 - seedx) > 512 ||
        iabs(cy * 4 - seedy) > 512) {
        /* coarse already lands far out of window: skip
         * the expensive fine level, report the coarse
         * estimate with a sentinel residual so the
         * caller rejects it / retries another seed */
        *sx = cx * 4; *sy = cy * 4; *res = 1 << 27;
        return 0;
    }
    fx = cx * 2; fy = cy * 2; /* coarse Q8 -> green Q8 */
    rc = lk_patch(p->ref[k], p->cur[k], PATCH, 2, &fx, &fy, res);
    if (rc < 0) return rc;
    *sx = fx * 2; *sy = fy * 2; /* green Q8 -> px Q8 */
    if (rc == 1) *res = 1 << 27; /* diverged: never accept */
    return 0;
}
/* err = meas - ideal for frames 1..upto-1 (raw, i.e.
 * before drift correction when upto <= count).  Called
 * before every late failure so CALMEAS ex/ey are real
 * values, not zeroes or a previous round's leftovers. */
static __attribute__((noinline)) void fill_err(const int *ideal_q8, const int *meas_q8,
                     int *err_q8, int upto) {
    int i;
    const int *m = meas_q8 + 2, *d = ideal_q8 + 2;
    int *e = err_q8 + 2;
    for (i = 1; i < upto; i++, m += 2, d += 2, e += 2) {
        e[0] = m[0] - d[0];
        e[1] = m[1] - d[1];
    }
}
/* v33 progress: one line per frame, flushed to card
 * BEFORE the frame's compute, so a hang / power-off
 * during analysis leaves the exact frame it died on
 * (v32 log stopped at CALNEW with nothing after). */
/* v34: patch shifts are NOT one translation.  Real
 * v33 text-target round (valid=6, lkfail=0 every
 * frame): top row vs bottom row differed ~30-70 Q8
 * in x on every frame (f2 top -250/-238/-238, bottom
 * -320/-310/-308), a stable field-dependent gradient
 * (target tilt / IBIS rotation-scale), and the old
 * max-min spread gate (>64) rejected the round rc=-9
 * even though an affine fit shift = centre + a*X +
 * b*Y leaves residuals <=10 Q8 on all four frames.
 * The calibration estimand is the CENTRE translation,
 * so fit the affine field over patch centres and gate
 * on fit residual, not raw spread.  One patch may be
 * dropped (valid>=5) if that alone brings residuals
 * in -- a single bad lock must not kill the round,
 * but two disagreeing patches still fail rc=-9. */
static i64 det3(i64 a, i64 b, i64 c, i64 d, i64 e, i64 f,
                i64 g, i64 h, i64 i) {
    return a * (e * i - f * h) - b * (d * i - f * g) +
           c * (d * h - e * g);
}
static int rdiv256(i64 v) {
    return (int)div_i64(v + (v >= 0 ? 128 : -128), 256);
}
/* Fit one axis; basis [256,X,Y], X/Y normalised patch
 * centre coords in [-128,128].  Returns centre t. */
static int fit_axis(const int *xs, const int *ys,
                    const int *vs, int n, int drop,
                    int *coef_a, int *coef_b) {
    i64 nn = 0, sx = 0, sy = 0, sxx = 0, sxy = 0, syy = 0;
    i64 sv = 0, sxv = 0, syv = 0, det, T;
    int j;
    for (j = 0; j < n; j++) {
        if (j == drop) continue;
        nn++; sx += xs[j]; sy += ys[j];
        sxx += (i64)xs[j] * xs[j];
        sxy += (i64)xs[j] * ys[j];
        syy += (i64)ys[j] * ys[j];
        sv += vs[j]; sxv += (i64)xs[j] * vs[j];
        syv += (i64)ys[j] * vs[j];
    }
    det = det3(nn, sx, sy, sx, sxx, sxy, sy, sxy, syy);
    if (!det) { *coef_a = *coef_b = 0; return 0; }
    T = det3(256 * sv, sx, sy, 256 * sxv, sxx, sxy,
             256 * syv, sxy, syy);
    *coef_a = (int)div_i64(
        det3(nn, 256 * sv, sy, sx, 256 * sxv, sxy,
             sy, 256 * syv, syy), det);
    *coef_b = (int)div_i64(
        det3(nn, sx, 256 * sv, sx, sxx, 256 * sxv,
             sy, sxy, 256 * syv), det);
    return rdiv256((int)div_i64(T, det));
}
/* Affine centre + max residual over kept patches.
 * drop = index into shx/shy to exclude, -1 = none. */
static int fit_centre(Patches *p, const int *shk,
                      const int *shx, const int *shy,
                      int valid, int drop,
                      int *tx, int *ty) {
    int xs[NPATCH], ys[NPATCH], ax, bx, ay, by, j, mr = 0;
    for (j = 0; j < valid; j++) {
        int k = shk[j];
        xs[j] = (p->px[k] + PATCH / 2 - p->gw / 2) * 256 /
                (p->gw / 2);
        ys[j] = (p->py[k] + PATCH / 2 - p->gh / 2) * 256 /
                (p->gh / 2);
    }
    *tx = fit_axis(xs, ys, shx, valid, drop, &ax, &bx);
    *ty = fit_axis(xs, ys, shy, valid, drop, &ay, &by);
    for (j = 0; j < valid; j++) {
        int rx, ry;
        if (j == drop) continue;
        rx = shx[j] - (*tx + rdiv256((i64)ax * xs[j] +
                                     (i64)bx * ys[j]));
        ry = shy[j] - (*ty + rdiv256((i64)ay * xs[j] +
                                     (i64)by * ys[j]));
        if (iabs(rx) > mr) mr = iabs(rx);
        if (iabs(ry) > mr) mr = iabs(ry);
    }
    return mr;
}
static void reg_progress(const CalIO *io, int f) {
    if (!io->log || !io->logi) return;
    io->log(io->ctx, "CALREGSTART f=");
    io->logi(io->ctx, f);
    io->log(io->ctx, "\n");
    if (io->flush) io->flush(io->ctx);
}
int cal_register(const CalIO *io, const char *const *paths, int n,
                 const int *ideal_q8, int *meas_q8, int *err_q8) {
    Patches p;
    Raw r;
    u8 *rowbuf;
    int i, k, rc, count, first_rc = 0;
    if (!io || !paths || n < 5 || n > 33) return -7;
    count = n - 1;
    memzero(&p, sizeof(p));
    for (k = 0; k < NPATCH; k++) {
        p.ref[k] = (u16 *)io->alloc(io->ctx, PATCH * PATCH * 2);
        p.cur[k] = (u16 *)io->alloc(io->ctx, PATCH * PATCH * 2);
        p.refc[k] = (u16 *)io->alloc(io->ctx, PATCH * PATCH / 2);
        p.curc[k] = (u16 *)io->alloc(io->ctx, PATCH * PATCH / 2);
        if (!p.ref[k] || !p.cur[k] || !p.refc[k] || !p.curc[k])
            return -4;
    }
    p.tmp = (u16 *)io->alloc(io->ctx, PATCH * PATCH * 2);
    if (!p.tmp) return -4;
    rowbuf = (u8 *)io->alloc(io->ctx, 12288);
    if (!rowbuf) return -4;
    memzero(meas_q8, 8 * n);
    memzero(err_q8, 8 * n);
    reg_progress(io, 0);
    rc = raw_open(&r, io, paths[0], rowbuf, 12288);
    if (rc) { raw_close(&r); return rc; }
    p.gw = (r.w - r.gx + 1) / 2;
    p.gh = (r.h - r.gy + 1) / 2;
    p.px[0] = p.gw / 4 - PATCH / 2;     p.py[0] = p.gh / 4 - PATCH / 2;
    p.px[1] = p.gw / 2 - PATCH / 2;     p.py[1] = p.py[0];
    p.px[2] = 3 * p.gw / 4 - PATCH / 2; p.py[2] = p.py[0];
    p.px[3] = p.px[0]; p.py[3] = 3 * p.gh / 4 - PATCH / 2;
    p.px[4] = p.px[1]; p.py[4] = p.py[3];
    p.px[5] = p.px[2]; p.py[5] = p.py[3];
    rc = extract(&r, &p, p.ref);
    raw_close(&r);
    if (rc) return rc;
    for (k = 0; k < NPATCH; k++) downsample(p.ref[k], p.refc[k]);
    /* v33: register the centre (drift anchor) frame
     * FIRST and seed the other frames at
     * ideal + drift*i/count.  Real v32 round2: every
     * frame measured ~(+140,+65) Q8 from ideal (scene/
     * IBIS common-mode offset vs frame0), so the
     * +-192 window around ideal rejected true locks
     * (valid=1, rc=-8) even though patches agreed.
     * Window/retry are now around the drift seed; err
     * is still vs ideal after drift correction.  A
     * failed centre seeds drift=0 and still fails the
     * round (no table saved), diag preserved. */
    {
    int fi, driftx = 0, drifty = 0, centre_ok = 0;
    for (fi = 0; fi < n - 1; fi++) {
        int shx[NPATCH], shy[NPATCH], shk[NPATCH];
        int valid = 0, lk_fail = 0;
        int fit_tx = 0, fit_ty = 0, fit_res = 0, fit_in = 0;
        int diagx[NPATCH], diagy[NPATCH];
        int seedx, seedy, win;
        i = fi == 0 ? count : fi;
        seedx = ideal_q8[2 * i] +
                (centre_ok ? driftx * i / count : 0);
        seedy = ideal_q8[2 * i + 1] +
                (centre_ok ? drifty * i / count : 0);
        /* v35: window 320 for every frame (was centre
         * 320, others 192).  Real v34 4-shot round1 log
         * PIXEL-3241c9ac.LOG: centre drift (+111,-49),
         * f1 seed ideal+drift/4 = (-228,-12), all six
         * patches locked coherently at ~(-315,+208) --
         * 220 Q8 from the seed in y, outside +-192, so
         * valid=0 rc=-8 killed the round even though
         * f2/f3/f4 measured clean (valid=6, fit res
         * <=6).  The common-mode offset vs frame0 is
         * not linear in frame index (f3/f4 x offset is
         * the full +111, f2 ~0), so drift*i/count
         * seeding cannot centre the window reliably;
         * 320 Q8 = 1.25 px around the seed matches the
         * coarse-skip radius in reg_patch.  A coherent
         * far lock is still not trusted for position
         * adjustment: cal_adjust skips frames whose
         * drift-corrected err exceeds 160 Q8 and the
         * save gate (round>=2, maxerr<=32) is unchanged,
         * so a widened window cannot save a bad table. */
        /* v36: centre (drift anchor) window 512: real
         * v35 closing frame patches sat at y -296..-372
         * vs seed 0, so +-320 rejected the top row and
         * the valid=2 median (91,-301) was window-
         * truncated, not the centre translation.  Other
         * frames keep 320 around the drift seed. */
        win = i == count ? 512 : 320;
        reg_progress(io, i);
        rc = raw_open(&r, io, paths[i], rowbuf, 12288);
        if (rc) { raw_close(&r); fill_err(ideal_q8, meas_q8, err_q8, n); return rc; }
        rc = extract(&r, &p, p.cur);
        raw_close(&r);
        if (rc) { fill_err(ideal_q8, meas_q8, err_q8, n); return rc; }
        for (k = 0; k < NPATCH; k++) downsample(p.cur[k], p.curc[k]);
        for (k = 0; k < NPATCH; k++) {
            int bestx = 0, besty = 0, bestres = 1 << 28, have = 0;
            int have_diag = 0;
            int t, ox = 0, oy = 0;
            diagx[k] = diagy[k] = 0;
            /* v33: at most ONE retry seed, offset +-0.5px
             * toward the window from where the ideal seed
             * landed (v32 tried up to 5 seeds/patch, the
             * worst-case compute multiplier).  A diverged
             * candidate carries res=1<<27 and is never
             * accepted, only diagnosed. */
            for (t = 0; t < 2; t++) {
                int sx, sy, res;
                if (reg_patch(&p, k, seedx + ox, seedy + oy,
                              &sx, &sy, &res) != 0) {
                    if (t == 0) { ox = 128; oy = 128; }
                    continue;
                }
                if (res < (1 << 26) &&
                    iabs(sx - seedx) <= win &&
                    iabs(sy - seedy) <= win &&
                    res < bestres) {
                    bestx = sx; besty = sy; bestres = res; have = 1;
                    break;
                }
                if (!have_diag) {
                    diagx[k] = sx; diagy[k] = sy; /* for CALREG */
                    have_diag = 1;
                    ox = sx < seedx - 64 ? 128 :
                         sx > seedx + 64 ? -128 : 0;
                    oy = sy < seedy - 64 ? 128 :
                         sy > seedy + 64 ? -128 : 0;
                    if (!ox && !oy) { ox = 128; oy = -128; }
                }
            }
            if (have) {
                shx[valid] = bestx; shy[valid] = besty;
                shk[valid] = k; valid++;
                diagx[k] = bestx; diagy[k] = besty;
            } else if (!have_diag)
                lk_fail++; /* both seeds texture-failed */
            if (io->delay) io->delay(io->ctx, 2); /* yield */
        }
        /* v34 affine centre (valid>=4) with optional
         * single-patch drop; valid 2-3 keep median. */
        if (valid >= 4) {
            int drop, best_drop = -1, tx, ty, mr;
            fit_res = fit_centre(&p, shk, shx, shy, valid,
                                 -1, &fit_tx, &fit_ty);
            fit_in = valid;
            if (valid >= 5 && fit_res > 32)
                for (drop = 0; drop < valid; drop++) {
                    mr = fit_centre(&p, shk, shx, shy,
                                    valid, drop, &tx, &ty);
                    if (mr < fit_res) {
                        fit_res = mr; fit_tx = tx;
                        fit_ty = ty; best_drop = drop;
                        fit_in = valid - 1;
                    }
                }
            (void)best_drop;
        } else if (valid >= 2) {
            int a, b, cx[NPATCH], cy[NPATCH];
            for (a = 0; a < valid; a++) {
                cx[a] = shx[a]; cy[a] = shy[a];
            }
            for (a = 0; a < valid; a++)
                for (b = a + 1; b < valid; b++) {
                    if (cx[b] < cx[a]) { int t = cx[a]; cx[a] = cx[b]; cx[b] = t; }
                    if (cy[b] < cy[a]) { int t = cy[a]; cy[a] = cy[b]; cy[b] = t; }
                }
            fit_tx = valid & 1 ? cx[valid / 2]
                : (cx[valid / 2 - 1] + cx[valid / 2]) / 2;
            fit_ty = valid & 1 ? cy[valid / 2]
                : (cy[valid / 2 - 1] + cy[valid / 2]) / 2;
            fit_res = cx[valid - 1] - cx[0];
            if (cy[valid - 1] - cy[0] > fit_res)
                fit_res = cy[valid - 1] - cy[0];
            fit_in = valid;
        }
        if (io->log && io->logi) {
            io->log(io->ctx, "CALREG f=");
            io->logi(io->ctx, i);
            io->log(io->ctx, " valid=");
            io->logi(io->ctx, valid);
            io->log(io->ctx, " lkfail=");
            io->logi(io->ctx, lk_fail);
            io->log(io->ctx, " fit=");
            io->logi(io->ctx, fit_in);
            io->log(io->ctx, ",");
            io->logi(io->ctx, fit_res);
            for (k = 0; k < NPATCH; k++) {
                io->log(io->ctx, " p");
                io->logi(io->ctx, k);
                io->log(io->ctx, "=");
                io->logi(io->ctx, diagx[k]);
                io->log(io->ctx, ",");
                io->logi(io->ctx, diagy[k]);
            }
            io->log(io->ctx, "\n");
            if (io->flush) io->flush(io->ctx);
        }
        /* v32: a failed frame no longer aborts the round
         * measurement -- frames after it are still
         * measured and logged (v31 frame2 rc=-8 left
         * frames 3-4 zero and undiagnosable).  The first
         * failure rc is returned after the loop; no
         * table is saved on any failure (cal_run). */
        if (valid < 2) {
            if (!first_rc)
                first_rc = lk_fail >= NPATCH - 1 ? -11 : -8;
            continue;
        }
        /* v34: centre translation from the affine fit;
         * gate on residual (valid>=4: <=32 Q8 = 1/8 px,
         * same bar as table save; valid 2-3: raw spread
         * <=64 as before).  meas is filled either way
         * so CALMEAS err stays diagnostic on rc=-9. */
        meas_q8[2 * i] = fit_tx;
        meas_q8[2 * i + 1] = fit_ty;
        if (fit_res > (valid >= 4 ? 32 : 64)) {
            if (!first_rc) first_rc = -9; /* divergence */
        } else if (i == count) {
            driftx = fit_tx;
            drifty = fit_ty;
            centre_ok = 1;
        }
    }
    } /* fi loop */
    if (first_rc) {
        fill_err(ideal_q8, meas_q8, err_q8, n);
        return first_rc;
    }
    /* Drift from centre frame, linear in frame index.
     * Gate 48 Q8 = 3/16 px (v37, back to the Z7II
     * PIXEL_CAL_DRIFT_LIMIT; v31 widened to 160 and
     * v36 then spent 4 rounds adjusting on drift-
     * dominated rounds -- r4 drift (97,82), maxerr
     * 139, positions chased to 28,7/24,28/0,25 and
     * never converged).  A round drifting more than
     * 3/16 px is not usable for adjustment: rc=-10,
     * cal_run retries it without adjusting.  Centre
     * meas is corrected to 0, centre err keeps the
     * raw drift so cal_run can log it (CALDRIFT). */
    {
        int driftx = meas_q8[2 * count], drifty = meas_q8[2 * count + 1];
        for (i = 1; i < count; i++) {
            meas_q8[2 * i] -= driftx * i / count;
            meas_q8[2 * i + 1] -= drifty * i / count;
        }
        fill_err(ideal_q8, meas_q8, err_q8, count);
        meas_q8[2 * count] = meas_q8[2 * count + 1] = 0;
        err_q8[2 * count] = driftx;
        err_q8[2 * count + 1] = drifty;
        if (iabs(driftx) > 48 || iabs(drifty) > 48) return -10;
    }
    return 0;
}

int cal_adjust(const u8 *pos_in, u8 *pos_out, int count,
               const int *meas_q8, const int *err_q8) {
    int i, maxerr = 0;
    (void)meas_q8;
    for (i = 0; i <= count; i++) {
        pos_out[2 * i] = pos_in[2 * i];
        pos_out[2 * i + 1] = pos_in[2 * i + 1];
    }
    pos_out[0] = pos_out[1] = 0;
    pos_out[2 * count] = pos_out[2 * count + 1] = 0;
    for (i = 1; i < count; i++) {
        int ex = err_q8[2 * i], ey = err_q8[2 * i + 1];
        int dx = 0, dy = 0;
        if (iabs(ex) > maxerr) maxerr = iabs(ex);
        if (iabs(ey) > maxerr) maxerr = iabs(ey);
        /* v35 suspect frame: err >160 Q8 (0.625 px, the
         * drift gate) after drift correction is more
         * likely a coherent alias / IBIS jump than a
         * step-size error (real v34 f1 err ~(-87,+220)).
         * Keep its position unchanged for the next
         * round to re-measure; maxerr still counts it,
         * so this round can never save a table. */
        if (iabs(ex) > 160 || iabs(ey) > 160) continue;
        /* pos.x += err.x * units/px (dx falls as x rises);
         * pos.y -= err.y * units/px.  Damped 20/256, +-4. */
        if (iabs(ex) > 32) {
            dx = (ex * 20 + (ex > 0 ? 128 : -128)) / 256;
            if (dx == 0) dx = ex > 0 ? 1 : -1;
            dx = clampi(dx, -4, 4);
        }
        if (iabs(ey) > 32) {
            dy = (-ey * 20 + (ey < 0 ? 128 : -128)) / 256;
            if (dy == 0) dy = ey < 0 ? 1 : -1;
            dy = clampi(dy, -4, 4);
        }
        pos_out[2 * i] = (u8)clampi(pos_in[2 * i] + dx, 0, 80);
        pos_out[2 * i + 1] = (u8)clampi(pos_in[2 * i + 1] + dy, 0, 80);
    }
    return maxerr;
}

/* ---------- v28 orchestration ---------- */
static int crc16(const u8 *p, int n) {
    int crc = 0, i, b;
    for (i = 0; i < n; i++) {
        crc ^= p[i] << 8;
        for (b = 0; b < 8; b++) {
            crc = (crc & 0x8000) ? ((crc << 1) ^ 0x1021) : (crc << 1);
            crc &= 0xFFFF;
        }
    }
    return crc;
}
static void log_s(const CalOps *ops, const char *s) {
    if (ops->io.log) ops->io.log(ops->io.ctx, s);
}
static void log_i(const CalOps *ops, int v) {
    if (ops->io.logi) ops->io.logi(ops->io.ctx, v);
}
static void log_flush(const CalOps *ops) {
    if (ops->io.flush) ops->io.flush(ops->io.ctx);
}
static int ops_canceled(const CalOps *ops) {
    return ops->canceled && ops->canceled(ops->io.ctx);
}
/* v38 UI prompt: log line is additive and NOT flushed
 * here (the next scheduled flush carries it; no extra
 * card I/O is inserted before a series). */
static void ui_set(const CalOps *ops, int code) {
    log_s(ops, "CALUI code=");
    log_i(ops, code);
    log_s(ops, "\n");
    if (ops->ui) ops->ui(ops->io.ctx, code);
}
/* PIXELCAL.DAT v1 region (112B, the v42 format plus
 * one byte): 'Z6PC' ver1 valid_mask(bits0-2 only)
 * byte6 = 8-shot pattern (2 = Nikon 4 cells twice;
 * 0/anything else = the retired diagonal table, whose
 * bit is dropped on load so it can never drive the
 * two-pass series -- the menu shows 8 uncalibrated
 * and recalibration walks the new cells) rsvd,
 * 3x32B tables, zero pad, crc16 BE over 0..109.
 * Pre-v56 code ignores byte6, so downgrading PIXEL
 * with a two-pass 8 table on the card would misread
 * it as diagonal; recalibrate 8 after a downgrade.
 * v43 tail extension ONLY (72B at 112, present iff a
 * 32-shot table exists): 'Z6P2', ext_mask (bit3 only),
 * rsvd 0, 64B 32-shot table, crc16 BE over 112..181.
 * Old code reads exactly the first 112B and is
 * unaffected; new code reads an old 112B file as
 * "no 32 table"; a bad/truncated extension rejects
 * only the extension, never the v1 tables.  Save
 * always writes the v1 region from tables[]/bits0-2
 * plus the extension iff ws holds a 32 table, so
 * calibrating one count can never drop another. */
#define CALFILE_LEN 112
#define CALEXT_LEN 72
#define CALFILE_MAX (CALFILE_LEN + CALEXT_LEN)
static void table_load(const CalOps *ops, CalWs *ws) {
    int fd, got = 0, i, mask;
    ws->valid_mask = 0;
    fd = ops->open_mode(ops->io.ctx, "A:\\Z6\\PIXELCAL.DAT", 0);
    if (fd < 0) return;
    while (got < CALFILE_MAX) {
        int r = ops->io.read(ops->io.ctx, fd,
                             ws->file_buf + got, CALFILE_MAX - got);
        if (r <= 0) break;
        got += r;
    }
    ops->io.close(ops->io.ctx, fd);
    if (got < CALFILE_LEN) return;
    if (ws->file_buf[0] != 'Z' || ws->file_buf[1] != '6' ||
        ws->file_buf[2] != 'P' || ws->file_buf[3] != 'C' ||
        ws->file_buf[4] != 1) return;
    if (crc16(ws->file_buf, CALFILE_LEN - 2) !=
        ((ws->file_buf[CALFILE_LEN - 2] << 8) |
         ws->file_buf[CALFILE_LEN - 1])) return;
    mask = ws->file_buf[5] & 7;
    if (ws->file_buf[6] != 2)
        mask &= ~2;          /* diagonal 8 table: retired */
    for (i = 0; i < 96; i++) {
        u8 v = ws->file_buf[8 + i];
        if (v > 80) return;
        ws->tables[i >> 5][i & 31] = v;
    }
    for (i = 0; i < 3; i++)
        if ((mask & (1 << i)) &&
            (ws->tables[i][0] || ws->tables[i][1]))
            mask &= ~(1 << i);
    ws->valid_mask = mask;
    /* extension: any failure leaves v1 standing */
    if (got < CALFILE_MAX) return;
    {
        u8 *e = ws->file_buf + CALFILE_LEN;
        if (e[0] != 'Z' || e[1] != '6' || e[2] != 'P' ||
            e[3] != '2' || (e[4] & ~8) || e[5]) return;
        if (crc16(e, CALEXT_LEN - 2) !=
            ((e[CALEXT_LEN - 2] << 8) | e[CALEXT_LEN - 1]))
            return;
        if (!(e[4] & 8)) return;
        for (i = 0; i < 64; i++)
            if (e[6 + i] > 80) return;
        if (e[6] || e[7]) return;   /* frame0 = origin */
        for (i = 0; i < 64; i++) ws->tab32[i] = e[6 + i];
        ws->valid_mask |= 8;
    }
}
static int table_save(const CalOps *ops, CalWs *ws) {
    int fd, i, crc, put = 0, len = CALFILE_LEN;
    memzero(ws->file_buf, CALFILE_MAX);
    ws->file_buf[0] = 'Z'; ws->file_buf[1] = '6';
    ws->file_buf[2] = 'P'; ws->file_buf[3] = 'C';
    ws->file_buf[4] = 1;
    ws->file_buf[5] = (u8)(ws->valid_mask & 7);
    ws->file_buf[6] = 2;     /* 8 = Nikon 4 cells twice */
    for (i = 0; i < 96; i++)
        ws->file_buf[8 + i] = ws->tables[i >> 5][i & 31];
    crc = crc16(ws->file_buf, CALFILE_LEN - 2);
    ws->file_buf[CALFILE_LEN - 2] = (u8)(crc >> 8);
    ws->file_buf[CALFILE_LEN - 1] = (u8)crc;
    if (ws->valid_mask & 8) {
        u8 *e = ws->file_buf + CALFILE_LEN;
        e[0] = 'Z'; e[1] = '6'; e[2] = 'P'; e[3] = '2';
        e[4] = 8;
        for (i = 0; i < 64; i++) e[6 + i] = ws->tab32[i];
        crc = crc16(e, CALEXT_LEN - 2);
        e[CALEXT_LEN - 2] = (u8)(crc >> 8);
        e[CALEXT_LEN - 1] = (u8)crc;
        len = CALFILE_MAX;
    }
    fd = ops->open_mode(ops->io.ctx, "A:\\Z6\\PIXELCAL.DAT", 1);
    if (fd < 0) return -1;
    while (put < len) {
        int r = ops->write(ops->io.ctx, fd,
                           ws->file_buf + put, len - put);
        if (r <= 0) { ops->io.close(ops->io.ctx, fd); return -1; }
        put += r;
    }
    ops->io.close(ops->io.ctx, fd);
    return 0;
}
int cal_prepare(const CalOps *ops, CalWs *ws, int idx, int count,
                const u8 *default_pos, const int *ideal_q8,
                int snap_cal) {
    int i;
    ws->count = count; ws->idx = idx; ws->snap_cal = snap_cal;
    table_load(ops, ws);
    for (i = 0; i < count * 2; i++)
        ws->cur_pos[i] = !(ws->valid_mask & (1 << idx))
                         ? default_pos[i]
                         : idx == 3 ? ws->tab32[i]
                                    : ws->tables[idx][i];
    ws->cur_pos[2 * count] = ws->cur_pos[2 * count + 1] = 0;
    for (i = 0; i < (count + 1) * 2; i++)
        ws->ideal_q8[i] = ideal_q8[i];
    return snap_cal ? count + 1 : count;
}
static int name_eq(const char *a, const char *b) {
    int i;
    for (i = 0; i < 16; i++) {
        int ca = a[i], cb = b[i];
        if (ca >= 'a' && ca <= 'z') ca -= 32;
        if (cb >= 'a' && cb <= 'z') cb -= 32;
        if (ca != cb) return 0;
        if (!ca) return 1;
    }
    return 1;
}
static const char *dir_name(char (*dirs)[16], int ndirs, int sub) {
    static const char root[] = "";
    if (sub == 0xff || sub < 0 || sub >= ndirs) return root;
    return dirs[sub];
}
static int rec_in_baseline(CalWs *ws, const CalRecord *r) {
    int i;
    const char *rd = dir_name(ws->cur_dirs, ws->cur_ndirs, r->sub);
    for (i = 0; i < ws->base_count; i++) {
        const CalRecord *b = &ws->baseline[i];
        if (name_eq(r->name, b->name) &&
            name_eq(rd, dir_name(ws->base_dirs, ws->base_ndirs, b->sub)))
            return 1;
    }
    return 0;
}
static int name_cmp(const char *a, const char *b) {
    int i;
    for (i = 0; i < 16; i++) {
        int ca = a[i], cb = b[i];
        if (ca >= 'a' && ca <= 'z') ca -= 32;
        if (cb >= 'a' && cb <= 'z') cb -= 32;
        if (ca != cb) return ca < cb ? -1 : 1;
        if (!ca) return 0;
    }
    return 0;
}
/* v39: ordering key for the baseline diff.  The scan
 * keeps only the newest 64 records / 12 largest dirs,
 * so between rounds the window can shift in a way that
 * lets OLD files back in (a new DCIM folder evicts the
 * smallest dir, freeing window slots for older files
 * from the remaining dirs); those re-entrants are not
 * in the baseline snapshot and were counted as new
 * (scenario 64 after the subdir count fix: CALNEW
 * n=8).  True new frames are newer than every baseline
 * record, so candidates must also beat the baseline
 * maximum key (date, time, dir name, file name). */
static int rec_key_cmp(const char *rd, const CalRecord *r,
                       const char *bd, const CalRecord *b) {
    int c;
    if (r->date != b->date) return r->date < b->date ? -1 : 1;
    if (r->time != b->time) return r->time < b->time ? -1 : 1;
    c = name_cmp(rd, bd);
    if (c) return c;
    return name_cmp(r->name, b->name);
}
static int rec_cmp(const CalRecord *a, const CalRecord *b) {
    int i;
    if (a->date != b->date) return a->date < b->date ? -1 : 1;
    if (a->time != b->time) return a->time < b->time ? -1 : 1;
    if (a->sub != b->sub) return a->sub < b->sub ? -1 : 1;
    for (i = 0; i < 16; i++) {
        int ca = a->name[i], cb = b->name[i];
        if (ca >= 'a' && ca <= 'z') ca -= 32;
        if (cb >= 'a' && cb <= 'z') cb -= 32;
        if (ca != cb) return ca < cb ? -1 : 1;
        if (!ca) return 0;
    }
    return 0;
}
static void build_path(CalWs *ws, int slot, const CalRecord *r) {
    char *o = ws->path_bufs[slot];
    const char *pre = "A:\\DCIM";
    const char *d = dir_name(ws->cur_dirs, ws->cur_ndirs, r->sub);
    int i;
    while (*pre) *o++ = *pre++;
    if (*d) {
        *o++ = '\\';
        while (*d) *o++ = *d++;
    }
    *o++ = '\\';
    for (i = 0; i < 16 && r->name[i]; i++) *o++ = r->name[i];
    *o = 0;
    ws->paths[slot] = ws->path_bufs[slot];
}
static void snapshot_baseline(CalWs *ws) {
    int i;
    ws->base_count = ws->cur_count;
    ws->base_ndirs = ws->cur_ndirs;
    for (i = 0; i < ws->cur_count; i++)
        ws->baseline[i] = ws->current[i];
    for (i = 0; i < ws->cur_ndirs && i < 12; i++) {
        int j;
        for (j = 0; j < 16; j++)
            ws->base_dirs[i][j] = ws->cur_dirs[i][j];
    }
}
/* Baseline diff shared by calibration rounds and the
 * v47 normal-series marker: records in current[] that
 * are not in the baseline AND beat the baseline maximum
 * key (v39 window re-entrants are old files, never new
 * frames).  Fills new_idx[0..32], returns the true new
 * count (may exceed 33; callers demand an exact count
 * before touching new_idx). */
static int diff_new(CalWs *ws) {
    int i, nnew = 0;
        int bmax = -1;
        for (i = 0; i < ws->base_count; i++)
            if (bmax < 0 || rec_key_cmp(
                    dir_name(ws->base_dirs, ws->base_ndirs,
                             ws->baseline[i].sub),
                    &ws->baseline[i],
                    dir_name(ws->base_dirs, ws->base_ndirs,
                             ws->baseline[bmax].sub),
                    &ws->baseline[bmax]) > 0)
                bmax = i;
        for (i = 0; i < ws->cur_count; i++) {
            if (rec_in_baseline(ws, &ws->current[i]))
                continue;
            if (bmax >= 0 && rec_key_cmp(
                    dir_name(ws->cur_dirs, ws->cur_ndirs,
                             ws->current[i].sub),
                    &ws->current[i],
                    dir_name(ws->base_dirs, ws->base_ndirs,
                             ws->baseline[bmax].sub),
                    &ws->baseline[bmax]) <= 0)
                continue;   /* old window re-entrant */
            if (nnew < 33) ws->new_idx[nnew] = i;
            nnew++;
        }
    return nnew;
}
/* Sort new_idx[0..nnew) by date/time/name (= shutter
 * order for one series) and build their paths. */
static void sort_new(CalWs *ws, int nnew) {
    int a, b;
    for (a = 0; a < nnew; a++)
        for (b = a + 1; b < nnew; b++)
            if (rec_cmp(&ws->current[ws->new_idx[b]],
                        &ws->current[ws->new_idx[a]]) < 0) {
                int t = ws->new_idx[a];
                ws->new_idx[a] = ws->new_idx[b];
                ws->new_idx[b] = t;
            }
    for (a = 0; a < nnew; a++)
        build_path(ws, a, &ws->current[ws->new_idx[a]]);
}
int cal_run(const CalOps *ops, CalWs *ws) {
    int round, i, status = 3, valid_rounds = 0;
    int hist_rc[6], hist_drift[6][2], hist_maxerr[6];
    int prev_err[66], have_prev = 0;
    for (i = 0; i < 6; i++) {
        hist_rc[i] = 99; hist_drift[i][0] = hist_drift[i][1] = 0;
        hist_maxerr[i] = -1;
    }
    log_s(ops, "CALBEGIN count=");
    log_i(ops, ws->count);
    log_s(ops, " tabmask=");
    log_i(ops, ws->valid_mask);
    log_s(ops, "\n");
    log_flush(ops);
    ui_set(ops, 50);   /* Z7II: Preparing calibration */
    if (ops->scan(ops->io.ctx, ws->current, 64,
                  &ws->cur_count, ws->cur_dirs, &ws->cur_ndirs)) {
        log_s(ops, "CALFAIL baseline_scan\n");
        ui_set(ops, 2004);
        log_s(ops, "CALEND status=3\n");
        log_flush(ops);
        ops->finish(ops->io.ctx);
        return 3;
    }
    snapshot_baseline(ws);
    for (round = 1; round <= 6; round++) {
        int rc, abort, frames, nnew = 0, maxerr;
        if (ops_canceled(ops)) {
            /* v53: latched during the baseline scan or the
             * previous round; prepare_round no longer
             * clears it, and no frame of this round runs. */
            log_s(ops, "CALCANCEL r=");
            log_i(ops, round);
            log_s(ops, "\n");
            log_flush(ops);
            ui_set(ops, 2005);
            status = 2;
            break;
        }
        if (round > 1)
            ui_set(ops, 50);   /* prepare next round */
        ops->prepare_round(ops->io.ctx, round);
        log_s(ops, "CALROUND r=");
        log_i(ops, round);
        log_s(ops, " pos=");
        for (i = 0; i <= ws->count; i++) {
            log_i(ops, ws->cur_pos[2 * i]);
            log_s(ops, ",");
            log_i(ops, ws->cur_pos[2 * i + 1]);
            log_s(ops, " ");
        }
        log_s(ops, "\n");
        log_flush(ops);
        ui_set(ops, round);
        rc = ops->series(ops->io.ctx);
        abort = rc >> 8; frames = rc & 0xff;
        if (abort != 0 || frames != ws->count + 1) {
            log_s(ops, "CALSKIP abort=");
            log_i(ops, abort);
            log_s(ops, " frame=");
            log_i(ops, frames);
            log_s(ops, "\n");
            log_flush(ops);
            ui_set(ops, 2005);
            status = 2;
            break;
        }
        if (ops_canceled(ops)) {
            /* v53: pressed during the round's last exposure
             * (a complete normal group would still mark;
             * calibration has nothing to keep). */
            log_s(ops, "CALCANCEL r=");
            log_i(ops, round);
            log_s(ops, "\n");
            log_flush(ops);
            ui_set(ops, 2005);
            status = 2;
            break;
        }
        ui_set(ops, 100 + round);
        if (ops->scan(ops->io.ctx, ws->current, 64,
                      &ws->cur_count, ws->cur_dirs, &ws->cur_ndirs)) {
            log_s(ops, "CALFAIL scan\n");
            ui_set(ops, 2004);
            log_flush(ops);
            status = 3;
            break;
        }
        nnew = diff_new(ws);
        log_s(ops, "CALNEW n=");
        log_i(ops, nnew);
        log_s(ops, "\n");
        log_flush(ops);
        if (nnew != ws->count + 1) {
            log_s(ops, "CALFAIL newcount\n");
            ui_set(ops, 2004);
            log_flush(ops);
            status = 3;
            break;
        }
        sort_new(ws, nnew);
        rc = cal_register(&ops->io, ws->paths, nnew,
                          ws->ideal_q8, ws->meas_q8, ws->err_q8);
        if (rc == 0 || rc == -10) {
            /* centre err slot carries the raw drift */
            log_s(ops, "CALDRIFT r=");
            log_i(ops, round);
            log_s(ops, " dxq8=");
            log_i(ops, ws->err_q8[2 * ws->count]);
            log_s(ops, " dyq8=");
            log_i(ops, ws->err_q8[2 * ws->count + 1]);
            log_s(ops, "\n");
        }
        for (i = 1; i < nnew; i++) {
            log_s(ops, "CALMEAS r=");
            log_i(ops, round);
            log_s(ops, " f=");
            log_i(ops, i);
            log_s(ops, " dxq8=");
            log_i(ops, ws->meas_q8[2 * i]);
            log_s(ops, " dyq8=");
            log_i(ops, ws->meas_q8[2 * i + 1]);
            log_s(ops, " exq8=");
            log_i(ops, ws->err_q8[2 * i]);
            log_s(ops, " eyq8=");
            log_i(ops, ws->err_q8[2 * i + 1]);
            log_s(ops, " ");
            log_s(ops, ws->paths[i]);
            log_s(ops, "\n");
        }
        log_flush(ops);
        hist_rc[round - 1] = rc;
        hist_drift[round - 1][0] = ws->err_q8[2 * ws->count];
        hist_drift[round - 1][1] = ws->err_q8[2 * ws->count + 1];
        if (ops_canceled(ops)) {
            /* v53: latched during analysis.  Checked before
             * the retry, the adjust and the save gate, so a
             * cancelled calibration never writes a table --
             * not even from the round that would have saved.
             * The old table stays exactly as it was. */
            log_s(ops, "CALCANCEL r=");
            log_i(ops, round);
            log_s(ops, "\n");
            log_flush(ops);
            ui_set(ops, 2005);
            status = 2;
            break;
        }
        if (rc != 0) {
            /* v36: a drift/register-failed round is
             * RETRIED, not fatal.  Audit of the repeated
             * real failures (drift f4 dy -192/-301 Q8,
             * f1 offset): reference/drift indexing is
             * correct (paths[0]=origin ref, paths[count]
             * =closing origin, ideal table matches the
             * position table) and HOLD telemetry shows
             * the sensor returned to tgt 0,0,0 meas ~0
             * before the closing capture, so the image-
             * domain offset is not a sensor-return or
             * indexing bug and one bad round must not
             * abort the whole calibration (v35 broke on
             * round1 rc=-10 every time).  No position
             * adjustment and no save from a failed round;
             * baseline snapshots the waste frames so the
             * next round diff stays exact.  Save still
             * needs two VALID rounds (below), so retries
             * cannot save a table from one clean round. */
            log_s(ops, "CALRETRY r=");
            log_i(ops, round);
            log_s(ops, " rc=");
            log_i(ops, rc);
            log_s(ops, "\n");
            log_flush(ops);
            snapshot_baseline(ws);
            if (round == 6) {
                log_s(ops, "CALFAIL register rc=");
                log_i(ops, rc);
                log_s(ops, "\n");
                ui_set(ops, rc == -10 ? 2001 : 2002);
                log_flush(ops);
                status = 3;
            }
            continue;
        }
        valid_rounds++;
        /* v37: adjust on the mean of this and the
         * previous valid round's errors (integral
         * smoothing); single-round image noise on the
         * real camera is ~100 Q8 frame-to-frame while
         * telemetry HOLD is clean, so chasing one
         * round oscillates.  maxerr/save gate use this
         * round's RAW errors, not the averaged set. */{
            int raw_max = 0, adj_max;
            for (i = 1; i < ws->count; i++) {
                if (iabs(ws->err_q8[2*i]) > raw_max)
                    raw_max = iabs(ws->err_q8[2*i]);
                if (iabs(ws->err_q8[2*i+1]) > raw_max)
                    raw_max = iabs(ws->err_q8[2*i+1]);
            }
            if (have_prev)
                for (i = 0; i < 66; i++)
                    ws->err_q8[i] = (ws->err_q8[i] + prev_err[i]) / 2;
            adj_max = cal_adjust(ws->cur_pos, ws->pos_out,
                                 ws->count, ws->meas_q8,
                                 ws->err_q8);
            (void)adj_max; maxerr = raw_max;
            for (i = 0; i < 66; i++) prev_err[i] = ws->err_q8[i];
            have_prev = 1;
            hist_maxerr[round - 1] = raw_max;
        }
        log_s(ops, "CALFIT r=");
        log_i(ops, round);
        log_s(ops, " maxerrq8=");
        log_i(ops, maxerr);
        log_s(ops, "\n");
        log_flush(ops);
        snapshot_baseline(ws);
        if (valid_rounds >= 2 && maxerr <= 32) {
            for (i = 0; i < ws->count * 2; i++)
                (ws->idx == 3 ? ws->tab32
                              : ws->tables[ws->idx])[i] =
                    ws->cur_pos[i];
            ws->valid_mask |= 1 << ws->idx;
            ui_set(ops, 3001);   /* Saving calibration log */
            if (table_save(ops, ws) == 0) {
                log_s(ops, "CALSAVED count=");
                log_i(ops, ws->count);
                log_s(ops, " tabmask=");
                log_i(ops, ws->valid_mask);
                log_s(ops, "\n");
                ui_set(ops, 1000);
                status = 1;
            } else {
                log_s(ops, "CALFAIL save\n");
                ui_set(ops, 2006);
                status = 3;
            }
            log_flush(ops);
            break;
        }
        for (i = 0; i < (ws->count + 1) * 2; i++)
            ws->cur_pos[i] = ws->pos_out[i];
        if (round == 6) {
            log_s(ops, "CALFAIL not_converged\n");
            ui_set(ops, 2003);
            log_flush(ops);
            status = 3;
        }
    }
    for (round = 1; round <= 6; round++) {
        if (hist_rc[round - 1] == 99) continue;
        log_s(ops, "CALHIST r=");
        log_i(ops, round);
        log_s(ops, " rc=");
        log_i(ops, hist_rc[round - 1]);
        log_s(ops, " drift=");
        log_i(ops, hist_drift[round - 1][0]);
        log_s(ops, ",");
        log_i(ops, hist_drift[round - 1][1]);
        log_s(ops, " maxerrq8=");
        log_i(ops, hist_maxerr[round - 1]);
        log_s(ops, "\n");
    }
    log_s(ops, "CALEND status=");
    log_i(ops, status);
    log_s(ops, "\n");
    log_flush(ops);
    ops->finish(ops->io.ctx);
    return status;
}

/* ---------- v47 NEF pixel-shift marker ----------
 * Layout gates are the REAL Z6 one measured 2026-12-17
 * (user's DSC_2401..2404 report: MakerNote version
 * 02 11, 75 entries, stock 0x51 type7 count24 with the
 * compression value at +10, no 0x93, no 0x56/0x5e,
 * 0x11 PreviewIFD whose 0x201 is relative note+10,
 * tag 700 in IFD0, note ~174658B), not the Z7II gates:
 * 0x51 must already be there and is kept byte for byte,
 * only 0x56/0x5e are added (+24B directory, +44B data
 * = +68B), 0x54/compression are NOT gated (the marker
 * does not depend on them, and our PC merge reads
 * compressed NEFs through rawpy too).  Everything the
 * relocation depends on IS gated, strictly: ascending
 * unique tags, known types, every external offset and
 * the named pointers (0x11, preview 0x201) inside the
 * note data area with their data inside the note, no
 * next IFDs.  A file that is not exactly this shape
 * marks nothing, whole group included. */
#define MARK_BUF 524288     /* note copy; real ~175KB */
#define MARK_GROWTH 24      /* 2 entries */
#define MARK_TOTAL 68       /* 24 + 16 + 28 */
#define MARK_CHUNK 16384    /* < proven 24584B log write */
/* v52 IO shape only (no gate, range or order change):
 * the appended-note readback used a 1KB stack buffer
 * and mk_find read IFD entries 12B at a time, each
 * with its own seek -- on the real layout 226 seeks +
 * 241 reads per file, every one a synchronous file-
 * service RPC while the shutter is still held.  One
 * fixed MARK_CHUNK scratch after the note copy now
 * serves both: readback in MARK_CHUNK pieces (the
 * same size mk_read/mk_write already used for the
 * note itself on camera), each directory's entries
 * in one read (<=128*12 = 1536B).  Fixed size, never
 * per frame: the camera scan wrapper has just reset
 * its 768KiB arena and this is marking's only alloc,
 * so 512KiB -> 528KiB of arena offset, no new malloc
 * and no heap growth; the 1KB stack buffer goes away.
 * Bytes moved are essentially unchanged (a directory
 * read also fetches the entries after the match,
 * +312B/file on the real layout) -- what drops is
 * call count, so the gain is whatever per-call
 * overhead the card service has, not bandwidth. */
#define MARK_ALLOC (MARK_BUF + MARK_CHUNK)
/* why codes (RAM trace): 1 open 2 size 3 layout 4 read
 * 5 append 6 reopen-verify 7 commit 8 close */
static u16 g16(const u8 *p) { return (u16)(p[0] | (p[1] << 8)); }
static u32 g32(const u8 *p) {
    return (u32)p[0] | ((u32)p[1] << 8) |
           ((u32)p[2] << 16) | ((u32)p[3] << 24);
}
static void s16(u8 *p, u32 v) { p[0] = v; p[1] = v >> 8; }
static void s32(u8 *p, u32 v) {
    p[0] = v; p[1] = v >> 8; p[2] = v >> 16; p[3] = v >> 24;
}
static int mk_read(const CalOps *ops, int fd, u32 off,
                   u8 *buf, u32 len) {
    if (ops->io.seek(ops->io.ctx, fd, (int)off, 0) < 0)
        return -1;
    while (len) {
        u32 n = len > MARK_CHUNK ? MARK_CHUNK : len;
        int got = ops->io.read(ops->io.ctx, fd, buf, (int)n);
        if (got <= 0) return -1;
        buf += got; len -= (u32)got;
    }
    return 0;
}
static int mk_write(const CalOps *ops, int fd, u32 off,
                    const u8 *buf, u32 len) {
    if (ops->io.seek(ops->io.ctx, fd, (int)off, 0) < 0)
        return -1;
    while (len) {
        u32 n = len > MARK_CHUNK ? MARK_CHUNK : len;
        int got = ops->write(ops->io.ctx, fd, buf, (int)n);
        if (got <= 0) return -1;
        buf += got; len -= (u32)got;
    }
    return 0;
}
/* One IFD entry by tag.  1 found (12B in e, file offset
 * in *at), 0 absent, -1 bad directory.  v52: the entry
 * count still gates first (1..128, whole directory plus
 * its next pointer inside the file), then all entries
 * arrive in one read into the MARK_CHUNK scratch
 * instead of a seek + 12B read per entry up to the
 * match.  Same first match, same offset; the one
 * behavioural edge is stricter, never looser -- an IO
 * failure in entries after the match now fails the
 * directory where the per-entry walk never read them.
 * The next pointer is gated by the size check exactly
 * as before and still not read. */
static int mk_find(const CalOps *ops, int fd, u32 off,
                   u32 size, int tag, u8 *e, u32 *at,
                   u8 *scratch) {
    u8 hdr[2];
    int n, i, j;
    if (off < 8 || off + 2 > size ||
        mk_read(ops, fd, off, hdr, 2))
        return -1;
    n = g16(hdr);
    if (n < 1 || n > 128 || off + 2 + (u32)n * 12 + 4 > size)
        return -1;
    if (mk_read(ops, fd, off + 2, scratch, (u32)n * 12))
        return -1;
    for (i = 0; i < n; i++) {
        if (g16(scratch + i * 12) == tag) {
            for (j = 0; j < 12; j++)
                e[j] = scratch[i * 12 + j];
            *at = off + 2 + (u32)i * 12;
            return 1;
        }
    }
    return 0;
}
/* Whole IFD (count + entries + next) into buf, same
 * gates as mk_find (1..128 entries, inside the file).
 * Returns its byte length, 0 = bad/unreadable. */
static u32 mk_dir_read(const CalOps *ops, int fd, u32 off,
                       u32 size, u8 *buf) {
    int n;
    if (off < 8 || off + 2 > size ||
        mk_read(ops, fd, off, buf, 2))
        return 0;
    n = g16(buf);
    if (n < 1 || n > 128 || off + 2 + (u32)n * 12 + 4 > size)
        return 0;
    if (mk_read(ops, fd, off + 2, buf + 2, (u32)n * 12 + 4))
        return 0;
    return 2 + (u32)n * 12 + 4;
}
static int mk_dir_xmp(const u8 *dir) {
    int i, n = g16(dir), c = 0;
    for (i = 0; i < n; i++)
        if (g16(dir + 2 + i * 12) == 700) c++;
    return c;
}
/* Validate a MakerNote copy in buf (see gates above).
 * 0 ok, else subreason: 1 header 2 directory 3 tags
 * 4 offsets 5 preview. */
static int mk_note_check(const u8 *b, u32 len, int *n_out,
                         u32 *end_out, u32 *prev_out) {
    int n, i, have51 = 0;
    u32 end, lo, hi, prev = 0;
    if (len < 64 || len > MARK_BUF - MARK_TOTAL)
        return 1;
    if (b[0] != 'N' || b[1] != 'i' || b[2] != 'k' ||
        b[3] != 'o' || b[4] != 'n' || b[5] ||
        b[10] != 'I' || b[11] != 'I' || b[12] != 42 ||
        b[13] || g32(b + 14) != 8)
        return 1;
    n = g16(b + 18);
    end = 24 + (u32)n * 12;
    if (n < 1 || n > 128 || end > len || g32(b + end - 4))
        return 2;
    lo = end - 10; hi = len - 10;   /* data, rel note+10 */
    for (i = 0; i < n; i++) {
        const u8 *e = b + 20 + i * 12;
        int tag = g16(e), ts = type_size(g16(e + 2));
        u32 cnt = g32(e + 4), v = g32(e + 8), nb;
        if (i && tag <= g16(e - 12))
            return 2;               /* ascending, unique */
        if (!ts || !cnt || cnt > len)
            return 2;
        if (tag == 0x56 || tag == 0x5e)
            return 3;               /* already marked */
        if (tag == 0x51) {
            if (g16(e + 2) != 7 || cnt != 24) return 3;
            have51 = 1;
        }
        if (tag == 0x11) {
            if (g16(e + 2) != 4 || cnt != 1) return 3;
            prev = 10 + v;
        }
        nb = (u32)ts * cnt;
        if (nb > 4 || tag == 0x11) {
            if (v < lo || v >= hi) return 4;
            if (nb > 4 && v + nb > hi) return 4;
        }
    }
    if (!have51 || !prev)
        return 3;
    /* PreviewIFD: in the data area, no next, its own
     * external offsets + 0x201 JPEG pointer relocate
     * with the data, so they get the same gates. */
    if (prev < end || prev + 2 > len)
        return 5;
    {
        int pn = g16(b + prev), have201 = 0;
        if (pn < 1 || pn > 32 ||
            prev + 2 + (u32)pn * 12 + 4 > len ||
            g32(b + prev + 2 + (u32)pn * 12))
            return 5;
        for (i = 0; i < pn; i++) {
            const u8 *e = b + prev + 2 + i * 12;
            int tag = g16(e), ts = type_size(g16(e + 2));
            u32 cnt = g32(e + 4), v = g32(e + 8), nb;
            if (i && tag <= g16(e - 12))
                return 5;
            if (!ts || !cnt || cnt > len)
                return 5;
            if (tag == 0x201) have201 = 1;
            nb = (u32)ts * cnt;
            if (nb > 4 || tag == 0x201) {
                if (v < lo || v >= hi) return 5;
                if (nb > 4 && v + nb > hi) return 5;
            }
        }
        if (!have201)
            return 5;
    }
    *n_out = n; *end_out = end; *prev_out = prev;
    return 0;
}
static void mk_relocate(u8 *dir, int n, int named) {
    int i;
    for (i = 0; i < n; i++) {
        u8 *e = dir + i * 12;
        u32 nb = (u32)type_size(g16(e + 2)) * g32(e + 4);
        if (nb > 4 || g16(e) == named)
            s32(e + 8, g32(e + 8) + MARK_GROWTH);
    }
}
static void mk_insert(u8 *b, int n, int tag, u32 cnt, u32 off) {
    int pos = 0, i;
    u8 *dir = b + 20;
    while (pos < n && g16(dir + pos * 12) < tag)
        pos++;
    /* entries after pos + the next pointer, +12 */
    for (i = (n - pos) * 12 + 4 - 1; i >= 0; i--)
        dir[pos * 12 + 12 + i] = dir[pos * 12 + i];
    s16(dir + pos * 12, (u32)tag);
    s16(dir + pos * 12 + 2, 7);         /* UNDEFINED */
    s32(dir + pos * 12 + 4, cnt);
    s32(dir + pos * 12 + 8, off);
}
/* Expand a checked note copy in place; returns the new
 * length, or 0 if the copy no longer checks out. */
static u32 mk_expand(u8 *b, u32 len, u32 group, int frame,
                     int slot, int mode) {
    int n, i;
    u32 end, prev, extra;
    u8 *d;
    if (mk_note_check(b, len, &n, &end, &prev))
        return 0;
    mk_relocate(b + prev + 2, g16(b + prev), 0x201);
    mk_relocate(b + 20, n, 0x11);
    for (i = (int)(len - end) - 1; i >= 0; i--)
        b[end + MARK_GROWTH + i] = b[end + i];
    extra = len + MARK_GROWTH;      /* new tag data */
    d = b + extra;
    memzero(d, 44);
    d[0] = '0'; d[1] = '1'; d[2] = '0'; d[3] = '0';
    s32(d + 4, group);
    s32(d + 8, (u32)frame);
    s32(d + 12, 1);
    d[16] = '0'; d[17] = '1'; d[18] = '0'; d[19] = '0';
    d[20] = (u8)mode;
    d[21] = (u8)slot;
    mk_insert(b, n, 0x5e, 28, extra + 16 - 10);
    mk_insert(b, n + 1, 0x56, 16, extra - 10);
    s16(b + 18, (u32)n + 2);
    return len + MARK_TOTAL;
}
/* Prevalidate frame i: nothing is written.  0 ok, else
 * why (subreason in *sub for layout). */
static int mk_plan(const CalOps *ops, CalWs *ws, int i,
                   u8 *buf, int *sub, int compat) {
    const CalRecord *r = &ws->current[ws->new_idx[i]];
    u8 hdr[8], e[12];
    u32 at, exif;
    int fd, n, why = 3;
    u32 end, prev;
    *sub = 0;
    ws->mark[i].committed = 0;
    ws->mark[i].nx_state = 0;
    ws->mark[i].nx_root = 0;
    if (r->size_hi || r->size_lo < 4096 ||
        r->size_lo > 0x7e000000u)
        return 2;
    ws->mark[i].size = r->size_lo;
    fd = ops->io.open(ops->io.ctx, ws->paths[i]);
    if (fd < 0)
        return 1;
    /* scandir size must still be the file size: a file
     * stock is still writing fails the whole group. */
    if (ops->io.seek(ops->io.ctx, fd, 0, 2) != (int)r->size_lo) {
        why = 2; goto out;
    }
    if (mk_read(ops, fd, 0, hdr, 8)) { why = 4; goto out; }
    if (hdr[0] != 'I' || hdr[1] != 'I' || g16(hdr + 2) != 42)
        goto out;
    ws->mark[i].root = g32(hdr + 4);
    if (mk_find(ops, fd, ws->mark[i].root, r->size_lo,
                0x8769, e, &at, buf + MARK_BUF) != 1 ||
        g16(e + 2) != 4 || g32(e + 4) != 1)
        goto out;
    exif = g32(e + 8);
    /* 8/32: prove now, before any file is written, that
     * the no-XMP IFD0 copy can be built (whole directory
     * readable, at least the EXIF entry survives dropping
     * tag 700).  4/16 never pay this read. */
    if (compat) {
        u32 dl = mk_dir_read(ops, fd, ws->mark[i].root,
                             r->size_lo, buf);
        if (!dl || g16(buf) - mk_dir_xmp(buf) < 1)
            goto out;
    }
    if (mk_find(ops, fd, exif, r->size_lo, 0x927C, e, &at,
                buf + MARK_BUF) != 1)
        goto out;
    ws->mark[i].ptr_at = at + 4;
    ws->mark[i].note_len = g32(e + 4);
    ws->mark[i].note_off = g32(e + 8);
    ws->mark[i].start = r->size_lo + (r->size_lo & 1);
    if (ws->mark[i].note_off + ws->mark[i].note_len >
            r->size_lo ||
        ws->mark[i].note_off < 8)
        goto out;
    if (ws->mark[i].note_len > MARK_BUF - MARK_TOTAL) {
        *sub = 1; goto out;
    }
    if (mk_read(ops, fd, ws->mark[i].note_off, buf,
                ws->mark[i].note_len)) {
        why = 4; goto out;
    }
    *sub = mk_note_check(buf, ws->mark[i].note_len, &n,
                         &end, &prev);
    why = *sub ? 3 : 0;
out:
    ops->io.close(ops->io.ctx, fd);
    return why;
}
static int mk_ptr_is(const CalOps *ops, int fd, u32 at,
                     u32 len, u32 off) {
    u8 p[8];
    return !mk_read(ops, fd, at, p, 8) &&
           g32(p) == len && g32(p + 4) == off;
}
static int mk_ptr_write(const CalOps *ops, int fd, u32 at,
                        u32 len, u32 off) {
    u8 p[8];
    s32(p, len); s32(p + 4, off);
    return !mk_write(ops, fd, at, p, 8) &&
           mk_ptr_is(ops, fd, at, len, off);
}
/* Mark frame i, two stages.  0 ok, else why.  On any
 * failure before the commit the stock directory chain
 * is untouched (at most an orphan tail); the commit is
 * one 8-byte write, read back, old value restored on
 * mismatch. */
static int mk_one(const CalOps *ops, CalWs *ws, int i,
                  u8 *buf, u32 group, int frame, int slot,
                  int mode) {
    u32 newlen, off;
    int fd;
    fd = ops->open_mode(ops->io.ctx, ws->paths[i], 2);
    if (fd < 0)
        return 1;
    if (ops->io.seek(ops->io.ctx, fd, 0, 2) !=
            (int)ws->mark[i].size ||
        !mk_ptr_is(ops, fd, ws->mark[i].ptr_at,
                   ws->mark[i].note_len, ws->mark[i].note_off)) {
        ops->io.close(ops->io.ctx, fd);
        return 2;
    }
    if (mk_read(ops, fd, ws->mark[i].note_off, buf,
                ws->mark[i].note_len)) {
        ops->io.close(ops->io.ctx, fd);
        return 4;
    }
    newlen = mk_expand(buf, ws->mark[i].note_len, group,
                       frame, slot, mode);
    if (!newlen) {
        ops->io.close(ops->io.ctx, fd);
        return 3;
    }
    /* odd size: one pad byte.  newlen can be MARK_BUF
     * exactly (note at the gate maximum), so this byte
     * is scratch[0] -- inside MARK_ALLOC since v52, and
     * spent before the readback reuses the scratch. */
    buf[newlen] = 0;
    if ((ws->mark[i].size & 1) &&
        mk_write(ops, fd, ws->mark[i].size, buf + newlen, 1)) {
        ops->io.close(ops->io.ctx, fd);
        return 5;
    }
    if (mk_write(ops, fd, ws->mark[i].start, buf, newlen)) {
        ops->io.close(ops->io.ctx, fd);
        return 5;
    }
    if (ops->io.close(ops->io.ctx, fd) < 0)
        return 8;
    /* Reopen: exact size, stock pointer still there,
     * appended bytes read back identical -- only then
     * commit.  (Z7II checks size+pointer; the readback
     * is ours, same as the PC tool.)  v52: the whole
     * appended range is still compared byte for byte
     * against the copy that was written, in MARK_CHUNK
     * pieces through the scratch instead of 1KB pieces
     * through the stack; each piece keeps its own seek
     * to its exact offset, and mk_read still loops over
     * short reads, so a short-returning card service
     * costs extra reads, never a skipped byte. */
    fd = ops->open_mode(ops->io.ctx, ws->paths[i], 2);
    if (fd < 0)
        return 6;
    if (ops->io.seek(ops->io.ctx, fd, 0, 2) !=
            (int)(ws->mark[i].start + newlen) ||
        !mk_ptr_is(ops, fd, ws->mark[i].ptr_at,
                   ws->mark[i].note_len, ws->mark[i].note_off)) {
        ops->io.close(ops->io.ctx, fd);
        return 6;
    }
    for (off = 0; off < newlen; ) {
        u8 *tmp = buf + MARK_BUF;
        u32 n = newlen - off > MARK_CHUNK ? MARK_CHUNK
                                          : newlen - off, j;
        if (mk_read(ops, fd, ws->mark[i].start + off, tmp, n)) {
            ops->io.close(ops->io.ctx, fd);
            return 6;
        }
        for (j = 0; j < n; j++)
            if (tmp[j] != buf[off + j]) {
                ops->io.close(ops->io.ctx, fd);
                return 6;
            }
        off += n;
    }
    if (!mk_ptr_write(ops, fd, ws->mark[i].ptr_at, newlen,
                      ws->mark[i].start)) {
        mk_ptr_write(ops, fd, ws->mark[i].ptr_at,
                     ws->mark[i].note_len,
                     ws->mark[i].note_off);
        ops->io.close(ops->io.ctx, fd);
        return 7;
    }
    ws->mark[i].committed = 1;
    return ops->io.close(ops->io.ctx, fd) < 0 ? 8 : 0;
}
/* Put a committed pointer back to the stock note.
 * Only touches the file if the pointer is still ours. */
static int mk_rollback(const CalOps *ops, CalWs *ws, int i) {
    int fd, ok;
    fd = ops->open_mode(ops->io.ctx, ws->paths[i], 2);
    if (fd < 0)
        return 0;
    ok = mk_ptr_is(ops, fd, ws->mark[i].ptr_at,
                   ws->mark[i].note_len, ws->mark[i].note_off);
    if (!ok && mk_ptr_is(ops, fd, ws->mark[i].ptr_at,
                         ws->mark[i].note_len + MARK_TOTAL,
                         ws->mark[i].start))
        ok = mk_ptr_write(ops, fd, ws->mark[i].ptr_at,
                          ws->mark[i].note_len,
                          ws->mark[i].note_off);
    if (ops->io.close(ops->io.ctx, fd) < 0)
        ok = 0;
    if (ok)
        ws->mark[i].committed = 0;
    return ok;
}
/* ---- v56 8/32 NX Studio directory stage ----
 * Why: NX Studio derives 8/32 (repeated-shot) noise
 * reduction from the XMP packet through a model table
 * the Z6 is not in, and refuses the group (16 merges;
 * the Z7II reference documents the same table).  The
 * reference appends a tag-700-free IFD0 copy in the
 * same transaction as its note; here the marker stage
 * above is already committed and read back, and its
 * pointer lives in the stock EXIF, so only IFD0 needs
 * a copy -- and keeping the stages separate means any
 * failure below leaves a valid marked photo on the
 * stock directory.  Same discipline as mk_one: build
 * in memory, append at the even EOF, close, reopen,
 * exact size + old header + marked note pointer +
 * appended bytes identical, only then one 4-byte
 * header write, read back, old value restored on
 * mismatch; a final reopen proves header, directory,
 * note pointer and both marker tags before the file
 * counts as switched.  The stock IFD0, XMP, EXIF, RAW
 * and marker bytes are never rewritten (the copy's
 * entries, EXIF pointer included, and its next-IFD
 * pointer are verbatim), so the switch is reversible
 * by the same 4 bytes.  No tag 700 = nothing to do.
 * why: 11 open 12 size/header/pointer 13 layout
 * 14 read 15 append 16 reopen-verify 17 commit
 * 18 close 19 final verify. */
static int mk_root_is(const CalOps *ops, int fd, u32 root) {
    u8 p[4];
    return !mk_read(ops, fd, 4, p, 4) && g32(p) == root;
}
static int mk_root_write(const CalOps *ops, int fd, u32 root) {
    u8 p[4];
    s32(p, root);
    return !mk_write(ops, fd, 4, p, 4) &&
           mk_root_is(ops, fd, root);
}
static int mk_nx_one(const CalOps *ops, CalWs *ws, int i,
                     u8 *buf) {
    u8 *dir = buf + MARK_BUF;        /* stock, then readback */
    u32 size = ws->mark[i].start + ws->mark[i].note_len +
               MARK_TOTAL;
    u32 newlen = ws->mark[i].note_len + MARK_TOTAL;
    u32 dl, cl = 0, at, j;
    int fd, n, xmp, k;
    u8 e[12];
    fd = ops->open_mode(ops->io.ctx, ws->paths[i], 2);
    if (fd < 0)
        return 11;
    if (ops->io.seek(ops->io.ctx, fd, 0, 2) != (int)size ||
        !mk_root_is(ops, fd, ws->mark[i].root) ||
        !mk_ptr_is(ops, fd, ws->mark[i].ptr_at, newlen,
                   ws->mark[i].start)) {
        ops->io.close(ops->io.ctx, fd);
        return 12;
    }
    dl = mk_dir_read(ops, fd, ws->mark[i].root, size, dir);
    if (!dl) {
        ops->io.close(ops->io.ctx, fd);
        return 13;
    }
    n = g16(dir);
    xmp = mk_dir_xmp(dir);
    if (!xmp) {
        ws->mark[i].nx_state = 2;
        return ops->io.close(ops->io.ctx, fd) < 0 ? 18 : 0;
    }
    if (n - xmp < 1) {
        ops->io.close(ops->io.ctx, fd);
        return 13;
    }
    s16(buf, (u32)(n - xmp));
    cl = 2;
    for (k = 0; k < n; k++) {
        if (g16(dir + 2 + k * 12) == 700) continue;
        for (j = 0; j < 12; j++)
            buf[cl + j] = dir[2 + k * 12 + j];
        cl += 12;
    }
    for (j = 0; j < 4; j++)          /* next IFD, verbatim */
        buf[cl + j] = dir[dl - 4 + j];
    cl += 4;
    ws->mark[i].nx_root = size + (size & 1);
    buf[cl] = 0;
    if (((size & 1) && mk_write(ops, fd, size, buf + cl, 1)) ||
        mk_write(ops, fd, ws->mark[i].nx_root, buf, cl)) {
        ops->io.close(ops->io.ctx, fd);
        return 15;
    }
    if (ops->io.close(ops->io.ctx, fd) < 0)
        return 18;
    fd = ops->open_mode(ops->io.ctx, ws->paths[i], 2);
    if (fd < 0)
        return 16;
    if (ops->io.seek(ops->io.ctx, fd, 0, 2) !=
            (int)(ws->mark[i].nx_root + cl) ||
        !mk_root_is(ops, fd, ws->mark[i].root) ||
        !mk_ptr_is(ops, fd, ws->mark[i].ptr_at, newlen,
                   ws->mark[i].start) ||
        mk_read(ops, fd, ws->mark[i].nx_root, dir, cl)) {
        ops->io.close(ops->io.ctx, fd);
        return 16;
    }
    for (j = 0; j < cl; j++)
        if (dir[j] != buf[j]) {
            ops->io.close(ops->io.ctx, fd);
            return 16;
        }
    if (!mk_root_write(ops, fd, ws->mark[i].nx_root)) {
        mk_root_write(ops, fd, ws->mark[i].root);
        ops->io.close(ops->io.ctx, fd);
        return 17;
    }
    ws->mark[i].nx_state = 1;
    if (ops->io.close(ops->io.ctx, fd) < 0)
        return 18;
    /* Final proof through the new chain: header, the
     * directory itself, the marked note pointer, and
     * both marker tags inside that note. */
    fd = ops->open_mode(ops->io.ctx, ws->paths[i], 2);
    if (fd < 0)
        return 19;
    if (ops->io.seek(ops->io.ctx, fd, 0, 2) !=
            (int)(ws->mark[i].nx_root + cl) ||
        !mk_root_is(ops, fd, ws->mark[i].nx_root) ||
        mk_read(ops, fd, ws->mark[i].nx_root, dir, cl) ||
        !mk_ptr_is(ops, fd, ws->mark[i].ptr_at, newlen,
                   ws->mark[i].start))
        goto bad;
    for (j = 0; j < cl; j++)
        if (dir[j] != buf[j])
            goto bad;
    if (mk_find(ops, fd, ws->mark[i].start + 18,
                ws->mark[i].nx_root + cl, 0x56, e, &at,
                dir) != 1 ||
        mk_find(ops, fd, ws->mark[i].start + 18,
                ws->mark[i].nx_root + cl, 0x5e, e, &at,
                dir) != 1)
        goto bad;
    return ops->io.close(ops->io.ctx, fd) < 0 ? 18 : 0;
bad:
    if (mk_root_write(ops, fd, ws->mark[i].root))
        ws->mark[i].nx_state = 0;
    ops->io.close(ops->io.ctx, fd);
    return 19;
}
/* Put a switched header back to the stock IFD0.  Only
 * touches the file if the header is still ours. */
static int mk_nx_rollback(const CalOps *ops, CalWs *ws, int i) {
    int fd, ok;
    fd = ops->open_mode(ops->io.ctx, ws->paths[i], 2);
    if (fd < 0)
        return 0;
    ok = mk_root_is(ops, fd, ws->mark[i].root);
    if (!ok && mk_root_is(ops, fd, ws->mark[i].nx_root))
        ok = mk_root_write(ops, fd, ws->mark[i].root);
    if (ops->io.close(ops->io.ctx, fd) < 0)
        ok = 0;
    if (ok)
        ws->mark[i].nx_state = 0;
    return ok;
}
/* Group id, same derivation as the PC tool: first
 * frame's folder number + file number, low 5 bits 2
 * like the Z7II DCF-derived id.  Equality is all our
 * software needs; a formatted card reusing the same
 * first name collides, exactly as the Z7II id does. */
static u32 mk_group(CalWs *ws) {
    const CalRecord *r = &ws->current[ws->new_idx[0]];
    const char *d = dir_name(ws->cur_dirs, ws->cur_ndirs,
                             r->sub);
    int folder = 100, file = 0, cur = 0, i;
    if (d[0] >= '0' && d[0] <= '9' && d[1] >= '0' &&
        d[1] <= '9' && d[2] >= '0' && d[2] <= '9')
        folder = (d[0] - '0') * 100 + (d[1] - '0') * 10 +
                 (d[2] - '0');
    for (i = 0; i < 16 && r->name[i] && r->name[i] != '.'; i++) {
        if (r->name[i] >= '0' && r->name[i] <= '9')
            cur = cur * 10 + (r->name[i] - '0');
        else if (cur) { file = cur; cur = 0; }
    }
    if (cur) file = cur;
    return (u32)(((folder * 10000 + file % 10000) << 5) | 2);
}
int nef_mark_baseline(const CalOps *ops, CalWs *ws) {
    if (ops->scan(ops->io.ctx, ws->current, 64,
                  &ws->cur_count, ws->cur_dirs, &ws->cur_ndirs)) {
        log_s(ops, "MARKBASE fail\n");
        log_flush(ops);
        return 0;
    }
    snapshot_baseline(ws);
    log_s(ops, "MARKBASE n=");
    log_i(ops, ws->cur_count);
    log_s(ops, " dirs=");
    log_i(ops, ws->cur_ndirs);
    log_s(ops, "\n");
    log_flush(ops);
    return 1;
}
int nef_mark_series(const CalOps *ops, CalWs *ws, int count) {
    /* 16 snake shutter order -> Nikon cell.  8 is the
     * Nikon layout itself (Z7II capture.c pixel_target
     * + pixel_shift_nef_note.h): cells 1..4 shot twice
     * in order, mode 2, frame 1..8, slot 1..4 then
     * 17..20 (the second pass in the 32-cell space). */
    static const u8 grid16[16] = {1, 5, 2, 6, 10, 14, 9, 13,
                                  4, 8, 3, 7, 11, 15, 12, 16};
    int i, nnew, mode, sub = 0, why = 0, bad = -1;
    int compat, nxwhy = 0;
    u32 group;
    u8 *buf;
    if (count != 4 && count != 8 && count != 16 && count != 32)
        return 0;
    mode = count == 4 ? 1 : count == 8 ? 2
           : count == 16 ? 3 : 4;
    compat = count == 8 || count == 32;
    /* The asm scan waits for capture idle first and
     * fails on its bound: still writing = no marking,
     * no invented delay or retry here. */
    if (ops->scan(ops->io.ctx, ws->current, 64,
                  &ws->cur_count, ws->cur_dirs, &ws->cur_ndirs)) {
        log_s(ops, "MARKFAIL scan\n");
        log_flush(ops);
        return 0;
    }
    nnew = diff_new(ws);
    if (nnew != count) {
        log_s(ops, "MARKFAIL new=");
        log_i(ops, nnew);
        log_s(ops, " want=");
        log_i(ops, count);
        log_s(ops, "\n");
        log_flush(ops);
        return 0;
    }
    sort_new(ws, nnew);
    group = mk_group(ws);
    log_s(ops, "MARK count=");
    log_i(ops, count);
    log_s(ops, " mode=");
    log_i(ops, mode);
    log_s(ops, " group=");
    log_i(ops, (int)group);
    log_s(ops, " ");
    log_s(ops, ws->current[ws->new_idx[0]].name);
    log_s(ops, "..");
    log_s(ops, ws->current[ws->new_idx[count - 1]].name);
    log_s(ops, "\n");
    log_flush(ops);
    buf = ops->io.alloc(ops->io.ctx, MARK_ALLOC);
    if (!buf) {
        log_s(ops, "MARKFAIL alloc\n");
        log_flush(ops);
        return 0;
    }
    /* Every file proved before any file is written. */
    for (i = 0; i < count && !why; i++) {
        why = mk_plan(ops, ws, i, buf, &sub, compat);
        if (why) bad = i;
    }
    for (i = 0; i < count && !why; i++) {
        int frame = count == 16 ? grid16[i] : i + 1;
        int slot = count == 16 ? grid16[i]
                   : count == 8 && i >= 4 ? i + 13 : i + 1;
        why = mk_one(ops, ws, i, buf, group, frame, slot, mode);
        if (why) { bad = i; break; }
        log_s(ops, "MARK f=");
        log_i(ops, i);
        log_s(ops, " ");
        log_s(ops, ws->current[ws->new_idx[i]].name);
        log_s(ops, " frame=");
        log_i(ops, frame);
        log_s(ops, " slot=");
        log_i(ops, slot);
        log_s(ops, " ok\n");
        log_flush(ops);
    }
    if (!why && compat) {
        /* Second stage, whole group already marked: any
         * failure restores the switched headers and the
         * group stays marked on the stock directory --
         * the banner reports it, the photos and the PC
         * merge are unaffected, NX 8/32 is not. */
        for (i = 0; i < count; i++) {
            nxwhy = mk_nx_one(ops, ws, i, buf);
            log_s(ops, "NXDIR f=");
            log_i(ops, i);
            log_s(ops, " why=");
            log_i(ops, nxwhy);
            log_s(ops, " state=");
            log_i(ops, ws->mark[i].nx_state);
            log_s(ops, "\n");
            if (nxwhy) { bad = i; break; }
        }
        if (nxwhy) {
            int n = 0, ok = 0;
            for (i = 0; i < count; i++)
                if (ws->mark[i].nx_state == 1) {
                    n++;
                    ok += mk_nx_rollback(ops, ws, i);
                }
            log_s(ops, "NXFAIL f=");
            log_i(ops, bad);
            log_s(ops, " why=");
            log_i(ops, nxwhy);
            log_s(ops, " restored=");
            log_i(ops, ok);
            log_s(ops, "/");
            log_i(ops, n);
            log_s(ops, "\n");
            log_flush(ops);
            return 0;
        }
    }
    if (!why) {
        log_s(ops, "MARKEND ok count=");
        log_i(ops, count);
        log_s(ops, "\n");
        log_flush(ops);
        return 1;
    }
    log_s(ops, "MARKFAIL f=");
    log_i(ops, bad);
    log_s(ops, " ");
    if (bad >= 0)
        log_s(ops, ws->current[ws->new_idx[bad]].name);
    log_s(ops, " why=");
    log_i(ops, why);
    log_s(ops, " sub=");
    log_i(ops, sub);
    log_s(ops, "\n");
    /* Whole group or nothing: committed pointers go
     * back to the stock note (orphan tails stay; the
     * photos read as ordinary NEFs and the PC tool can
     * still group them unmarked). */
    {
        int n = 0, ok = 0;
        for (i = 0; i < count; i++)
            if (ws->mark[i].committed) {
                n++;
                ok += mk_rollback(ops, ws, i);
            }
        log_s(ops, "MARKROLL n=");
        log_i(ops, n);
        log_s(ops, " ok=");
        log_i(ops, ok);
        log_s(ops, "\n");
    }
    log_flush(ops);
    return 0;
}
