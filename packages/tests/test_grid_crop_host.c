/* Host tests for grid/crop_core.c (GRID v4 crop mark).
 * Coordinates against hand-computed values, XMP text shape,
 * in-place patch (Adobe space padding / zero fill / too small /
 * already marked / no RDF), record diff, and grd_mark_file on
 * a synthetic LE NEF with the real Z6 layout facts that matter
 * here (IFD0 tag 0x02BC 12288 B at 552, EXIF -> Nikon
 * MakerNote, CropArea 0x0045 SHORT[4]) -- same-size result,
 * every byte outside the XMP tag unchanged, idempotent,
 * size gate, padding refusal leaves the file untouched.
 * Worker: baseline / episode / frame-off / ratio snapshot /
 * pending retry after a stale scandir size, and no card log
 * (a pre-existing GRID.LOG is never opened or touched and
 * nothing is ever created).
 * Synthetic only: no real NEF is in this repository, and this
 * proves nothing about the camera or Lightroom. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "../grid/crop_core.h"

static int fails;
#define CHECK(c) do { if (!(c)) { \
    printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); fails++; } } while (0)

/* ---- in-memory one-file ops ---- */
static u8 file_buf[65536];
static int file_len, file_pos, file_open;
static int t_open(void *ctx, const char *p, int mode) {
    (void)ctx; (void)p;
    if (mode == 2 && !file_len) return -1;
    if (mode == 1) file_len = 0;
    file_pos = 0; file_open = 1; return 3;
}
static int t_read(void *ctx, int fd, void *b, int n) {
    (void)ctx; (void)fd;
    if (file_pos >= file_len) return 0;
    if (n > file_len - file_pos) n = file_len - file_pos;
    memcpy(b, file_buf + file_pos, n); file_pos += n; return n;
}
static int t_write(void *ctx, int fd, const void *b, int n) {
    (void)ctx; (void)fd;
    memcpy(file_buf + file_pos, b, n); file_pos += n;
    if (file_pos > file_len) file_len = file_pos;
    return n;
}
static int t_seek(void *ctx, int fd, int off, int wh) {
    (void)ctx; (void)fd;
    file_pos = wh == 2 ? file_len + off : off;
    return file_pos;
}
static int t_close(void *ctx, int fd) { (void)ctx; (void)fd; file_open = 0; return 0; }
static GrdOps ops = { 0, t_open, t_read, t_write, t_seek, t_close,
                      0, 0, 0, 0, 0 };
static GrdWs ws;

static void w16(u8 *p, unsigned v) { p[0] = v; p[1] = v >> 8; }
static void w32(u8 *p, u32 v) {
    p[0] = v; p[1] = v >> 8; p[2] = v >> 16; p[3] = v >> 24;
}
static void ent(u8 *p, int tag, int type, u32 count, u32 val) {
    w16(p, tag); w16(p + 2, type); w32(p + 4, count); w32(p + 8, val);
}
#define XMP_OFF 552
#define XMP_LEN 12288
#define EXIF_OFF 12916
#define NOTE_OFF 13680
/* pad_kind: 0 spaces before xpacket end, 1 zero fill after the
 * packet, 2 packet stuffed full (no usable padding) */
static void make_nef(int w, int h, int pad_kind) {
    static const char *HEAD =
        "<?xpacket begin=\"\xef\xbb\xbf\" "
        "id=\"W5M0MpCehiHzreSzNTczkc9d\"?>"
        "<x:xmpmeta xmlns:x=\"adobe:ns:meta/\">"
        "<rdf:RDF xmlns:rdf=\"http://www.w3.org/1999/02/"
        "22-rdf-syntax-ns#\">"
        "<rdf:Description rdf:about=\"\" "
        "xmlns:crd=\"http://ns.adobe.com/camera-raw-defaults/1.0/\">"
        "<crd:CameraProfile>Camera Standard</crd:CameraProfile>"
        "</rdf:Description></rdf:RDF></x:xmpmeta>";
    static const char *TAIL = "<?xpacket end=\"w\"?>";
    int i, hl = strlen(HEAD), tl = strlen(TAIL);
    memset(file_buf, 0xA5, sizeof(file_buf));
    file_len = NOTE_OFF + 4096;
    memcpy(file_buf, "II*\0", 4); w32(file_buf + 4, 8);
    w16(file_buf + 8, 2);
    ent(file_buf + 10, 0x02BC, 1, XMP_LEN, XMP_OFF);
    ent(file_buf + 22, 0x8769, 4, 1, EXIF_OFF);
    w32(file_buf + 34, 0);
    memset(file_buf + XMP_OFF, 0, XMP_LEN);
    memcpy(file_buf + XMP_OFF, HEAD, hl);
    if (pad_kind == 0) {
        memset(file_buf + XMP_OFF + hl, ' ', XMP_LEN - hl - tl);
        memcpy(file_buf + XMP_OFF + XMP_LEN - tl, TAIL, tl);
    } else if (pad_kind == 1) {
        memcpy(file_buf + XMP_OFF + hl, TAIL, tl);  /* zeros after */
    } else {
        for (i = hl; i < XMP_LEN - tl; i++)
            file_buf[XMP_OFF + i] = 'x';
        memcpy(file_buf + XMP_OFF + XMP_LEN - tl, TAIL, tl);
    }
    w16(file_buf + EXIF_OFF, 1);
    ent(file_buf + EXIF_OFF + 2, 0x927C, 7, 4096, NOTE_OFF);
    memcpy(file_buf + NOTE_OFF, "Nikon\0\x02\x11\0\0II*\0\x08\0\0\0", 18);
    w16(file_buf + NOTE_OFF + 18, 1);
    ent(file_buf + NOTE_OFF + 20, 0x0045, 3, 4, 100); /* rel note+10 */
    w16(file_buf + NOTE_OFF + 110, 16);
    w16(file_buf + NOTE_OFF + 112, 12);
    w16(file_buf + NOTE_OFF + 114, w);
    w16(file_buf + NOTE_OFF + 116, h);
}
/* ---- worker loop: fake card, scripted clock ---- */
#include <setjmp.h>
typedef struct { char path[64]; u8 data[20000]; int len; } FakeFile;
static FakeFile fake_files[8];
static int n_fake, ff_pos[8];
static u32 fake_now, fake_busy, fake_cfg[3];
static int log_opens, create_opens, nef5_opens;
static jmp_buf done_jmp;
static FakeFile *ff_find(const char *p) {
    int i; for (i = 0; i < n_fake; i++) if (!strcmp(fake_files[i].path, p)) return &fake_files[i];
    return 0;
}
static void ff_add_nef(const char *path) {
    FakeFile *f = &fake_files[n_fake++];
    make_nef(6048, 4024, 0);
    strcpy(f->path, path); memcpy(f->data, file_buf, file_len);
    f->len = file_len;
}
static int w_open(void *c, const char *p, int mode) {
    FakeFile *f; (void)c;
    if (strstr(p, "GRID.LOG")) log_opens++;
    if (mode == 1) create_opens++;
    if (strstr(p, "DSC_0005")) nef5_opens++;
    f = ff_find(p);
    if (!f) {
        if (mode != 1) return -1;
        f = &fake_files[n_fake++]; strcpy(f->path, p); f->len = 0;
    }
    if (mode == 1) f->len = 0;
    ff_pos[f - fake_files] = 0;
    return (int)(f - fake_files);
}
static int w_read(void *c, int fd, void *b, int n) {
    (void)c;
    if (ff_pos[fd] >= fake_files[fd].len) return 0;
    if (n > fake_files[fd].len - ff_pos[fd]) n = fake_files[fd].len - ff_pos[fd];
    memcpy(b, fake_files[fd].data + ff_pos[fd], n); ff_pos[fd] += n; return n;
}
static int w_write(void *c, int fd, const void *b, int n) {
    (void)c;
    memcpy(fake_files[fd].data + ff_pos[fd], b, n); ff_pos[fd] += n;
    if (ff_pos[fd] > fake_files[fd].len) fake_files[fd].len = ff_pos[fd];
    return n;
}
static int w_seek(void *c, int fd, int off, int wh) {
    (void)c; ff_pos[fd] = wh == 2 ? fake_files[fd].len + off : off;
    return ff_pos[fd];
}
static int w_close(void *c, int fd) { (void)c; (void)fd; return 0; }
static GrdWs *scan_ws;
static void cb_entry(const char *name, int attr, u32 size, int tm) {
    u8 e[0x230];
    memset(e, 0, sizeof(e));
    strcpy((char *)e, name);
    e[0x20e] = attr;
    w16(e + 0x210, 0x5800); w16(e + 0x212, tm);
    w32(e + 0x218, size);
    grd_scan_cb(scan_ws, e);
}
static int w_scandir(void *c, const char *path, int mask) {
    int i; (void)c;
    if (!strcmp(path, "A:\\DCIM") && mask == 0x10) {
        cb_entry("100NZ6_1", 0x10, 0, 0);
        return 0;
    }
    for (i = 0; i < n_fake; i++) {
        const char *slash = strrchr(fake_files[i].path, '\\');
        char dir[64];
        if (!slash || !strstr(fake_files[i].path, ".NEF")) continue;
        memcpy(dir, fake_files[i].path, slash - fake_files[i].path);
        dir[slash - fake_files[i].path] = 0;
        if (!strcmp(dir, path)) {
            /* DSC_0005 always scans 10 B short (still writing
             * when first seen): size gate, then pending retry */
            int sz = fake_files[i].len
                   - (strstr(fake_files[i].path, "DSC_0005") ? 10 : 0);
            cb_entry(slash + 1, 0x20, sz, 100 + i);
        }
    }
    return 0x80000030u;   /* stock complete code, as int */
}
static void w_delay(void *c, int ms) {
    static int step;
    (void)c; fake_now += ms;
    if (step == 0 && fake_now >= 1000) { step++;
        ff_add_nef("A:\\DCIM\\100NZ6_1\\DSC_0002.NEF");
        fake_busy = 3 | (1 << 8) | (3 << 16) | (1u << 24);
    } else if (step == 1 && fake_now >= 1200) { step++; fake_busy = 0;
    } else if (step == 2 && fake_now >= 4000) { step++; fake_cfg[0] = 0;
    } else if (step == 3 && fake_now >= 4500) { step++;
        ff_add_nef("A:\\DCIM\\100NZ6_1\\DSC_0003.NEF"); fake_busy = 3;
    } else if (step == 4 && fake_now >= 4700) { step++; fake_busy = 0;
    } else if (step == 5 && fake_now >= 6000) { step++;
        fake_cfg[0] = 1; fake_cfg[1] = 2;       /* 4:3 now */
    } else if (step == 6 && fake_now >= 8000) { step++;
        ff_add_nef("A:\\DCIM\\100NZ6_1\\DSC_0004.NEF");
        fake_busy = 1u << 25;                   /* full press only */
    } else if (step == 7 && fake_now >= 8200) { step++; fake_busy = 0;
    } else if (step == 8 && fake_now >= 10500) { step++;
        ff_add_nef("A:\\DCIM\\100NZ6_1\\DSC_0005.NEF");
        fake_busy = 3;
    } else if (step == 9 && fake_now >= 10700) { step++; fake_busy = 0;
    } else if (fake_now >= 17000) longjmp(done_jmp, 1);
}
static u32 w_now(void *c) { (void)c; return fake_now; }
static void w_config(void *c, u32 out[3]) {
    (void)c; memcpy(out, fake_cfg, 12);
}
static u32 w_busy(void *c) { (void)c; return fake_busy; }
static void test_worker(void) {
    static GrdWs wws;
    GrdOps o = { 0, w_open, w_read, w_write, w_seek, w_close,
                 w_scandir, w_delay, w_now, w_config, w_busy };
    FakeFile *log;
    scan_ws = &wws;
    fake_cfg[0] = 1; fake_cfg[1] = 0; fake_cfg[2] = 1;
    /* old v3 log already on the card: must stay untouched */
    log = &fake_files[n_fake++];
    strcpy(log->path, "A:\\Z6\\GRID.LOG");
    strcpy((char *)log->data, "old v3 log\n"); log->len = 11;
    ff_add_nef("A:\\DCIM\\100NZ6_1\\DSC_0001.NEF");
    if (!setjmp(done_jmp)) grd_worker(&o, &wws);
    CHECK(strstr((char *)ff_find("A:\\DCIM\\100NZ6_1\\DSC_0002.NEF")->data
                 + XMP_OFF, "<crs:CropTop>0.177932"));
    CHECK(!strstr((char *)ff_find("A:\\DCIM\\100NZ6_1\\DSC_0001.NEF")->data
                  + XMP_OFF, "HasCrop"));
    CHECK(!strstr((char *)ff_find("A:\\DCIM\\100NZ6_1\\DSC_0003.NEF")->data
                  + XMP_OFF, "HasCrop"));       /* frame was off */
    CHECK(strstr((char *)ff_find("A:\\DCIM\\100NZ6_1\\DSC_0004.NEF")->data
                 + XMP_OFF, "<crs:CropLeft>0.056548")); /* 4:3 snap */
    /* stale scandir size: first attempt refused, pending
     * retry adopts the real size and marks (4:3 snapshot) */
    CHECK(nef5_opens == 2);
    CHECK(strstr((char *)ff_find("A:\\DCIM\\100NZ6_1\\DSC_0005.NEF")->data
                 + XMP_OFF, "<crs:CropLeft>0.056548"));
    /* no card log: never opened, nothing created, old log
     * byte-identical */
    CHECK(log_opens == 0 && create_opens == 0);
    log = ff_find("A:\\Z6\\GRID.LOG");
    CHECK(log && log->len == 11
          && !memcmp(log->data, "old v3 log\n", 11));
}

int main(void) {
    int m[4], f[4], n, i;
    char text[448];
    static u8 before[65536];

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
    grd_crop_micro(3936, 2624, 2, m);           /* DX 4:3, no table */
    CHECK(m[0] == 55386 && m[2] == 944106);

    grd_crop_micro(6048, 4024, 0, m);
    n = grd_xmp_text(m, text);
    CHECK(n == (int)strlen(text));
    CHECK(strstr(text, "xmlns:crs=\"http://ns.adobe.com/"
                       "camera-raw-settings/1.0/\""));
    CHECK(strstr(text, "<crs:HasCrop>True</crs:HasCrop>"));
    CHECK(strstr(text, "<crs:CropTop>0.177932</crs:CropTop>"));
    CHECK(strstr(text, "<crs:CropLeft>0.000000</crs:CropLeft>"));
    CHECK(strstr(text, "<crs:CropBottom>0.822068</crs:CropBottom>"));
    CHECK(strstr(text, "<crs:CropRight>1.000000</crs:CropRight>"));
    CHECK(strstr(text, "<crs:CropAngle>0</crs:CropAngle>"));
    CHECK(strstr(text, "<crs:CropConstrainToWarp>0"
                       "</crs:CropConstrainToWarp>"));
    printf("crs text %d B\n", n);

    /* diff: dir+name+size identity, mtime ignored */
    {
        GrdRecord base[2], cur[3]; int idx[3];
        memset(base, 0, sizeof(base)); memset(cur, 0, sizeof(cur));
        strcpy(base[0].dir, "100NZ6_1"); strcpy(base[0].name, "DSC_0001.NEF");
        base[0].size = 100; base[0].time = 1;
        strcpy(base[1].dir, "100NZ6_1"); strcpy(base[1].name, "DSC_0002.NEF");
        base[1].size = 200;
        cur[0] = base[0]; cur[0].time = 999;   /* marked: mtime moved */
        cur[1] = base[1]; cur[1].size = 201;    /* replaced name */
        strcpy(cur[2].dir, "101NZ6_1"); strcpy(cur[2].name, "DSC_0001.NEF");
        cur[2].size = 100;                      /* same name, new dir */
        CHECK(grd_diff(base, 2, cur, 3, idx, 3) == 2);
        CHECK(idx[0] == 1 && idx[1] == 2);
    }

    for (i = 0; i < 2; i++) {                   /* space pad, zero fill */
        make_nef(6048, 4024, i);
        memcpy(before, file_buf, file_len);
        n = file_len;
        CHECK(grd_mark_file(&ops, &ws, "A:\\DCIM\\X.NEF",
                            file_len, 0) == 0);
        CHECK(file_len == n);                   /* same size */
        CHECK(!memcmp(before, file_buf, XMP_OFF));
        CHECK(!memcmp(before + XMP_OFF + XMP_LEN,
                      file_buf + XMP_OFF + XMP_LEN,
                      n - XMP_OFF - XMP_LEN));
        /* crs inside the RDF, stock crd kept, packet tail kept */
        {
            char *x = (char *)file_buf + XMP_OFF;
            char *crs = strstr(x, "<crs:HasCrop>True</crs:HasCrop>");
            char *rdf = strstr(x, "</rdf:RDF>");
            CHECK(crs && rdf && crs < rdf);
            CHECK(strstr(x, "Camera Standard"));
            CHECK(strstr(x, "</x:xmpmeta>"));
            CHECK(strstr(x, "<?xpacket end=\"w\"?>"));
            CHECK(strstr(x, "<crs:CropTop>0.177932</crs:CropTop>"));
        }
        /* idempotent */
        memcpy(before, file_buf, file_len);
        CHECK(grd_mark_file(&ops, &ws, "X", file_len, 2) == 1);
        CHECK(!memcmp(before, file_buf, file_len));
    }
    /* stuffed packet: refusal, untouched */
    make_nef(6048, 4024, 2);
    memcpy(before, file_buf, file_len);
    CHECK(grd_mark_file(&ops, &ws, "X", file_len, 0) == -5);
    CHECK(!memcmp(before, file_buf, file_len));
    /* size gate + retry adopt */
    make_nef(3936, 2624, 0);
    CHECK(grd_mark_file(&ops, &ws, "X", file_len - 10, 2) == -2);
    CHECK(grd_mark_file(&ops, &ws, "X", 0, 2) == 0);
    CHECK(strstr((char *)file_buf + XMP_OFF,
                 "<crs:CropLeft>0.055386</crs:CropLeft>"));
    /* no RDF / already, pure patch */
    {
        u8 b[1024];
        memset(b, ' ', sizeof(b));
        CHECK(grd_xmp_patch(b, sizeof(b), text, strlen(text)) == -1);
        memcpy(b, "<rdf:RDF></rdf:RDF>", 19);
        CHECK(grd_xmp_patch(b, sizeof(b), text, strlen(text)) == 0);
        CHECK(grd_xmp_patch(b, sizeof(b), text, strlen(text)) == 1);
    }
    test_worker();
    printf(fails ? "grid crop host: %d FAILURES\n"
                 : "grid crop host: all ok\n", fails);
    return fails != 0;
}
