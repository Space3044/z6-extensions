/* GRID crop-mark core (v5, generation-time).
 *
 * The firmware XMP wrapper (loader grid_host.py) calls
 * grd_xmp_fn right after the stock crd: writer appended its
 * closing </rdf:Description> into the bounded in-memory text
 * buffer, before the XMP packet is assembled or any file
 * exists.  With the aspect frame and the crop mark on, this
 * appends one rdf:Description with the Adobe crs: crop
 * (HasCrop / CropTop/Left/Bottom/Right / CropAngle 0 /
 * CropConstrainToWarp 0, the exact element shape WonderLantern
 * Z30 v44 camera-verified in ACR/Lightroom; 372 bytes) through
 * the stock bounded append itself.  No file I/O, no task, no
 * polling, no allocation, no log: the v4 worker, DCIM scan and
 * in-place NEF rewrite are gone.
 *
 * Coordinates come from this photo's own capture record, not
 * from a setting or a plane table: on the only call path that
 * supplies a crd buffer, [meta_ctx+0xe8] is record+0x1028 and
 * the stock MakerNote CropArea (0x0045) handler reads the u16
 * rectangle {left, top, right, bottom} at record+0x182.  Width
 * and height are therefore the values the tag itself will
 * carry -- FX/DX/1:1/16:9, Auto DX and queued frames are all
 * the actual plane.  Normalised per axis, sensor orientation,
 * same even-aligned inscribed centred rectangle the live-view
 * handler draws.
 *
 * Every guard is fail-closed (no mark, stock text untouched):
 * frame/mark on and ratio in range; buffer cursor present,
 * overflow==0, remaining>373 (appending past that would set
 * the stock overflow flag and the caller would discard the
 * whole crd: section); pointer cross-checks
 * [ctx+0xe8]-[ctx+0xe4]==0x30 and [ctx+0xe8]-[ctx+0xcc]==0xcb0
 * pinning the known call path and record layout; rectangle
 * sane (ordered, 1000..7000 per axis, origin inside the size).
 *
 * Text goes out as one stock-append format call (%u.%06u per
 * coordinate; the stock append's %06u support is exercised
 * against the real stock code in the Unicorn test), so there
 * is no package text buffer, no stack buffer and no shared
 * state to race on if two metadata contexts ever run at once.
 *
 * Freestanding C, no float, no 64-bit division libcalls
 * (div_i64 copied from pixel/cal_core.c).  Host-tested in
 * tests/test_grid_crop_host.c; the memory glue and the stock
 * append are exercised in tests/test_grid_xmp_unicorn.py.
 */
#ifndef CROP_CORE_H
#define CROP_CORE_H

typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
typedef int i32;
typedef long long i64;
typedef unsigned long long u64;

/* package state word indices (grid_pkg.py state map) */
#define GRD_ST_ASPECT 5         /* +0x14 */
#define GRD_ST_RATIO 6          /* +0x18 */
#define GRD_ST_MARK 93          /* +0x174 */
#define GRD_CRS_BYTES 372
#define GRD_MIN_REMAINING 374   /* guard: remaining > 373 */

/* stock bounded append(buf, format, ...); buf is
 * {cursor, remaining, overflow} */
typedef int (*GrdAppend)(void *buf, const char *format, ...);

/* Even-aligned inscribed centred frame: out = fw, fh, xoff, yoff. */
void grd_frame(int w, int h, int ratio, int out[4]);
/* Micro-units (1e6 = 1.0) left, top, right, bottom. */
void grd_crop_micro(int w, int h, int ratio, int out[4]);
/* crs: Description text for micro coords; returns length
 * (no NUL counted; buf NUL-terminated, >= 448 B).  Kept as the
 * byte-exact reference the format-call output is tested
 * against; the camera path never builds this buffer. */
int grd_xmp_text(const int micro[4], char *buf);
/* All generation-time guards on plain values.  state = package
 * state words, buf = {cursor, remaining, overflow}, p_e8/p_e4/
 * p_cc = [meta_ctx+0xe8/0xe4/0xcc], rect = {l,t,r,b}.
 * Returns 1 and fills micro[4] only when every guard passes. */
int grd_xmp_check(const u32 *state, const u32 buf[3], u32 p_e8,
                  u32 p_e4, u32 p_cc, const u16 rect[4],
                  int micro[4]);
/* One append format call, byte-identical to grd_xmp_text. */
void grd_xmp_emit(GrdAppend append, void *buf, const int micro[4]);
/* Handler-table +16 entry (assembly wrapper supplies the stock
 * append address): read the record, guard, emit or do nothing. */
void grd_xmp_fn(const u32 *state, u32 *buf, const u8 *meta_ctx,
                GrdAppend append);

#endif
