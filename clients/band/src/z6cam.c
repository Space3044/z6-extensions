/* Z6CAM v6, Xiaomi Band 8 Pro (m67) firmware v1.6.113 ONLY:
 * hard-coded firmware entry addresses, so no other band or firmware.
 * AP manager pthread + PM wakelock drives the tty/sensor-stub state
 * machine; the LVGL timer only draws. Hooks + stub timer stay
 * resident for the whole service; cmd7 resets a round, cmd5 idles
 * the stub timer (200 ms -> 2 s). Background: GPS first (no fix =
 * nothing written, fix timestamp never refreshed), then scan every
 * 60 s until the fresh unpushed fix is pushed, disconnect at once.
 * Foreground CONNECT holds the link for SHOOT (5 min idle off);
 * foreground search expires after 240 s (never mid-round), the GPS
 * 120 s cap + backoff applies in the foreground too (a tap may
 * preempt backoff once), page exit clears an unconnected foreground
 * search, the manager thread exits when the service is off
 * (detached; the timer recreates it), and auth_poll non-connected
 * states time out. The camera serial is read after authentication:
 * the first candidate is learned, a mismatch disconnects with zero
 * business writes. Time sync runs once per connection after the
 * serial check (foreground and background): 2006 civil fields are
 * UTC + tz h/m, so camera clock and time zone follow the band;
 * offsets outside the camera table (-11..+13) skip time and still
 * push location. A receipt error/timeout never blocks location or
 * shutter. Self-trigger: btmsg class9 sub0 + sub1 cancel 300 ms
 * later; fallback prompt = sync phone once. GPS subscribe/
 * unsubscribe run on the miwear uv loop via our own uv timer, never
 * from the manager thread. HAZARD: camera REMOTE must be ON before
 * SHOOT. Authentication material is NOT in this source: it is read
 * at run time from a file the builder supplied locally, and a
 * built package therefore contains that material -- built packages
 * are for the builder's own band and must not be distributed.
 * On-device state file names (/data/p40.*, /data/p39cnt.bin) are a
 * compatibility contract with already-installed packages and the
 * fuse semantics; do not rename them. */

typedef int (*printf_t)(const char *, ...);
#define PF ((printf_t)0x0c2f9f15)
#define SNPRINTF ((int (*)(char*,unsigned int,const char*,...))0x0c2f9fa1)
#define ERRNO_PTR ((int *(*)(void))0x0c2f6715)
#define APP_REGISTER ((void (*)(void*,void*,int))0x0c70d7cd)
#define LAUNCHER_ADD ((void (*)(int))0x0c4b00d5)
#define TIMER_CREATE ((void *(*)(void*,unsigned int,void*))0x0c465469)
#define LABEL_CREATE ((void *(*)(void*))0x0c46c335)
#define LABEL_SET_TEXT ((void (*)(void*,const char*))0x0c46cecd)
#define BTN_CREATE ((void *(*)(void*))0x0c6fc44d)
#define OBJ_ADD_EVENT ((void (*)(void*,void*,int,void*))0x0c43ea55)
#define OBJ_SET_SIZE ((void (*)(void*,int,int))0x0c437d19)
#define OBJ_SET_WIDTH ((void (*)(void*,int))0x0c437d75)
#define OBJ_ALIGN ((void (*)(void*,int,int,int))0x0c437f55)
#define XOPEN ((int (*)(const char*,int))0x0c5ea6d1)
#define XREAD ((int (*)(int,void*,unsigned int))0x0c5eace5)
#define XWRITE ((int (*)(int,const void*,unsigned int))0x0c5eb855)
#define XCLOSE ((int (*)(int))0x0c5e7a3d)
#define CLOCK_GETTIME ((int (*)(int,void*))0x0c2cfdc5)
#define LOCALTIME ((void *(*)(void*,void*))0x0c303a79) /* NuttX localtime_r: int64* + 44B tm, TZ zoneinfo */
#define P44_ID 0x45
#define PM_WL_INIT  ((void(*)(void*,const char*,int,int))0x0c2dcbf9)
#define PM_WL_STAY  ((void(*)(void*))0x0c2dcc51)
#define PM_WL_RELAX ((void(*)(void*))0x0c2dcd01)
#define PTHREAD_CREATE ((int(*)(void*,void*,void*,void*))0x0c2f92e9)
#define USLEEP      ((int(*)(unsigned))0x0c3045a1)
#define UV_SUB ((int (*)(void*,void*,void*,void*))0x0c337c25)
#define UV_UNSUB ((int (*)(void*))0x0c337d05)
#define IOCTL  ((int (*)(int,int,void*))0x0c3345a5)
#define LOOP_PTR (*(void *volatile *)0x3c1e2940)
#define META_GPS ((void *)0x3c050098)
#define AUV_TINIT  ((int(*)(void*,void*))0x0c340a21)
#define AUV_TSTART ((int(*)(void*,void*,unsigned long long,unsigned long long))0x0c340c09)
#define AUV_TSTOP  ((int(*)(void*))0x0c340a69)
#ifdef Z6_SIM
#define NAVIGATE_APP ((void (*)(const char*))0x0c710709)
#endif
#define FUSE_P "/data/p40.fuse"
#define TXT_P "/data/p40s.txt"
#define TXT_LEN 512
#define HOOK 0x20190fb0u
#define ORIG 0x060a5cf9u
#define GAP 0x20190cfcu
#define GAPO 0x060a4afdu
#define MBOX 0x201a0640u
#define CODEA 0x201a0080u
#if defined(Z6_SIM_NOZ6)
#include "z6_code_simnz.h"
#elif defined(Z6_SIM)
#include "z6_code_sim.h"
#else
#include "z6_code.h"
#endif
#include "z6_y.h"
#include "nikon_geo.c"
#ifdef __arm__
unsigned long long __aeabi_llsl(unsigned long long v,int n){
  unsigned lo=v,hi=v>>32;
  if(n>=32) return (unsigned long long)(lo<<(n-32))<<32;
  if(!n) return v;
  return ((unsigned long long)((hi<<n)|(lo>>(32-n)))<<32)|(lo<<n); }
unsigned long long __aeabi_llsr(unsigned long long v,int n){
  unsigned lo=v,hi=v>>32;
  if(n>=32) return hi>>(n-32);
  if(!n) return v;
  return ((unsigned long long)(hi>>n)<<32)|((lo>>n)|(hi<<(32-n))); }
#endif


static void *g_label, *g_btn, *g_btn_label, *g_btn2, *g_btn2_label;
static int g_added, g_loaded, g_run, g_tick;
static int g_rfd=-1, g_wfd=-1;
static char g_fuse='!';
static char g_res[TXT_LEN]; static int g_reslen;
static char g_note[96];
static char g_buf[720];
static char g_rx[4097]; static int g_rn;
static int g_st, g_wait, g_want, g_tmo, g_bad;
static int g_i, g_ph, g_t, g_gapok, g_stuck, g_cmdv, g_lat=-1;
static unsigned g_m[40];
static unsigned char g_z6[48], g_ent[96*32];
static char g_big[12288];
static int g_reg, g_t4, g_tconn, g_tdisc, g_lastcb, g_quiet, g_drop, g_cto;
static int put_file(const char*,const char*,int);
static int get_file(const char*,char*,int);
static unsigned g_fr[42]; static int g_frd;
static int g_step,g_seq,g_w0,g_rx0,g_idx,g_cccdh,g_h0,g_ackw,g_haves2,g_aform,g_mid0;
static int g_rc[3],g_ws[3],g_s2st,g_s4st; static unsigned g_cnt;
static unsigned char g_req6[32]; static int g_h6,g_p6;
static int g_nrem,g_lastst,g_lastrc,g_st0,g_st1,g_stx,g_arm,g_wok;
static int g_want_shot,g_want_disc,g_end,g_layout;
static unsigned g_wsec,g_wns;
static char g_vbuf[32]; static unsigned char g_x[8],g_s2f[17];
static unsigned char g_txd[48] __attribute__((aligned(4)));
static unsigned char g_req[32] __attribute__((aligned(4)));
static int g_op,g_oplen;
static int g_win=1,g_go; /* scan window 1 daily 2 pairing 3 exited */
static int g_wr[3]={-1,-1,-1},g_hit,g_discok,g_authok;
/* product state: written by manager thread, read by UI timer */
static volatile int g_svc,g_want_svc,g_fg,g_dirty,g_want_resel,g_thr;
static int g_hooked,g_closing,g_fails,g_pushes,g_rounds,g_outcome;
static int g_id_ok,g_have7,g_have_b;
static unsigned char g_req7[32],g_reqb[32];
static char g_serial[20],g_last[40]="ready",g_err[32];
static unsigned g_next,g_svc0,g_fg0,g_wl[30]; static int g_wl_held,g_wl_init;
static void *g_btn3,*g_btn3_label;
static int g_arm_off;
/* GPS: callback (uv loop) copies frames; manager judges */
static unsigned char g_gh[0x70];
static volatile unsigned char g_gf[2][136];
static volatile int g_gseq,g_gps_want,g_gps_on,g_gps_clr,g_gps_skip,g_gfd;
static int g_gseen,g_gps_fails,g_fix_id,g_fix_pushed;
static unsigned g_gps_since,g_gps_next,g_gps_got;
static int g_fix_ok,g_fix_lat,g_fix_lon,g_fix_use;
static unsigned g_fix_ep,g_fix_mono;
static unsigned long long g_prevts;
static int g_cand[3][4]; static int g_ncand; /* lat,lon,use,cn0 */
static unsigned char g_uvt[0x58]; static int g_uvt_on;
/*CRYPTO-BEGIN (LsSec MAC: Blowfish-CBC-MAC,
 * IV 01..08, BE block load/store, last block out; ctx=p18+s4x256)*/
static unsigned g_ctx[1042]; static unsigned char g_tab[64];
static unsigned bf_f(unsigned x){
  return ((g_ctx[18+(x>>24)]+g_ctx[274+((x>>16)&255)])^
          g_ctx[530+((x>>8)&255)])+g_ctx[786+(x&255)]; }
static void bf_enc(unsigned char*b){
  unsigned l=(b[0]<<24)|(b[1]<<16)|(b[2]<<8)|b[3];
  unsigned r=(b[4]<<24)|(b[5]<<16)|(b[6]<<8)|b[7],t; int i;
  for(i=0;i<16;i++){ l^=g_ctx[i]; r^=bf_f(l); t=l;l=r;r=t; }
  t=l;l=r;r=t; r^=g_ctx[16]; l^=g_ctx[17];
  b[0]=l>>24;b[1]=l>>16;b[2]=l>>8;b[3]=l;
  b[4]=r>>24;b[5]=r>>16;b[6]=r>>8;b[7]=r; }
static void mac24(const unsigned char*a,const unsigned char*b,
                  const unsigned char*c,unsigned char*out){
  unsigned char in[24],ch[8]={1,2,3,4,5,6,7,8}; int i,j;
  for(i=0;i<8;i++){ in[i]=a[i]; in[8+i]=b[i]; in[16+i]=c[i]; }
  for(j=0;j<24;j+=8){ for(i=0;i<8;i++) ch[i]^=in[j+i]; bf_enc(ch); }
  for(i=0;i<8;i++) out[i]=ch[i]; }
/*CRYPTO-END*/
static int load_mat(void){
  static unsigned char b[4232]; int n=get_file("/data/p40mat.bin",(char*)b,4232),i;
  unsigned sm=0;
  if(n!=4232) return n<0?-1:-2;
  for(i=0;i<4232;i++) sm+=b[i];
  if(sm!=MAT_SUM) return -3;
  for(i=0;i<1042;i++) g_ctx[i]=b[i*4]|(b[i*4+1]<<8)|(b[i*4+2]<<16)|((unsigned)b[i*4+3]<<24);
  for(i=0;i<64;i++) g_tab[i]=b[4168+i];
  { unsigned char c[4]={0,0,0,0};
    if(get_file("/data/p39cnt.bin",(char*)c,4)==4)
      g_cnt=c[0]|(c[1]<<8)|(c[2]<<16)|((unsigned)c[3]<<24);
    g_cnt++;
    c[0]=g_cnt;c[1]=g_cnt>>8;c[2]=g_cnt>>16;c[3]=g_cnt>>24;
    put_file("/data/p39cnt.bin",(char*)c,4); }
  return 0;
}

static int slen(const char*s){int n=0;while(s[n])n++;return n;}
static int put_file(const char*p,const char*d,int n){
  int fd=XOPEN(p,2),w,c; if(fd<0)return -1;
  w=XWRITE(fd,d,(unsigned)n); c=XCLOSE(fd);
  return (w==n&&c==0)?0:-2;
}
static int get_file(const char*p,char*d,int n){
  int fd=XOPEN(p,1),r; if(fd<0)return -1;
  r=XREAD(fd,d,(unsigned)n); XCLOSE(fd); return r;
}
static int fuse_set(char c){
  char b[8],v[8]; int i;
  b[0]=c; for(i=1;i<7;i++)b[i]=' '; b[7]='\n';
  if(put_file(FUSE_P,b,8))return -1;
  if(get_file(FUSE_P,v,8)!=8)return -2;
  for(i=0;i<8;i++) if(v[i]!=b[i])return -3;
  g_fuse=c; return 0;
}
static int save_res(void){
  static char f[TXT_LEN]; int i;
  for(i=0;i<TXT_LEN;i++) f[i]=i<g_reslen?g_res[i]:' ';
  return put_file(TXT_P,f,TXT_LEN);
}
/* AP monotonic clock, only for the >=1 s gap between 2006 writes
 * and the 3 s hold. clock_gettime 0x0c2cfdc4, clockid 1 =
 * monotonic in the NuttX time command; timespec
 * {i64 sec; long nsec}, 8-aligned. No wall clock anywhere in this
 * package: the frame is fixed, so no epoch can leak into it. If
 * monotonic fails, waits fall back to poll counts (poll_in(1) is
 * one 500 ms tick plus a tty round trip) and a 20-poll cap keeps
 * a frozen clock from hanging the round. */
static int mono(unsigned*sec,unsigned*ns){
  static unsigned ts[4] __attribute__((aligned(8)));
  if(CLOCK_GETTIME(1,ts)) return -1;
  *sec=ts[0]; *ns=ts[2]; return 0;
}
static void wait_stamp(void){ g_wok=!mono(&g_wsec,&g_wns); }
static int wait_done(unsigned secs){
  unsigned s,n,d;
  if(g_t>=20) return 1;
  if(!g_wok||mono(&s,&n)) return g_t>=(int)secs*2+1;
  d=s-g_wsec;
  if(d!=secs) return d>secs;
  return n>=g_wns;
}
static int idle_left(void){ /* seconds to auto-off, 5 min */
  unsigned sec,n; int e=0;
  if(g_wok&&!mono(&sec,&n)){ e=(int)(sec-g_wsec);
    if(g_t>=700) e=300; }       /* frozen clock: poll cap */
  else e=g_t;                   /* no clock: ~300 polls */
  return e>=300?0:300-e;
}
static int connected(void){ return g_run&&g_ph==7&&g_step>=5; }
static void render(void){ g_dirty=1; }  /* manager never touches LVGL */
static unsigned mono_sec(void){ unsigned a=0,b=0; mono(&a,&b); return a; }
static int now_epoch(unsigned*out){
  static unsigned ts[4] __attribute__((aligned(8)));
#ifdef Z6_SIM
  if(CLOCK_GETTIME(1,ts)) return -1;
  *out=1797563816u+ts[0]; return 0;
#else
  if(CLOCK_GETTIME(0,ts)) return -1;
  if(ts[1]||ts[0]<1735689600u||ts[0]>=2051222400u) return -1;
  *out=ts[0]; return 0;
#endif
}
static int fix_age(void){ return g_fix_ok?(int)(mono_sec()-g_fix_mono):-1; }
static int fix_pushable(void){
  int a=fix_age();
  return g_fix_ok&&a>=0&&a<=1800&&g_fix_pushed!=g_fix_id;
}
/* ---- GPS (3 stable eligible frames required) ---- */
static unsigned rd32v(volatile const unsigned char*p){
  return p[0]|(p[1]<<8)|(p[2]<<16)|((unsigned)p[3]<<24); }
static void gps_cb(void*h,int status,const unsigned char*d){
  int i; (void)h;
  if(status||!d) return;
  if(g_gps_skip>0){ g_gps_skip--; return; }   /* queued old frames */
  for(i=0;i<136;i++) g_gf[g_gseq&1][i]=d[i];
  g_gseq++;
}
static void gps_process(void){
  unsigned char f[136]; int i,lat,lon,use,cn0,seq=g_gseq;
  unsigned long long ts;
  if(seq==g_gseen) return;
  g_gseen=seq;
  for(i=0;i<136;i++) f[i]=g_gf[(seq-1)&1][i];
  if(g_gseq!=seq) return;                     /* torn: next tick */
  ts=rd32v(f)|((unsigned long long)rd32v(f+4)<<32);
  if(ts<=g_prevts) return;
  g_prevts=ts;
  use=(int)rd32v(f+0x4c); cn0=f[0x80];
  if(use<4||use>64||!cn0) { g_ncand=0; return; }
  if(f32bits_to_microdeg(rd32v(f+0x10),&lat)||
     f32bits_to_microdeg(rd32v(f+0x14),&lon)||!lat||!lon||
     lat<-90000000||lat>90000000||lon<-180000000||lon>180000000){
    g_ncand=0; return; }
  if(g_ncand==3){ for(i=0;i<2;i++){ int k; for(k=0;k<4;k++) g_cand[i][k]=g_cand[i+1][k]; } g_ncand=2; }
  g_cand[g_ncand][0]=lat; g_cand[g_ncand][1]=lon;
  g_cand[g_ncand][2]=use; g_cand[g_ncand][3]=cn0; g_ncand++;
  if(g_ncand<3) return;
  { int a,b,ok=1,best=2; unsigned ep;
    for(a=0;a<3;a++) for(b=0;b<3;b++){
      int dl=g_cand[a][0]-g_cand[b][0],dn=g_cand[a][1]-g_cand[b][1];
      if(dl<0)dl=-dl; if(dn<0)dn=-dn;
      if(dl>900||dn>1200) ok=0; }
    if(!ok) return;
    for(a=0;a<3;a++) if(g_cand[a][3]>=g_cand[best][3]) best=a;
    if(now_epoch(&ep)) return;                /* no sane UTC: no fix */
    /* jump >~500m from a fresh fix needs this same 3-frame proof,
     * which we just had, so accept; single frames never update */
    g_fix_lat=g_cand[best][0]; g_fix_lon=g_cand[best][1];
    g_fix_use=g_cand[best][2]; g_fix_ep=ep; g_fix_mono=mono_sec();
    if(!g_fix_ok||g_fix_pushed==g_fix_id) g_fix_id++;
    g_fix_ok=1;
    if(!g_gps_got) g_gps_got=mono_sec();
    render();
  }
}
static void uv_gps_cb(void*t){   /* miwear uv loop only */
  (void)t;
  if(g_gps_want&&!g_gps_on&&LOOP_PTR){
    int r=UV_SUB(LOOP_PTR,g_gh,META_GPS,(void*)gps_cb);
    g_gfd=(int)rd32v(g_gh+0x50);
    if(r==0&&g_gfd>0){ g_gps_on=1; g_gps_clr=1; g_gps_skip=2; }
    else g_gps_want=0;
  } else if(g_gps_on&&g_gps_clr){
    int prm[2]; prm[0]=4; prm[1]=15; g_gps_clr=0;
    IOCTL(g_gfd,0xa86,prm);                   /* clear test flag, never 14 */
  } else if(!g_gps_want&&g_gps_on){
    UV_UNSUB(g_gh); g_gps_on=0;
  }
  if(!g_svc&&!g_want_svc&&!g_gps_on&&g_uvt_on){
    g_uvt_on=0; AUV_TSTOP(g_uvt);
  }
}
/* ---- UI layer only; state machine untouched.
 * ui_render only READS existing state and classifies it. Entries pinned in fw v1.6.113:
 * obj_create/add_flag(bit0=HIDDEN special-cased in the fn)/clear_flag,
 * style setters (obj,value,selector), text_align 2=CENTER (miwear
 * button-label helper 0x0c6fc469 sets 2 + align 9), align 1=TOP_LEFT
 * 2=TOP_MID 9=CENTER. Pressed state: miwear's own button-bg helper
 * 0x0c6fc4e5 sets default + 0x20 pressed (colour x0.70) + 0x80
 * disabled in one call, so a press can never flash theme blue.
 * Fonts: lvx_font_create 0x0c472155 NEVER returns NULL -- on failure
 * it returns the built-in default 0x3c0942dc (disasm 0x0c4721c4), so
 * that pointer (or NULL) is the failure test. If the first font
 * fails, g_zh=0: no font is set anywhere and every string is
 * English (default small font, same boxes, never blank). A later
 * size failing reuses the previous good font. Fonts fetched once. */
#define OBJ_CREATE ((void *(*)(void*))0x0c436dfd)
#define ADD_FLAG   ((void (*)(void*,int))0x0c436e19)
#define CLR_FLAG   ((void (*)(void*,int))0x0c436e99)
#define ST_BG      ((void (*)(void*,unsigned,int))0x0c43dd19)
#define ST_OPA     ((void (*)(void*,int,int))0x0c43dd2d)
#define ST_RAD     ((void (*)(void*,int,int))0x0c43e011)
#define ST_TCOL    ((void (*)(void*,unsigned,int))0x0c43df99)
#define ST_FONT    ((void (*)(void*,void*,int))0x0c43dfc1)
#define ST_TALIGN  ((void (*)(void*,int,int))0x0c43dffd)
#define ST_PAD16   ((void (*)(void*,int,int))0x0c43dca1)
#define ST_PAD17   ((void (*)(void*,int,int))0x0c43dcb5)
#define ST_PAD18   ((void (*)(void*,int,int))0x0c43dcc9)
#define ST_PAD19   ((void (*)(void*,int,int))0x0c43dcdd)
#define BTN_BG     ((void (*)(void*,unsigned))0x0c6fc4e5)
#define FONT_CREATE ((void *(*)(const char*,int,int))0x0c472155)
#define FONT_DEFAULT ((void*)0x3c0942dc)
#define C_CARD 0xff1b1d21u
#define C_CARD2 0xff23262cu
#define C_INK 0xffffffffu
#define C_SUB 0xff9ba1abu
#define C_DIM 0xff5c626cu
#define C_INNER 0xff15171bu
#define C_ERR 0xffff5a4eu
#define NI __attribute__((noinline))
static int g_zh;
/* UI strings in one blob per language: the watchface resource slot
 * is 31652B total, and ~75 string literals would cost >1.5KB of
 * literals+relocations. Order = the enum, S(i) walks to entry i. */
enum { OFFLINE,CONNECT,RETRY,TAIL,NOCAM,COUNTS,COUNTS0,FIX,SEARCH,CONFIRM,CONFIRM2,BTSTUCK,REBOOT,NOBT,SYNCX2,STARTFAIL,REBOOT2,CONNECTED,FIXAGE,SHOOT,SHOOTING,SYNCING,CANCEL,RESELING,OTHEROFF,HALFPRESS,WAKE2,SYNCONCE,SYNC2,FINDING,SCANFMT,STARTING,DISCONNING,CONNECTING,LOCSENT,FIXFMT,RECONNECT,WRONG,TAPRESEL,NOTFOUND,TIMEOUT,DROPPED,IDLE,FAILED,SYNCX2B,SVCOFF,SERVICE,SVCON,TAP2,DISC,RESELECT,STANDBY,ANOTHER,SVCFIRST,REMOTE,CHECKCAM,MENUSHOW,WAITOFF,CLOCK,AGAIN };
/* v6 SIM slimming ONLY: the sim resources overflowed the slot
 * by ~376B after the power fixes. The simulator drops the
 * Chinese string blob and S() always returns the English blob
 * (same entry order, same formats, same UI/power/protocol
 * logic). The shipping build compiles both blobs unchanged;
 * build_z6.py asserts Chinese present in shipping, absent in sim. */
#ifndef Z6_SIM
static const char g_szh[]=
  "未连接\0"
  "连接\0"
  "靠近相机后重试\0"
  "Z6 尾号 %s\0"
  "尚未选择相机\0"
  "已拍 %d  ·  位置 %d  ·  自动关闭 %d:%02d\0"
  "已拍 %d  ·  位置 %d\0"
  "已定位\0"
  "搜星中\0"
  "确认开启\0"
  "已确认，再点一下\0"
  "蓝牙卡住\0"
  "请重启手环\0"
  "手环蓝牙无回应\0"
  "同步一次手机，再点两下后台服务\0"
  "启动失败\0"
  "请重启手环后再试\0"
  "已连接\0"
  "%s · 定位 %d 分钟前\0"
  "拍摄\0"
  "拍摄中\0"
  "同步中\0"
  "取消\0"
  "重新选择中\0"
  "请关掉其他尼康\0"
  "请半按相机快门\0"
  "唤醒相机后自动继续\0"
  "请同步一次手机\0"
  "同步后自动继续\0"
  "正在找相机\0"
  "扫描 %s · %s\0"
  "正在启动\0"
  "正在断开\0"
  "正在连接\0"
  "位置已发送\0"
  "已定位 · %d 分钟前 · %d 颗星\0"
  "重新连接\0"
  "不是这台相机\0"
  "要换就点重新选择\0"
  "没找到相机\0"
  "连接超时\0"
  "连接已断开\0"
  "空闲已断开\0"
  "连接失败\0"
  "同步后点两下后台服务\0"
  "%s · 后台服务未开启\0"
  "后台服务\0"
  "运行中 · 点按关闭\0"
  "点两下开启\0"
  "断开连接\0"
  "重新选择\0"
  "回到待机\0"
  "换一台相机\0"
  "先开后台服务\0"
  "遥控\0"
  "先检查相机\0"
  "相机菜单须显示\0"
  "WAIT / OFF 时不要启动\0"
  "可能影响相机时钟\0"
  "再点一次\0";
#endif
static const char g_sen[]=
  "Offline\0"
  "CONNECT\0"
  "move closer\0"
  "Z6 ..%s\0"
  "no camera yet\0"
  "shots %d  loc %d  off %d:%02d\0"
  "shots %d  loc %d\0"
  "GPS FIX\0"
  "GPS ...\0"
  "CONFIRM\0"
  "tap again\0"
  "BT stuck\0"
  "reboot band\0"
  "No BT reply\0"
  "sync, SERVICE x2\0"
  "Start failed\0"
  "reboot band, retry\0"
  "Connected\0"
  "%s  fix %dm\0"
  "SHOOT\0"
  "...\0"
  "...\0"
  "CANCEL\0"
  "Reselecting\0"
  "other Nikons off\0"
  "Half-press\0"
  "then wait\0"
  "Sync phone once\0"
  "then wait\0"
  "Finding\0"
  "scan %s  %s\0"
  "Starting\0"
  "Disconnecting\0"
  "Connecting\0"
  "Loc sent\0"
  "fix %dm  u%d\0"
  "CONNECT\0"
  "Wrong camera\0"
  "tap RESELECT\0"
  "No camera\0"
  "Timeout\0"
  "Dropped\0"
  "Idle\0"
  "Failed\0"
  "sync, SERVICE x2\0"
  "%s  service off\0"
  "SERVICE\0"
  "on - tap to stop\0"
  "tap twice\0"
  "DISC\0"
  "RESELECT\0"
  "standby\0"
  "other camera\0"
  "service first\0"
  "REMOTE\0"
  "Check camera\0"
  "menu must show\0"
  "WAIT/OFF: no start\0"
  "clock risk\0"
  "tap again\0";
static NI const char*S(int i){
#ifdef Z6_SIM
  const char*p=g_sen; (void)g_zh;
#else
  const char*p=g_zh?g_szh:g_sen;
#endif
  while(i--){ while(*p)p++; p++; } return p; }
/* Two-tap guard: g_arm_off = signed expiry tick (+ service off,
 * - disconnect), 8 ticks = 4s. pend() 0 none, 1/-1 live, 2 just
 * expired or state moved on (cleared here, caller swallows tap). */
static NI int pend(void){ int a=g_arm_off;
  if(!a) return 0;
  if((a>0?a:-a)>g_tick&&(a>0?g_svc||g_want_svc:connected()))
    return a>0?1:-1;
  g_arm_off=0; g_dirty=1; return 2; }
static NI void w_bg(void*o,unsigned c){ if(o)ST_BG(o,c,0); }
static NI void w_tc(void*o,unsigned c){ if(o)ST_TCOL(o,c,0); }
static NI void w_bb(void*o,unsigned c){ if(o)BTN_BG(o,c); }
static NI void w_sz(void*o,int w,int h){ OBJ_SET_SIZE(o,w,h); }
static NI void w_at(void*o,int x,int y){ OBJ_ALIGN(o,1,x,y); }
static NI void w_wd(void*o,int w){ OBJ_SET_WIDTH(o,w); }
static int g_font_tried;
static void *g_fnt[9];
/* 0 title-sub 1 gps-pill 2 gps-dot 3 gps-txt 4 sub 5 ring 6 gap
 * 7 info 8 svc-dot 9 svc-sub 10 r-sub 11..18 confirm group */
static void *g_u[19];
static void ui_fonts(void){
  static const char *fam[3]={"MiSansW_Demibold","MiSansW_Medium","MiSansW_Regular"};
  static const signed char sp[9][2]={{0,34},{0,30},{0,28},{0,24},
    {1,23},{1,18},{2,19},{2,17},{2,16}};
  int i; void *good=0;
  if(g_font_tried) return;
  g_font_tried=1;
  for(i=0;i<9;i++){
    void *f=FONT_CREATE(fam[sp[i][0]],sp[i][1],0);
    if(!f||f==FONT_DEFAULT) f=0;
    if(i==0&&!f){ g_zh=0;
      return; }
    if(f) good=f; else f=good;
    g_fnt[i]=f;
  }
  g_zh=1;
}
static NI void ui_pad0(void*o){
  ST_PAD16(o,0,0); ST_PAD17(o,0,0); ST_PAD18(o,0,0); ST_PAD19(o,0,0); }
static NI void *ui_lab(void*p,int x,int y,int w,int f,unsigned c,int ctr){
  void *o=LABEL_CREATE(p); if(!o) return 0;
  w_wd(o,w); w_at(o,x,y);
  ST_TALIGN(o,ctr?2:1,0); w_tc(o,c);
  if(g_zh&&g_fnt[f]) ST_FONT(o,g_fnt[f],0);
  return o;
}
static NI void *ui_box(void*p,int x,int y,int w,int h,int r,unsigned c){
  void *o=OBJ_CREATE(p); if(!o) return 0;
  w_sz(o,w,h); w_at(o,x,y);
  w_bg(o,c); ST_OPA(o,255,0); ST_RAD(o,r,0);
  ui_pad0(o);
  CLR_FLAG(o,2|0x10);            /* not clickable, not scrollable */
  return o;
}
static NI void ui_btnstyle(void*o,int r){
  ST_RAD(o,r,0); ST_RAD(o,r,0x20);
  ST_OPA(o,255,0); ST_OPA(o,255,0x20); ST_OPA(o,255,0x80);
  ui_pad0(o);
  CLR_FLAG(o,0x10);
}
static NI void *ui_btn(void*p,int x,int y,int w,int h,int r,void*cb){
  void *o=BTN_CREATE(p); if(!o) return 0;
  w_sz(o,w,h); w_at(o,x,y); ui_btnstyle(o,r);
  OBJ_ADD_EVENT(o,cb,7,0); return o; }
static NI void ui_txt(void*o,const char*t){ if(o) LABEL_SET_TEXT(o,t); }
static NI void ui_hide(void*o,int h){ if(o){ if(h)ADD_FLAG(o,1); else CLR_FLAG(o,1); } }
static NI int ui_pre(const char*s,const char*p){
  int i; for(i=0;p[i];i++) if(s[i]!=p[i]) return 0; return 1;
}
static NI void w_fnt(void*o,int i){ if(g_zh&&o) ST_FONT(o,g_fnt[i],0); }
static void ui_render(void){
  char sb[112],tail[40],counts[80],raw[96];
  const char *head=S(OFFLINE),*sub=tail,*info=counts;
  const char *btn=S(CONNECT),*retry=S(RETRY);
  unsigned ring=0xfff2f3f5u,inner=C_INNER,bcol=C_INK,hcol=C_INK;
  int a=fix_age(),i,arm=(!g_svc&&g_arm),conn=connected(),bf=2,l;
  if(!g_label) return;
  if(g_serial[0]){ int n=slen(g_serial);
    SNPRINTF(tail,sizeof tail,S(TAIL),g_serial+(n>4?n-4:0)); }
  else SNPRINTF(tail,sizeof tail,"%s",S(NOCAM));
  l=g_svc?(int)(21600-(mono_sec()-g_svc0)):0; if(l<0)l=0;
  if(g_svc) SNPRINTF(counts,sizeof counts,
    S(COUNTS),
    g_nrem,g_pushes,l/3600,(l/60)%60);
  else SNPRINTF(counts,sizeof counts,S(COUNTS0),
    g_nrem,g_pushes);
  /* GPS pill: state only, never coordinates */
  ui_txt(g_u[3],g_fix_ok?S(FIX):
    (g_gps_on||g_gps_want)?S(SEARCH):"GPS -");
  if(g_u[2]) w_bg(g_u[2],g_fix_ok?0xff2ecc71u:
    (g_gps_on||g_gps_want)?0xffffb020u:C_DIM);
  if(g_u[3]) w_tc(g_u[3],(g_fix_ok||g_gps_on||g_gps_want)?C_INK:C_SUB);
  for(i=11;i<19;i++) ui_hide(g_u[i],!arm);
  ui_hide(g_label,arm); ui_hide(g_btn,arm); ui_hide(g_btn3,arm);
  for(i=4;i<8;i++) ui_hide(g_u[i],arm);
  if(arm){
    if(g_btn2){ w_sz(g_btn2,304,84); w_at(g_btn2,16,376);
      w_bb(g_btn2,0xffffb020u); }
    ui_hide(g_u[8],1);
    if(g_btn2_label){ w_wd(g_btn2_label,304);
      w_at(g_btn2_label,0,14); w_tc(g_btn2_label,0xff1a1200u);
      w_fnt(g_btn2_label,3);
      ui_txt(g_btn2_label,S(CONFIRM)); }
    if(g_u[9]){ w_wd(g_u[9],304); w_tc(g_u[9],0xff5a4300u);
      ui_txt(g_u[9],S(CONFIRM2)); }
    return;
  }
  if(g_err[0]){
    ring=0xff3a3e46u; hcol=C_ERR; bcol=C_DIM; info=g_err;
    if(ui_pre(g_err,"BT STUCK")){
      head=S(BTSTUCK); sub=S(REBOOT);
    } else if(ui_pre(g_err,"NO SENSOR")||ui_pre(g_err,"SENSOR")||
              ui_pre(g_err,"A FAIL")){
      head=S(NOBT);
      sub=S(SYNCX2);
    } else { head=S(STARTFAIL);
      sub=S(REBOOT2); }
  } else if(conn){
    head=S(CONNECTED);
    if(g_fix_ok){ SNPRINTF(sb,sizeof sb,S(FIXAGE),
      tail,a/60); sub=sb; }
    if(g_step==6){ inner=0xffe60012u; btn=S(SHOOT); bf=1; }
    else { inner=0xff7a000au; btn=g_step==5?S(SHOOTING):S(SYNCING); }
  } else if(g_run){
    SNPRINTF(raw,sizeof raw,"%s",g_note[0]?g_note:g_last);
    for(i=0;raw[i];i++) if(raw[i]=='\n') raw[i]=' ';
    ring=0xff2f7cffu; inner=0xff10233fu; info=raw;
    btn=g_fg?S(CANCEL):S(CONNECT);
    if(ui_pre(g_last,"reselect")&&!ui_pre(g_note,"WAKE")){
      head=S(RESELING); sub=S(OTHEROFF);
    } else if(ui_pre(g_note,"WAKE Z6")){
      head=S(HALFPRESS);
      sub=S(WAKE2);
    } else if(ui_pre(g_note,"SYNC PHONE ONCE")){
      head=S(SYNCONCE);
      sub=S(SYNC2);
    } else if(ui_pre(g_note,"scanning")){
      head=S(FINDING); info=counts;
      SNPRINTF(sb,sizeof sb,S(SCANFMT),g_note+9,tail);
      sub=sb;
    } else if(ui_pre(g_note,"waking")||ui_pre(g_note,"starting")||
              ui_pre(g_note,"sensor quiet")||!g_note[0])
      head=S(STARTING);
    else if(ui_pre(g_note,"disconnecting")){
      head=S(DISCONNING); info=counts;
    } else head=S(CONNECTING);
  } else if(g_svc){
    if(ui_pre(g_last,"location sent")&&g_fix_ok){
      head=S(LOCSENT);
      SNPRINTF(sb,sizeof sb,S(FIXFMT),
        a/60,g_fix_use); sub=sb;
    } else if(ui_pre(g_last,"reselect")){
      head=S(RESELING); sub=S(OTHEROFF);
    } else if(ui_pre(g_last,"WRONG CAM")){
      ring=C_ERR; hcol=C_ERR; btn=S(RECONNECT); info=g_last;
      head=S(WRONG);
      sub=S(TAPRESEL);
    } else if(ui_pre(g_last,"no Z6")||ui_pre(g_last,"camera dropped")||
              ui_pre(g_last,"connect timeout")){
      ring=C_ERR; hcol=C_ERR; btn=S(RECONNECT); info=g_last; sub=retry;
      head=ui_pre(g_last,"no Z6")?S(NOTFOUND):
        ui_pre(g_last,"connect")?S(TIMEOUT):S(DROPPED);
    } else if(ui_pre(g_last,"idle"))
      head=S(IDLE);
    else if(g_last[0]&&!ui_pre(g_last,"ready")&&!ui_pre(g_last,"service")&&
            !ui_pre(g_last,"shot sent")&&!ui_pre(g_last,"no GPS")&&
            !ui_pre(g_last,"location")){
      ring=C_ERR; hcol=C_ERR; btn=S(RECONNECT); info=g_last; sub=retry;
      head=S(FAILED);
    }
    if(ui_pre(g_note,"sync phone")){
      head=S(SYNCONCE);
      sub=S(SYNCX2B);
    }
  } else {
    ring=0xff3a3e46u; bcol=C_DIM;
    SNPRINTF(sb,sizeof sb,S(SVCOFF),tail);
    sub=sb;
  }
  ui_txt(g_label,head); w_tc(g_label,hcol);
  ui_txt(g_u[4],sub); ui_txt(g_u[7],info);
  if(g_u[5]) w_bg(g_u[5],ring);
  if(g_btn) w_bb(g_btn,inner);
  if(g_btn_label){ ui_txt(g_btn_label,btn); w_tc(g_btn_label,bcol);
    w_fnt(g_btn_label,bf); }
  /* bottom cards */
  if(g_btn2){ w_sz(g_btn2,146,84); w_at(g_btn2,16,376);
    w_bb(g_btn2,C_CARD2); }
  ui_hide(g_u[8],!g_svc);
  if(g_btn2_label){ w_wd(g_btn2_label,146);
    w_at(g_btn2_label,g_svc?9:0,14); w_tc(g_btn2_label,C_INK);
    w_fnt(g_btn2_label,4);
    ui_txt(g_btn2_label,S(SERVICE)); }
  if(g_u[9]){ w_wd(g_u[9],146); w_tc(g_u[9],C_SUB);
    ui_txt(g_u[9],g_svc?S(SVCON):
      S(TAP2)); }
  if(g_btn3) w_bb(g_btn3,g_svc?C_CARD2:C_CARD);
  if(g_btn3_label){ w_tc(g_btn3_label,g_svc?C_INK:C_SUB);
    ui_txt(g_btn3_label,conn?S(DISC):S(RESELECT)); }
  w_tc(g_u[10],C_SUB);
  ui_txt(g_u[10],conn?S(STANDBY):
    g_svc?S(ANOTHER):S(SVCFIRST));
  { int q=pend();          /* pending card recoloured */
    if(q==1){ w_bb(g_btn2,0xffffb020u);
      w_tc(g_btn2_label,0xff1a1200u); w_tc(g_u[9],0xff5a4300u);
      ui_txt(g_u[9],S(AGAIN)); }
    else if(q==-1){ w_bb(g_btn3,0xffe60012u);
      w_tc(g_btn3_label,C_INK); w_tc(g_u[10],C_INK);
      ui_txt(g_u[10],S(AGAIN)); } }
  PF("[Z6] %s | %s | %s\n",head,sub,info);
}
static int find_from(const char*s,int from){
  int i,j,n=slen(s);
  for(i=from;i+n<=g_rn;i++){
    for(j=0;j<n&&g_rx[i+j]==s[j];j++);
    if(j==n)return i;
  }
  return -1;
}
static int count_of(const char*s){
  int i=0,c=0;
  while((i=find_from(s,i))>=0){c++;i++;}
  return c;
}
static int parse_w(unsigned a,unsigned*out){
  char nd[20]; int i,j; unsigned v=0;
  SNPRINTF(nd,sizeof nd,"0x%08x = 0x",a);
  i=find_from(nd,0); if(i<0)return -1;
  i+=slen(nd);
  for(j=0;j<8;j++){ char c=g_rx[i+j]; int d;
    if(c>='0'&&c<='9')d=c-'0';
    else if(c>='a'&&c<='f')d=c-'a'+10;
    else return -1;
    v=(v<<4)|(unsigned)d; }
  *out=v; return 0;
}
static void drain(void){
  int n;
  while(g_rn<3800){
    n=XREAD(g_rfd,g_rx+g_rn,256);
    if(n<=0)break;
    g_rn+=n;
  }
  g_rx[g_rn]=0;
}
/* THE only tty write. Guarded: code/init words, cmd enum after
 * transfer, hook+gap slots with two values each. */
static char g_tx[560]; static int g_txn;
static void tx_add(unsigned a,unsigned v,int hasv,unsigned len){
  if(hasv){
    int ok=((a>=CODEA&&a<CODEA+CODE_N*4)||
            (a>=MBOX&&a<MBOX+INIT_N*4)||a==HOOK||a==GAP)&&!(a&3);
    if(a==HOOK&&(v!=0x003a0081u&&v!=ORIG)) ok=0;
    if(a==GAP) ok=0; /* no GAP hook in product */
    if(g_st>5&&a>=CODEA&&a<MBOX+INIT_N*4&&a!=MBOX+4) ok=0;
    if(a==MBOX+4&&v>7) ok=0;
    { unsigned h=g_m[17];
      if(h>=0x201a0780u&&h<0x20220000u&&!(a&3)){
        unsigned o=a-(h+3072);
        if(o<12||(o>=64&&o<144)) ok=1;   /* seq/op/len + req + tx only */
        if(o==0&&v>10000) ok=0;
        if(o==4&&v>3) ok=0;
        if(o==8&&v>41) ok=0;
      } }
    if(!ok){ g_bad=100; return; }
    g_txn+=SNPRINTF(g_tx+g_txn,560-g_txn,"mw %08x=%08x\n",a,v);
  } else if(len)
    g_txn+=SNPRINTF(g_tx+g_txn,560-g_txn,"mw %08x %x\n",a,len);
  else
    g_txn+=SNPRINTF(g_tx+g_txn,560-g_txn,"mw %08x\n",a);
}
static int tx_send(int want,int tmo){
  int n;
  drain(); g_rn=0; g_rx[0]=0;
  *ERRNO_PTR()=0;
  n=XWRITE(g_wfd,g_tx,(unsigned)g_txn);
  g_txn=0;
  if(n<=0) return -1;
  g_want=want; g_tmo=tmo; g_wait=1;
  return 0;
}
static void finish(char f,const char*line){  /* fatal only */
  if(line) SNPRINTF(g_err,sizeof g_err,"%s",line);
  g_run=0; g_wait=0; g_svc=0; g_want_svc=0; g_fg=0; g_gps_want=0;
  g_note[0]=0;
  if(g_rfd>=0)XCLOSE(g_rfd); if(g_wfd>=0)XCLOSE(g_wfd);
  g_rfd=g_wfd=-1;   /* close both: a retry must not reopen over them */
  if(g_wl_held){ g_wl_held=0; PM_WL_RELAX(g_wl); }
  fuse_set(f); render();
}
static void phase(char c){
  if(c>='A'&&c<='D') fuse_set(c);   /* fuse only while installing hooks */
  render();
}
static unsigned word_at(int i,unsigned*a){
  if(i<CODE_N){ *a=CODEA+i*4; return g_code[i]; }
  *a=MBOX+(i-CODE_N)*4; return g_init[i-CODE_N];
}
static void btmsg_kick(int);
static void go(int st);
static void poll_in(int ticks){ g_st=8; g_tmo=ticks; render(); }
/* states: 1 hooks dump 2 landing 3 batch 4 verify 5 magic
 * 6 hook write 7 readback 8 poll wait 9 poll 10 cmd write
 * 11 restore 12 restore readback 13 read table */
static unsigned reg_addr(void){
  return g_reg==0?0x201a06e0u:g_m[17]; }
static int reg_len(void){
  int n=g_m[29]>96?96:g_m[29];
  if(g_reg&&!(g_m[17]>=0x201a0780u&&g_m[17]<0x20220000u)) return 0;
  return g_reg==0?48:n*32; }
static void go(int st){
  int i,n; unsigned a; g_st=st; g_txn=0; n=1;
  if(st==1){ tx_add(0x20190f80u,0,0,0x40); tx_add(GAP,0,0,0); n=2; }
  else if(st==2){ tx_add(CODEA,0,0,0x20); }
  else if(st==3){
    for(i=0;i<16&&g_i+i<CODE_N+INIT_N;i++){
      unsigned v=word_at(g_i+i,&a); tx_add(a,v,1,0); }
    n=i;
  }
  else if(st==4){ /* g_i = byte offset in code, or -1 = init */
    if(g_i<0) tx_add(MBOX,0,0,INIT_N*4);
    else { int l=CODE_N*4-g_i; if(l>128)l=128;
      tx_add(CODEA+g_i,0,0,l); }
  }
  else if(st==5){ tx_add(MBOX,0x3939c0deu,1,0); }
  else if(st==6){ tx_add(HOOK,0x003a0081u,1,0); }
  else if(st==7||st==12){ tx_add(HOOK,0,0,0);
    if(g_gapok){ tx_add(GAP,0,0,0); n=2; } }
  else if(st==9){ tx_add(MBOX,0,0,0xa0); g_frd=0;
    if(g_m[17]>=0x201a0780u&&g_m[17]<0x20220000u){
      tx_add(g_m[17]+3072,0,0,168); n=2; g_frd=1; } }
  else if(st==14){ unsigned h=g_m[17]+3072;
    for(i=0;i<8;i++) tx_add(h+64+i*4,*(unsigned*)(g_req+i*4),1,0);
    n=8; }                            /* req alone: tty batch cap */
  else if(st==15){ unsigned h=g_m[17]+3072; int nw=(g_oplen+3)/4;
    for(i=0;i<nw;i++) tx_add(h+96+i*4,*(unsigned*)(g_txd+i*4),1,0);
    tx_add(h+4,g_op,1,0); tx_add(h+8,g_oplen,1,0);
    tx_add(h,g_seq,1,0);              /* seq last */
    n=nw+3; }
  else if(st==10){ tx_add(MBOX+4,g_cmdv,1,0); }
  else if(st==11){ tx_add(HOOK,ORIG,1,0);
    if(g_gapok){ tx_add(GAP,GAPO,1,0); n=2; } }
  else if(st==13){ int l=reg_len()-g_i; if(l>128)l=128;
    tx_add(reg_addr()+g_i,0,0,l); }
  else return;
  if(g_bad==100){ finish('x',"GUARD FAIL"); return; }
  if(tx_send(n,30)) finish('x',st>=6?"TX FAIL reboot":"TX FAIL");
}
/* ---- result formatting ---- */
static int nik_id(unsigned char*e){
  static const unsigned char b[12]=
    {0x61,0x55,0xbd,0xb9,0xc7,0x6d,0x62,0x8d,0x55,0x42,0xd4,0x3d};
  int i; for(i=0;i<12;i++) if(e[4+i]!=b[i]) return -1;
  return (e[18]|e[19])?-1:e[16]|(e[17]<<8);
}
static unsigned char*find_id(int id){
  int i,n=g_m[29]>96?96:g_m[29];
  for(i=0;i<n;i++) if(nik_id(g_ent+i*32)==id) return g_ent+i*32;
  return 0;
}
/* v6: actually send the designed cmd5. Stub uv_cb: want =
 * (M[1]==5 && M[2]!=1) ? 2000 : 200, dispatch has no cmd5
 * branch, so it only slows the sensor timer between rounds
 * (scan state 1 keeps 200ms). Cost: the next cmd7/cmd1 may each
 * wait up to one 2s stub tick; ph21/ph0 poll caps (15/20) are
 * far above that. Optional: a failed write must NOT be fatal
 * (go() would finish('x')), so write directly and swallow it.
 * Consume the prompt here (bounded 10x50ms, manager thread) so
 * no unawaited reply can be mistaken for the next command's;
 * if it never comes, the next tx_send drains it anyway.
 * Skipped when the service is going away: restore() sends cmd0
 * (timer stop) on the next tick. */
static void stub_idle(void){ int i;
  if(g_wfd<0||!g_want_svc) return;
  g_st=10; g_txn=0; tx_add(MBOX+4,5,1,0);
  if(g_bad==100||tx_send(1,30)){ g_wait=0; return; }
  for(i=0;i<10;i++){ drain(); if(count_of("sensor>")) break;
    USLEEP(50000); }
  g_wait=0;
}
/* outcome 0 no camera, 1 ok, 2 fail, 3 wrong camera */
static void round_done(int o){
  unsigned now=mono_sec();
  g_run=0; g_wait=0; g_ph=0; g_step=0; g_note[0]=0; g_want_shot=0;
  if(o==0){ SNPRINTF(g_last,sizeof g_last,"no Z6 found");
    g_next=now+(g_fg?10:60); }
  else if(o==1){ g_fails=0; g_next=now+30; }
  else if(o==3){ SNPRINTF(g_last,sizeof g_last,"WRONG CAM - reselect?");
    g_fg=0; g_next=now+300; }
  else { g_fails++; if(g_vbuf[0]) SNPRINTF(g_last,sizeof g_last,"%s",g_vbuf);
    g_fg=0; g_next=now+(g_fails>=3?300:120); }
  g_vbuf[0]=0; stub_idle(); render();
}
static void restore(void){ /* close service: cmd0 stops stub timer,
  * then restore async hook (no GAP hook), verify, release lock */
  g_end=1; g_closing=1; g_run=1; g_cmdv=0; go(10); }
static void stuck_read(int k){ (void)k;
  SNPRINTF(g_err,sizeof g_err,"BT STUCK - reboot band");
  restore(); }
static void do_disconn(void){
  g_ph=5; g_t=0; g_cmdv=3; go(10); }

static void auth_fail(const char*fmt,int a){
  SNPRINTF(g_vbuf,sizeof g_vbuf,fmt,a); g_outcome=2; do_disconn(); }
static void send_op(int op,int len){
  g_seq++; g_op=op; g_oplen=len; g_ackw=1; g_t=0;
  g_w0=g_fr[5]; g_rx0=g_fr[8]; g_ph=7; go(14); }
static void auth_begin(void){
  g_discok=1;
  unsigned char*a0=find_id(0x2000); int i,n=g_m[29]>96?96:g_m[29],nx=0x10000;
  if(g_m[2]==6){ SNPRINTF(g_vbuf,sizeof g_vbuf,"camera dropped");
    round_done(2); return; }
  if(!find_id(0xde00)){ auth_fail("NOT NIKON noDE00",0); return; }
  if(!a0){ auth_fail("NO 2000",0); return; }
  g_h0=*(unsigned*)a0&0xffff;
  for(i=0;i<32;i++) g_req[i]=a0[i];       /* discovered entry verbatim */
  for(i=0;i<n;i++){ unsigned char*e=g_ent+i*32;
    int h=*(unsigned*)e&0xffff;
    if(h>g_h0&&e[0x14]!=4&&h<nx) nx=h; }
  for(i=0;i<n;i++){ unsigned char*e=g_ent+i*32;
    int h=*(unsigned*)e&0xffff;
    if(e[0x14]==4&&(e[16]|(e[17]<<8))==0x2902&&nik_id(e)<0
       &&h>g_h0&&h<nx) g_cccdh=h; }
  if(!g_cccdh){ auth_fail("NO CCCD",0); return; }
  { unsigned char*d=find_id(0x2006);
    if(!d){ auth_fail("NO 2006",0); return; }
    g_h6=*(unsigned*)d&0xffff; g_p6=d[0x18];
    if(d[0x14]!=3){ auth_fail("2006 KIND %d",d[0x14]); return; }
    /* write-with-response only: props 0x04 would make the stack
     * send a Write Command (no receipt), so refuse both ways */
    if((g_p6&12)!=8){ auth_fail("2006 NOWR p%d",g_p6); return; }
    for(i=0;i<32;i++) g_req6[i]=d[i]; }
  { unsigned char*d=find_id(0x2007),*b=find_id(0x200b);
    g_have7=(d&&d[0x14]==3&&(d[0x18]&8));
    if(g_have7) for(i=0;i<32;i++) g_req7[i]=d[i];
    g_have_b=(b&&b[0x14]==3);
    if(g_have_b) for(i=0;i<32;i++) g_reqb[i]=b[i]; }
  g_step=0; send_op(1,0);
}
static void make_x(void){
  unsigned char a[8],b[8],c[8]; int i;
  unsigned v[6]; v[0]=g_cnt; v[1]=g_m[3]^(mono_sec()<<8)^(unsigned)g_seq;
  v[2]=g_m[17]; v[3]=g_m[4]^g_m[6]*2654435761u; v[4]=g_m[26]^(g_m[28]<<8);
  v[5]=(unsigned)g_tconn*131+g_tdisc;
  for(i=0;i<8;i++){ a[i]=v[i/4]>>((i&3)*8); b[i]=v[2+i/4]>>((i&3)*8);
    c[i]=i<6?g_z6[i]:(v[4+(i-6)]>>8); }
  mac24(a,b,c,g_x);   /* counter guarantees no reuse */
}
static void send_s1(void){
  int i; make_x(); g_txd[0]=1;
  for(i=0;i<8;i++){ g_txd[1+i]=g_x[i]; g_txd[9+i]=g_y[i]; }
  g_step=1; phase('H'); if(g_run) send_op(2,17);
}
static void rx_copy(unsigned char*d){
  int i; for(i=0;i<17;i++) d[i]=g_fr[36+i/4]>>((i&3)*8); }
static void got_s2(void){
  unsigned char f[17],o[8]; int i,j,ok;
  rx_copy(f); g_s2st=f[0];
  if((int)(g_fr[9]&0xffff)!=g_h0||f[0]!=2){
    auth_fail("FRAME@H2 s%d",f[0]); return; }
  for(i=0;i<17;i++) g_s2f[i]=f[i];
  g_haves2=1;
  for(i=0;i<8;i++){ mac24(g_tab+i*8,f+1,g_x,o); ok=1;
    for(j=0;j<8;j++) if(o[j]!=f[9+j]) ok=0;
    if(ok){ g_idx=i; break; } }
  if(g_idx<0){ auth_fail("PROOF NO IDX",0); return; }
  g_txd[0]=3;
  for(i=0;i<8;i++) g_txd[1+i]=g_x[i];
  mac24(g_tab+g_idx*8,g_x,f+1,g_txd+9);
  g_step=3; phase('I'); if(g_run) send_op(2,17);
}
static void send_rem(void); static void after_id(void);
static void got_s4(void){
  unsigned char f[17]; int i,z=1,pr=1;
  rx_copy(f); g_s4st=f[0];
  if((int)(g_fr[9]&0xffff)!=g_h0||f[0]!=4){
    auth_fail("FRAME@I4 s%d",f[0]); return; }
  g_mid0=1; for(i=1;i<9;i++) if(f[i]) g_mid0=0;
  for(i=9;i<17;i++){ if(f[i]) z=0; if(f[i]<32||f[i]>126) pr=0; }
  g_aform=z?1:pr?2:3;                    /* A itself discarded */
  g_authok=1; if(!g_run)return;
  if(g_have_b){ int q; for(q=0;q<32;q++) g_req[q]=g_reqb[q];
    g_step=9; send_op(3,0); }        /* serial before any business write */
  else after_id();
}
static unsigned g_last_push;
static void hold_or_done(void){
  if(g_fg){ g_step=6; g_t=0; wait_stamp(); g_note[0]=0; poll_in(1); }
  else { g_outcome=1; do_disconn(); }
}
static void send_loc(void){
  geo_fix_t fx; int i;
  fx.lat_microdeg=g_fix_lat; fx.lon_microdeg=g_fix_lon;
  fx.satellites=g_fix_use>255?255:g_fix_use; fx.altitude_m=0; /* ALT_PROVEN=0 */
  if(epoch_to_utc(g_fix_ep,0,&fx.utc)||nikon_geo_encode(&fx,g_txd)){
    hold_or_done(); return; }
  for(i=41;i<44;i++) g_txd[i]=0;
  for(i=0;i<32;i++) g_req[i]=g_req7[i];
  g_step=7; send_op(2,41);
}
static void maybe_loc(void){
  if(g_have7&&fix_pushable()) send_loc(); else hold_or_done();
}
/* Time frame. Offset from the band's own local civil time minus
 * epoch (so phone tz changes and DST are already inside it), DST
 * byte 0. Camera table (Z6 C3.80, 33 offsets): every whole hour
 * -11..+13 plus -4:30 -3:30 +3:30 +4:30 +5:30 +5:45 +6:30 +9:30;
 * anything else (+14, -12, +12:45...) = -1, caller skips time and
 * still pushes location. Stock parser 0x102b0220: h>=0 ? 60h+m :
 * 60h-m, so h truncates toward zero, m is the absolute remainder
 * (-270 = h-4 m30, NOT floor division). Offset 0 with zone "UTC"
 * is libc's silent fallback when zoneinfo failed to load, not a
 * real zone (London/Iceland say GMT): skip rather than set the
 * camera 8h wrong. now_epoch sanity (2025..2035) keeps the year
 * far from the 2100 shutter code. */
struct ztm { int f[10]; const char*z; };  /* sec min hour mday mon0 year-1900 wday yday isdst gmtoff, zone */
static int tz_frame(unsigned ep,unsigned char*out){
  static const short fr[8]={-270,-210,210,270,330,345,390,570};
  long long t=ep,d; struct ztm tm; utc_t u; int i,a;
  if(!LOCALTIME(&t,&tm)) return -1;
  u.year=tm.f[5]+1900; u.month=tm.f[4]+1; u.day=tm.f[3];
  u.hour=tm.f[2]; u.minute=tm.f[1]; u.second=tm.f[0]; u.centisecond=0;
  d=utc_to_epoch(&u); if(d<0) return -1; d-=ep;
  if(d<-86400||d>86400) return -1;
  i=(int)d; if(i%60) return -1; i/=60;         /* offset minutes */
  if(!i&&(!tm.z||tm.z[0]=='U')) return -1;     /* UTC fallback */
  if(i%60){ int k; for(k=0;k<8&&i!=fr[k];k++); if(k==8) return -1; }
  else if(i<-660||i>780) return -1;            /* off camera table */
  a=i<0?-i:i;
  return epoch_to_utc(ep,0,&u)||
    nikon_time_encode(&u,0,i<0?-(a/60):a/60,a%60,out)?-1:0;
}
static void after_id(void){
  unsigned ep;
  if(!now_epoch(&ep)&&!tz_frame(ep,g_txd)){
    int i; g_txd[10]=g_txd[11]=0;
    for(i=0;i<32;i++) g_req[i]=g_req6[i];
    g_step=8; send_op(2,10); return;
  }
  maybe_loc();
}
static void got_id(void){
  char id[20]; int i,n=0;
  for(i=0;i<20;i++) id[i]=0;  /* zero first: a junk tail in the 20B
    * compare made every later service WRONG CAM */
  for(i=0;i<19;i++){ int c=g_fr[36+i/4]>>((i&3)*8)&255;
    if(!c) break; if(c>32&&c<127) id[n++]=c; }
  id[n]=0;
  if(!n||g_fr[12]){ g_id_ok=2; after_id(); return; } /* unreadable: proceed, flag */
  if(!g_serial[0]){
    for(i=0;i<20;i++) g_serial[i]=id[i];
    put_file("/data/z6cam.id",g_serial,20); g_id_ok=1; after_id(); return; }
  for(i=0;i<20;i++) if(g_serial[i]!=id[i]){
    g_outcome=3; do_disconn(); return; }
  g_id_ok=1; after_id();
}
static void send_rem(void){
  /* REMOTE trigger frame, command 1, exactly: year 2100 LE,
   * 12-31, hour=cmd 1, 59:59, DST/tz tail 0. Fixed bytes, no
   * encoder, no clock. Bytes 10-11 zeroed so the 3-word tty
   * transfer carries no stale auth bytes (stub writes n=10). */
  static const unsigned char fr[10]=
    {0x34,0x08,0x0c,0x1f,0x01,0x3b,0x3b,0x00,0x00,0x00};
  int i;
  for(i=0;i<10;i++) g_txd[i]=fr[i];
  g_txd[10]=g_txd[11]=0;
  for(i=0;i<32;i++) g_req[i]=g_req6[i];   /* 2006 entry verbatim */
  g_step=5; send_op(2,10);
}
static char g_snm[8];
static const char*sn(void){
  static const char*base[10]={"G1","H1","H2","I3","I4","L?","IDLE","LOC","TIME","ID"};
  if(g_step!=5) return base[g_step];
  SNPRINTF(g_snm,sizeof g_snm,"L%d",g_nrem+1); return g_snm;
}
static void auth_poll(unsigned s){
  int wcb=(int)g_fr[5]!=g_w0, rx=(int)g_fr[8]!=g_rx0, k;
  if(s==6){ SNPRINTF(g_vbuf,sizeof g_vbuf,"camera dropped");
    round_done(2); return; }
  if(s!=5){ /* v6: was unbounded. g_t counts polls in this
     * step (~1.5s each here; step 6 idle may already be large,
     * but s!=5 there means the link is already gone). cmd3 is
     * honoured by the stub from states 4/5; ph5 then ends the
     * round on 6/0/3 or its own 15-poll cap restores cleanly. */
    if(g_t>=15){ SNPRINTF(g_vbuf,sizeof g_vbuf,"BT state TMO");
      g_outcome=2; do_disconn(); return; }
    poll_in(2); return; }
  if(g_ackw){
    if((int)g_fr[3]!=g_seq){
      if(g_t>=10){ SNPRINTF(g_vbuf,sizeof g_vbuf,"TMO ACK@%s",
          sn()); do_disconn(); return; }
      SNPRINTF(g_note,sizeof g_note,g_t>=2?"SYNC PHONE %s %d":"WAIT %s %d",
        sn(),g_t);
      poll_in(1); return; }
    g_ackw=0; g_t=0; k=g_step==0?0:g_step<=2?1:2;
    if(g_step>=5) g_lastrc=(int)g_fr[4];
    else g_rc[k]=(int)g_fr[4];
    if((int)g_fr[4]&&g_step==9){ g_id_ok=2; after_id(); return; }
    if((int)g_fr[4]&&g_step==7){ hold_or_done(); return; }
    if((int)g_fr[4]&&g_step==8){ maybe_loc(); return; }
    if((int)g_fr[4]){ SNPRINTF(g_vbuf,sizeof g_vbuf,"FAIL@%s rc%d",
        sn(),(int)g_fr[4]); g_outcome=2; do_disconn(); return; }
  }
  SNPRINTF(g_note,sizeof g_note,"AUTH %s %d",sn(),g_t);
  if(g_step==0){                          /* CCCD: silent-failure API */
    if(wcb){ g_ws[0]=g_fr[7];
      if(g_ws[0]) auth_fail("FAIL@G1 st%d",g_ws[0]); else send_s1();
      return; }
    if(g_t>=6){ auth_fail("TMO@G1 cccd?",0); return; }
  } else if(g_step==1||g_step==3){        /* write; rx may beat wcb */
    k=g_step==1?1:2;
    if(rx){ if(wcb) g_ws[k]=g_fr[7];
      if(g_step==1) got_s2(); else got_s4(); return; }
    if(wcb){ g_ws[k]=g_fr[7];
      if(g_ws[k]){ SNPRINTF(g_vbuf,sizeof g_vbuf,"FAIL@%s st%d",
          sn(),g_ws[k]); g_outcome=2; do_disconn(); return; }
      g_step++; g_t=0; poll_in(2); return; }
    if(g_t>=6){ SNPRINTF(g_vbuf,sizeof g_vbuf,"TMO@%s enc?",
        sn()); g_outcome=2; do_disconn(); return; }
  } else if(g_step==5){                   /* one 2006 write in flight */
    SNPRINTF(g_note,sizeof g_note,"SENDING shot %d %d",g_nrem+1,g_t);
    if(wcb){
      g_lastst=g_fr[7]; g_nrem++;
      if(!g_lastst)g_st0++; else if(g_lastst==1)g_st1++; else g_stx++;
      SNPRINTF(g_last,sizeof g_last,"shot sent st%d",g_lastst);
      if(g_want_disc){ g_want_disc=0; g_fg=0; g_outcome=1;
        do_disconn(); return; }
      wait_stamp(); g_step=6; g_t=0; g_note[0]=0; poll_in(1); return; }
    if(g_t>=14){ SNPRINTF(g_vbuf,sizeof g_vbuf,"shot timeout");
      g_outcome=2; do_disconn(); return; }
    poll_in(1); return;
  } else if(g_step==6){                   /* CONNECTED idle: hold,
    * poll for drop, buttons act, 5 min idle auto-off */
    if(g_want_disc||!g_want_svc){ g_want_disc=0; g_fg=0; g_outcome=1;
      do_disconn(); return; }
    if(g_want_shot){ g_want_shot=0; send_rem(); return; }
    if(g_have7&&fix_pushable()&&mono_sec()-g_last_push>=60){
      send_loc(); return; }
    if(!idle_left()){ g_fg=0; g_outcome=1;
      SNPRINTF(g_last,sizeof g_last,"idle, disconnected");
      do_disconn(); return; }
    g_note[0]=0; poll_in(1); return;
  } else if(g_step==7){                   /* 2007 one write */
    if(wcb){
      if(!g_fr[7]){ g_fix_pushed=g_fix_id; g_pushes++;
        g_last_push=mono_sec();
        SNPRINTF(g_last,sizeof g_last,"location sent"); }
      else SNPRINTF(g_last,sizeof g_last,"loc refused st%u",g_fr[7]);
      hold_or_done(); return; }
    if(g_t>=14){ hold_or_done(); return; }
    poll_in(1); return;
  } else if(g_step==8){                   /* normal time, once */
    if(wcb||g_t>=10){ maybe_loc(); return; }
    poll_in(1); return;
  } else if(g_step==9){                   /* 200b read */
    if(rx){ got_id(); return; }
    if(g_t>=8){ g_id_ok=2; after_id(); return; }
    poll_in(1); return;
  } else {                                /* wait indicate */
    if(rx){ if(g_step==2) got_s2(); else got_s4(); return; }
    if(g_t>=8){ SNPRINTF(g_vbuf,sizeof g_vbuf,
        g_step==2?"TMO@H2 Y?":"TMO@I4"); g_outcome=2; do_disconn(); return; }
  }
  poll_in(2);
}
static void on_poll(void){
  unsigned s=g_m[2],f=g_m[5];
  if(g_ph==20){ /* hooks in, waiting first queue wakeup */
    if(!g_want_svc){ restore(); return; }
    if(g_m[3]){ g_hooked=1; g_run=0; g_note[0]=0; fuse_set('0');
      SNPRINTF(g_last,sizeof g_last,"service ready"); g_next=0; render(); return; }
    SNPRINTF(g_note,sizeof g_note,g_t>=6?"SYNC PHONE ONCE":"starting BT...");
    poll_in(2); return;
  }
  if(g_ph==21){ /* cmd7 reset landed? then scan */
    if(s==0&&g_m[1]==5){ g_ph=0; g_t=0; g_cmdv=1; go(10); return; }
    if(g_t>=15){ SNPRINTF(g_vbuf,sizeof g_vbuf,"BT reset timeout");
      round_done(2); return; }
    poll_in(1); return;
  }
  if(g_ph==7){ auth_poll(s); return; }
  if(g_ph==0){
    if(s==1){ g_ph=1; g_t=0; g_lat=-1; poll_in(2); return; }
    if(s==8){ stuck_read(1); return; }
    if(g_t>=20){ SNPRINTF(g_vbuf,sizeof g_vbuf,"scan not starting");
      round_done(2); return; }
    SNPRINTF(g_note,sizeof g_note,"starting scan");
    poll_in(2); return;
  }
  if(g_ph==1){ /* 10s passive scan, early stop 2 polls after DE00 */
    if(s!=1){ stuck_read(1); return; }
    if(f&&g_lat<0) g_lat=g_t;
    if(g_t>=10||(g_lat>=0&&g_t-g_lat>=2)){
      g_hit=f?1:0; g_ph=2; g_t=0; g_t4=-1; g_cmdv=2; go(10); return; }
    SNPRINTF(g_note,sizeof g_note,"scanning %d/10",g_t);
    poll_in(2); return;
  }
  if(g_ph==2){
    if(s==3){ round_done(0); return; }
    if(s==10){ SNPRINTF(g_vbuf,sizeof g_vbuf,"connect failed");
      round_done(2); return; }
    if(s==8||s==9){ stuck_read(1); return; }
    if(s==6){ SNPRINTF(g_vbuf,sizeof g_vbuf,"camera dropped");
      round_done(2); return; }
    if(s==5){ g_tconn=g_t; g_ph=4; g_t=0; g_lastcb=g_m[28];
      g_quiet=0; poll_in(2); return; }
    if(s==4){
      if(g_t4<0)g_t4=g_t;
      if(g_t-g_t4>=15){ g_outcome=2;
        SNPRINTF(g_vbuf,sizeof g_vbuf,"connect timeout");
        do_disconn(); return; }
    } else if(g_t>=30){ stuck_read(1); return; }
    SNPRINTF(g_note,sizeof g_note,s==4?"connecting...":"stopping scan");
    poll_in(2); return;
  }
  if(g_ph==4){
    if(s==6){ SNPRINTF(g_vbuf,sizeof g_vbuf,"camera dropped");
      round_done(2); return; }
    if((int)g_m[28]!=g_lastcb){ g_lastcb=g_m[28]; g_quiet=0; }
    else g_quiet++;
    if(((g_m[35]&1)&&(int)g_m[20])||(g_m[28]&&g_quiet>=4)||g_t>=20){
      g_tdisc=g_t;
      if(g_m[29]&&!(int)g_m[20]){ g_ph=6; g_reg=1; g_i=0; go(13); }
      else { g_outcome=2; SNPRINTF(g_vbuf,sizeof g_vbuf,"discovery failed");
        do_disconn(); }
      return; }
    SNPRINTF(g_note,sizeof g_note,"discovering...");
    poll_in(2); return;
  }
  /* ph5 wait disconnect */
  if(s==6||s==0||s==3){ round_done(g_outcome); return; }
  if(g_t>=15){ stuck_read(2); return; }
  SNPRINTF(g_note,sizeof g_note,"disconnecting");
  poll_in(2);
}
static void on_reply(int timeout){
  char line[56]; unsigned v,w; int i;
  if(timeout){
    if(g_st==9&&(g_t<200||(connected()&&g_t<2000))){ g_t+=5; poll_in(2); return; } /* tty hiccup: keep polling, clock runs */
    finish('x',g_st>=6?"TIMEOUT reboot":"TIMEOUT");
    return;
  }
  switch(g_st){
  case 1:
    if(parse_w(HOOK,&v)||parse_w(0x20190f84u,&w)){
      finish('x',"A FAIL NO VAL"); return; }
    { unsigned p=9; parse_w(0x20190fbcu,&p);
      g_gapok=0;
      if(v!=ORIG||!w||p>1){ finish('x',"A HOOK MISMATCH"); return; } }
    go(2); return;
  case 2:
    for(i=0;i<8;i++) if(parse_w(CODEA+i*4,&w)){
        finish('x',"A LAND NO VAL"); return; }
    g_i=0; phase('B'); if(g_run) go(3); return;
  case 3:
    { int n=CODE_N+INIT_N-g_i; if(n>16)n=16;
      if(count_of("-> 0x")<n){ finish('x',"B ACK SHORT"); return; }
      g_i+=n;
      SNPRINTF(g_note,sizeof g_note,"WAKE Z6 half-press\nsend %d/%d",g_i,CODE_N+INIT_N);
      render();
      if(g_i<CODE_N+INIT_N){ go(3); return; } }
    g_i=0; phase('C'); if(g_run) go(4); return;
  case 4:
    if(g_i<0){
      for(i=0;i<INIT_N;i++)
        if(parse_w(MBOX+i*4,&w)||w!=g_init[i]){
          SNPRINTF(line,sizeof line,"C INIT BAD w%d",i);
          finish('x',line); return; }
      go(5); return;
    }
    { int l=CODE_N*4-g_i; if(l>128)l=128;
      for(i=0;i<l/4;i++)
        if(parse_w(CODEA+g_i+i*4,&w)||w!=g_code[g_i/4+i]){
          SNPRINTF(line,sizeof line,"C CODE BAD +%x",g_i+i*4);
          finish('x',line); return; }
      g_i+=l;
      if(g_i>=CODE_N*4) g_i=-1;
      go(4); return; }
  case 5:
    if(find_from("-> 0x3939c0de",0)<0){ finish('x',"C MAGIC FAIL"); return; }
    phase('D'); if(g_run) go(6); return;
  case 6: go(7); return;
  case 7:
    if(parse_w(HOOK,&v)||v!=0x003a0081u){
      finish('x',"D HOOK BAD - reboot"); return; }
    g_ph=20; g_t=0; if(!g_run)return;
    btmsg_kick(0); USLEEP(300000); btmsg_kick(1); /* inquiry + cancel */
    SNPRINTF(g_note,sizeof g_note,"starting BT...");
    poll_in(2); return;
  case 9:
    for(i=0;i<40;i++) if(parse_w(MBOX+i*4,&g_m[i])){
      g_t++; poll_in(2); return; }
    if(g_frd) for(i=0;i<42;i++) parse_w(g_m[17]+3072+i*4,&g_fr[i]);
    g_t++; on_poll(); return;
  case 14: go(15); return;
  case 15:
    poll_in(1); return;   /* NO sim kick: stub timer must drive ops */
  case 10:
    if(g_end){ g_end=0; go(11); return; }
    poll_in(2); return;
  case 11: go(12); return;
  case 12:
    if(parse_w(HOOK,&v)||v!=ORIG){
      finish('x',"K NOT RESTORED"); return; }
    g_hooked=0; g_closing=0; g_run=0; g_svc=0; g_fg=0; g_gps_want=0;
    g_note[0]=0;
    if(g_rfd>=0)XCLOSE(g_rfd); if(g_wfd>=0)XCLOSE(g_wfd);
    g_rfd=g_wfd=-1;
    if(g_wl_held){ g_wl_held=0; PM_WL_RELAX(g_wl); }
    SNPRINTF(g_last,sizeof g_last,"service off");
#ifdef Z6_SIM
    { static int offs; if(++offs>=2){ put_file("/data/z6sim.done","done",4); PF("[Z6-SIM] DONE-ALL sh%d pu%d\n",g_nrem,g_pushes); } }
#endif
    render(); return;
  case 13:
    { int l=reg_len()-g_i; unsigned char*d=g_reg==0?g_z6:g_ent;
      if(l>128)l=128;
      for(i=0;i<l/4;i++){
        if(parse_w(reg_addr()+g_i+i*4,&w)) w=0;
        d[g_i+i*4]=w; d[g_i+i*4+1]=w>>8;
        d[g_i+i*4+2]=w>>16; d[g_i+i*4+3]=w>>24; }
      g_i+=l;
      if(g_i<reg_len()){ go(13); return; }
      if(g_ph==6){ auth_begin(); return; }
      }
    return;
  }
}
/* ---- tty start ----
 * The boot banner/prompt residue appears exactly once per boot and
 * the first drain eats it, so requiring it would let the service
 * start only on a fresh boot nobody had drained. The peer on this
 * exact device and firmware is the sensor NSH (unconditional
 * nsh_main, prompt loop, no login); a single empty line is a no-op
 * there. So, in order, with fuse 'A' already on disk: (1) drain and
 * wait ~1.5 s for anything already coming; (2) btmsg inquiry+cancel
 * to wake the sensor/BT side, wait ~1.5 s more; (3) only then ONE
 * empty line, at most twice, and NO mw of any kind until the
 * literal NSH prompt "sensor>" is seen. If the rpmsg endpoint were
 * dead the 1B write can block ~15 s, but this runs on the manager
 * thread, not UI, the wakelock is held, and a crash still leaves
 * LOCKED PROBE A for a manual clear. Clean silence = fuse back to
 * '0', fds closed, retryable. */
static int g_probe_how;
static int wait_prompt(int ticks){
  int i;
  for(i=0;i<ticks;i++){
    drain(); if(count_of("sensor>")) return 1;
    USLEEP(250000);
  }
  drain(); return count_of("sensor>")>0;
}
static int tty_probe(void){
  int k;
  g_rn=0; g_rx[0]=0; drain();
  if(count_of("sensor>")){ g_probe_how=1; return 1; }
  SNPRINTF(g_note,sizeof g_note,"waking sensor..."); render();
  if(wait_prompt(6)){ g_probe_how=2; return 1; }
  btmsg_kick(0); USLEEP(300000); btmsg_kick(1);
  if(wait_prompt(6)){ g_probe_how=3; return 1; }
  for(k=0;k<2;k++){
    SNPRINTF(g_note,sizeof g_note,"sensor quiet, ping %d",k+1); render();
    if(XWRITE(g_wfd,"\n",1)!=1) return -1;
    if(wait_prompt(16)){ g_probe_how=4+k; return 1; }
  }
  return 0;
}
static void a_fail(const char*line){  /* pre-hook, clean, retryable */
  finish('0',line);
  SNPRINTF(g_note,sizeof g_note,"sync phone, SERVICE x2");
  render();
}
static void start_run(void){
  char line[48]; int n;
  { int i,e=load_mat();
    g_idx=-1; g_s2st=g_s4st=-9;
    for(i=0;i<3;i++) g_rc[i]=g_ws[i]=-9;
    g_lastst=g_lastrc=-9; g_want_shot=g_want_disc=g_end=0;
    g_bad=0; g_wait=0; g_ph=0; g_step=0; g_gapok=0; g_note[0]=0;
    g_probe_how=0;
    if(g_rfd>=0)XCLOSE(g_rfd); if(g_wfd>=0)XCLOSE(g_wfd);
    g_rfd=g_wfd=-1;
    if(e){ SNPRINTF(line,sizeof line,"MAT FAIL %d",e);
      a_fail(line); return; } }
  phase('A'); if(!g_run)return;
  *ERRNO_PTR()=0;
  g_rfd=XOPEN("/dev/ttySENSOR",0x41);
  if(g_rfd>=0) g_wfd=XOPEN("/dev/ttySENSOR",2);
  if(g_rfd<0||g_wfd<0){
    SNPRINTF(line,sizeof line,"A FAIL r=%d w=%d",g_rfd,g_wfd);
    a_fail(line); return; }
  n=tty_probe();
  if(n<=0){ a_fail(n<0?"SENSOR TX FAIL":"NO SENSOR REPLY"); return; }
  g_note[0]=0;
  go(1);
}
static void tick_run(void){
  if(!g_run)return;
  if(g_st==8){ if(--g_tmo<=0) go(9); return; }
  if(!g_wait)return;
  drain();
  if(count_of("sensor>")>=g_want){ g_wait=0; on_reply(0); return; }
  if(--g_tmo<=0){ g_wait=0; on_reply(1); }
}
static void gps_schedule(void){
  /* v6: no foreground early return. One schedule for fg and bg:
   * 120s session cap, 15/30/60 min failure backoff, 5 min after
   * a fix. fg_arm() zeroes g_gps_next, so an explicit connect /
   * reselect tap may preempt a backoff and get one full session
   * at once; the cap then sets a future g_gps_next and nothing
   * in the foreground path can restart it early. A session
   * already running at the tap keeps its original start. */
  unsigned now=mono_sec();
  if(g_gps_want){
    if(g_gps_got&&now-g_gps_got>=5){ g_gps_want=0; g_gps_fails=0;
      g_gps_next=now+300; }
    else if(now-g_gps_since>120){ g_gps_want=0; g_gps_fails++;
      g_gps_next=now+(g_gps_fails>=3?3600:g_gps_fails==2?1800:900);
      SNPRINTF(g_last,sizeof g_last,"no GPS fix"); }
  } else if(now>=g_gps_next){
    g_gps_want=1; g_gps_since=now; g_gps_got=0; g_ncand=0;
  }
}
static void start_round(void){
  g_idx=-1; g_cccdh=0; g_authok=0; g_hit=0; g_id_ok=0;
  g_outcome=2; g_vbuf[0]=0; g_rounds++; g_want_disc=0;
  g_run=1; g_ph=21; g_t=0; g_cmdv=7; go(10);
}
static void fg_arm(void){ /* stamp first: UI thread may call this */
  g_fg0=mono_sec(); g_gps_next=0; g_next=0; g_fg=1; }
static void fg_expire(unsigned now){
  /* 240s of not finding the camera (a scan round is ~15s + 10s
   * gap + slow-tick latency, so ~8 rounds: enough to wake the camera and half-press,
   * nowhere near hours). Only between rounds: a round in flight
   * (scan/connect/auth/connected hold) is never cut, so a camera
   * found at the deadline still connects and holds normally;
   * overshoot is at most that one round. Connected idle keeps
   * its own 5 min cap. Back to the background rhythm: next
   * background round no sooner than 60s. */
  if(g_fg&&!g_run&&now-g_fg0>=240){ g_fg=0; g_next=now+60; render(); }
}
static void *bg_thread(void*a){
  (void)a;
  for(;;){
    if(g_want_svc&&!g_svc){
      if(!g_wl_init){ PM_WL_INIT(g_wl,"z6cam",0,0); g_wl_init=1; }
      if(!g_wl_held){ PM_WL_STAY(g_wl); g_wl_held=1; }
      g_svc=1; g_svc0=mono_sec(); g_err[0]=0; g_fails=0;
      g_gps_next=0; g_next=0;
      { int q; for(q=0;q<20;q++) g_serial[q]=0;
        get_file("/data/z6cam.id",g_serial,20); g_serial[19]=0; }
#ifdef Z6_SIM
      { unsigned ep; if(!now_epoch(&ep)){ g_fix_lat=39908700;
        g_fix_lon=116397400; g_fix_use=9; g_fix_ep=ep;
        g_fix_mono=mono_sec(); g_fix_id++; g_fix_ok=1; } }
#endif
      g_run=1; start_run();
    }
    if(g_svc){
      unsigned now=mono_sec();
      if(now-g_svc0>=21600) g_want_svc=0;      /* 6h hard cap */
      if(g_want_resel){ int q; g_want_resel=0;
        for(q=0;q<20;q++) g_serial[q]=0;
        put_file("/data/z6cam.id",g_serial,20);
        SNPRINTF(g_last,sizeof g_last,"reselect: other Nikons off");
        if(!connected()) fg_arm(); }
      fg_expire(now);
      gps_schedule(); gps_process();
      if(!g_run&&g_hooked){
        if(!g_want_svc) restore();
        else if(now>=g_next&&(g_fg||fix_pushable())) start_round();
      }
      if(g_run) tick_run();
    }
    /* v6: service fully off (manual, 6h cap, or a clean/fatal
     * finish: all leave g_svc=g_want_svc=0) = thread exits
     * instead of waking every 500ms until reboot. Restart race:
     * if the user starts again between this check and g_thr=0,
     * the 500ms UI timer sees want && !g_thr on its next tick
     * and recreates the thread; if want is already 1 here, this
     * thread simply stays and starts the new service itself. */
    if(!g_svc&&!g_want_svc) break;
    USLEEP(500000);
  }
  g_thr=0; return 0;
}
static void btn_cb(void*evt){ (void)evt;
  g_arm_off=0;                    /* any other button cancels */
  if(connected()){ if(g_step==6) g_want_shot=1; }
  else if(g_fg) g_fg=0;
  else if(g_svc) fg_arm();
  g_dirty=1;
}
static void btn2_cb(void*evt){ (void)evt; int p=pend();
  if(p>1) return;   /* pending died under this tap: swallow it */
  if(g_svc||g_want_svc){          /* stop: two taps within 4s */
    g_arm_off=p==1?0:g_tick+8; if(p==1) g_want_svc=0; }
  else { g_arm_off=0;             /* start: two-step */
    if(!g_arm) g_arm=1; else { g_arm=0; g_want_svc=1; } }
  g_dirty=1;
}
static void btn3_cb(void*evt){ (void)evt; int p=pend();
  if(p>1) return;
  if(connected()){                /* disconnect: two taps in 4s */
    g_arm_off=p==-1?0:-(g_tick+8); if(p==-1) g_want_disc=1; }
  else { g_arm_off=0; if(g_svc) g_want_resel=1; }
  g_dirty=1;
}
#ifdef Z6_SIM
static NI void simlog(int n){
  PF("[Z6-SIM] DT%d c%d d%d w%d s%d p%d\n",n,connected(),
     g_want_disc,g_want_svc,g_svc,pend()); }
#endif
static void timer_cb(void*t){
  (void)t; g_tick++; pend(); /* 4s timeout / state change: auto-cancel */
  if(!g_added){ if(g_tick>=4){ g_added=1; LAUNCHER_ADD(P44_ID); }
    return; }
  if(g_want_svc&&!g_thr){
    /* attr bytes prio/policy/inherit/detach (
     * layout from the firmware): detach 0 -> 1 (NuttX
     * PTHREAD_CREATE_DETACHED) so an exited manager's stack/TCB
     * are reclaimed without a join nobody can do. A failed
     * create clears g_thr so the next tick retries instead of
     * wedging the service for the boot. */
    static unsigned attr[3]={0x01010164,0,8192}; static unsigned th;
    g_thr=1; if(PTHREAD_CREATE(&th,attr,(void*)bg_thread,0)) g_thr=0;
  }
  if(g_want_svc&&!g_uvt_on&&LOOP_PTR){
    static int uvi;
    if(!uvi){ AUV_TINIT(LOOP_PTR,g_uvt); uvi=1; }
    g_uvt_on=1; AUV_TSTART(g_uvt,(void*)uv_gps_cb,1000,1000);
  }
#ifdef Z6_SIM
  { static int nav,hold,re,rew;
    nav++;
    if(nav==2){ NAVIGATE_APP("com.xiaomi.miwear.z6cam"); return; }
    if(nav==6||nav==16) btn2_cb(0);         /* SERVICE, hold confirm screen, confirm */
    /* bg round pushes synthetic fix first; then connect+shoot */
    if(g_pushes>=1&&!g_fg&&!g_run&&g_nrem<2&&(nav%30)==0) btn_cb(0);
    /* sim script: shoot 2, ONE disc tap (+2s DT1 still conn), 2nd (DT2);
     * round over, ONE svc tap (+2s DT3 still on), 2nd (DT4);
     * same boot 2nd service, off with two taps */
    if(!re){
      if(connected()&&g_step==6){ if(++hold>=8){ hold=0;
        if(g_nrem<2) btn_cb(0); else { re=1; btn3_cb(0); } } }
      else if(!connected()) hold=0;
    } else if(re==1&&++rew>=4){ rew=0; re=2;
      simlog(1); btn3_cb(0); simlog(2); }
    else if(re==2&&!g_run&&g_svc){ re=3; btn2_cb(0); }
    else if(re==3&&++rew>=4){ rew=0; re=4;
      simlog(3); btn2_cb(0); simlog(4); }
    else if(re==4&&!g_svc&&!g_want_svc&&!g_hooked){
      if(++rew>=6){ rew=0; re=5; btn2_cb(0); btn2_cb(0); } }
    else if(re==5&&g_svc&&g_hooked&&!g_run){
      if(++rew>=6){ re=6; btn2_cb(0); btn2_cb(0); } }
  }
#endif
  if(g_label&&(g_dirty||(g_tick&3)==0)){ g_dirty=0; ui_render(); }
}
static void load_state(void){
  char v[8]; int n,i;
  g_loaded=1;
  n=get_file(FUSE_P,v,8);
  g_fuse=(n==8)?v[0]:'!';
  n=get_file(TXT_P,g_res,TXT_LEN);
  if(n<0)n=0;
  while(n>0&&(g_res[n-1]==' '||g_res[n-1]==0||g_res[n-1]=='\n'))n--;
  for(i=0;i<n;i++) if(!g_res[i])g_res[i]='?';
  g_reslen=n<TXT_LEN?n:TXT_LEN-1;
  g_res[g_reslen]=0;
}
/* Leaving the page cancels a foreground SEARCH. Known
 * signals only: the framework exit path sends lifecycle a=8 and
 * calls on_destroy before deleting the root (destroy may be
 * deferred, hence both).
 * No screen-off event is known in this framework, so none is
 * guessed: screen-off is bounded by fg_expire (240s) + the GPS
 * cap instead. A connected hold is deliberately NOT cleared:
 * it has its own 5 min idle cap, and clearing g_fg would make
 * the next location push drop a link the user just made. A
 * round in flight finishes as a background round (push, then
 * disconnect) and no foreground round follows it. */
static int on_destroy(void*p){int i;(void)p;if(!connected())g_fg=0;g_label=0;g_btn=0;g_btn_label=0;g_btn2=0;g_btn2_label=0;g_btn3=0;g_btn3_label=0;for(i=0;i<19;i++)g_u[i]=0;return 0;}
static int on_lifecycle(void*p,int a,int b){(void)p;(void)b;if(a==8&&!connected())g_fg=0;return 0;}
static const char*app_name(void){return "Z6CAM";}
static int on_create(void*page,void*root){
  /* UI coordinates, table form (resource slot is tight).
   * boxes: idx,x,y,w,h,r,palette;  labels: idx,x,y,w,font,palette */
  static const unsigned pal[6]={C_CARD,C_DIM,C_SUB,C_INK,0xffffb020u,0xff3a3e46u};
  static const short bx[6][7]={{1,198,14,122,34,17,0},{2,213,27,9,9,5,1},
    {5,84,158,168,168,84,5},{6,91,165,154,154,77,-1},
    {11,136,70,64,64,32,-2},{14,16,198,304,160,26,0}};
  static const short lb[9][6]={{3,224,21,92,5,2},{4,8,110,320,6,2},
    {7,8,338,320,7,2},{12,136,82,64,0,4},{13,8,148,320,0,3},
    {15,16,222,304,6,2},{16,16,250,304,1,4},{17,16,300,304,5,3},
    {18,16,328,304,8,2}};
  int i;
  (void)page;
  if(!g_loaded)load_state();
  g_arm=g_arm_off=0;   /* leaving/reopening cancels confirms */
  ui_fonts();
  ui_txt(ui_lab(root,20,18,44,3,C_INK,0),"Z6");
  ui_txt(ui_lab(root,62,23,90,5,C_SUB,0),S(REMOTE));
  for(i=0;i<6;i++) g_u[bx[i][0]]=ui_box(root,bx[i][1],bx[i][2],bx[i][3],
    bx[i][4],bx[i][5],bx[i][6]<0?(bx[i][6]==-1?0xff000000u:0xff211a0du)
    :pal[bx[i][6]]);
  g_label=ui_lab(root,8,62,320,0,C_INK,1);       /* status headline */
  for(i=0;i<9;i++) g_u[lb[i][0]]=ui_lab(root,lb[i][1],lb[i][2],lb[i][3],
    lb[i][4],pal[lb[i][5]],1);
  ui_txt(g_u[12],"!"); ui_txt(g_u[13],S(CHECKCAM));
  ui_txt(g_u[15],S(MENUSHOW)); ui_txt(g_u[16],"REMOTE  ON");
  ui_txt(g_u[17],S(WAITOFF)); ui_txt(g_u[18],S(CLOCK));
  g_btn=ui_btn(root,98,172,140,140,70,(void*)btn_cb);
  if(g_btn) g_btn_label=ui_lab(g_btn,0,52,140,2,C_INK,1);
  g_btn2=ui_btn(root,16,376,146,84,26,(void*)btn2_cb);
  if(g_btn2){
    g_u[8]=ui_box(g_btn2,15,24,9,9,5,0xff2ecc71u);
    g_btn2_label=ui_lab(g_btn2,0,14,146,4,C_INK,1);
    g_u[9]=ui_lab(g_btn2,0,48,146,8,C_SUB,1);
  }
  g_btn3=ui_btn(root,174,376,146,84,26,(void*)btn3_cb);
  if(g_btn3){
    g_btn3_label=ui_lab(g_btn3,0,14,146,4,C_INK,1);
    g_u[10]=ui_lab(g_btn3,0,48,146,8,C_SUB,1);
  }
  ui_render();
  return 0;
}
static unsigned int g_page[0x70/4]={
  0x3c1c07cc,0,0,0,(unsigned int)"z6cam",(P44_ID<<16),0,0,
  0,0x4,0x3c1c083c,0,(unsigned int)on_lifecycle,0,0,0,
  0,0,(unsigned int)on_create,0,0,0,0,0,(unsigned int)on_destroy,0,0,0};
static unsigned int g_app[0x2c/4]={
  0,0,(unsigned int)"com.xiaomi.miwear.z6cam",
  (unsigned int)"S:/system/image/launcher/camera.rle",
  P44_ID,(unsigned int)app_name,0,0,0,0,0};
int module_initialize(void*exports){
  (void)exports;
  { void*pages[1]; pages[0]=g_page; APP_REGISTER(g_app,pages,1); }
  TIMER_CREATE((void*)timer_cb,500,0);
  return 0;
}
int module_uninitialize(void*a){(void)a;return 0;}
#define PB_SIZE  ((int (*)(unsigned int*,const void*,const void*))0x0c74c59d)
#define MALLOC   ((void *(*)(unsigned int))0x0c3058dd)
#define FREE     ((void (*)(void*))0x0c305899)
#define OSTREAM  ((void (*)(void*,void*,unsigned int))0x0c74bdf5)
#define PB_ENC   ((int (*)(void*,const void*,const void*))0x0c74c51d)
#define SEND     ((int (*)(int,int,const void*,unsigned int,void*,void*))0x0c6f339d)
static void btmsg_kick(int sub){
  static unsigned char msg[0x88]; unsigned char stream[0x14];
  unsigned int size=0; int i,r;
  for(i=0;i<0x88;i++)msg[i]=0;
  *(unsigned*)msg=0x000b0009; msg[4]=1; msg[5]=sub; msg[10]=1;
  PB_SIZE(&size,(const void*)0x3c18a5b4,msg); if(size<0x800)size=0x800;
  { void*buf=MALLOC(size); if(!buf)return;
    OSTREAM(stream,buf,size); r=PB_ENC(stream,(const void*)0x3c18a5b4,msg);
    if(r) SEND(0,11,buf,*(unsigned int*)(stream+0xc),0,0);
    FREE(buf); }
}
