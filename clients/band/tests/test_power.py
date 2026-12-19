#!/usr/bin/env python3
"""v6 power host tests: real gps_schedule/fg_arm/fg_expire,
stub_idle/round_done, auth_poll, bg_thread and page-exit callbacks
extracted from z6cam.c, hardware/tty/UI mocked. Stub-side timer
speed (cmd5 -> 2s) is covered in test_host.py against real stub.c.
Host tests prove logic only: not real Bluetooth/GNSS/pthread
behaviour on the band."""
import os,subprocess
H=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),'src')
s=open(os.path.join(H,'z6cam.c')).read()
def grab(a,b): return s[s.index(a):s.index(b)]
def run(name,code):
    open(f'/tmp/{name}.c','w').write(code)
    subprocess.run(['gcc','-w','-o',f'/tmp/{name}',f'/tmp/{name}.c'],check=True)
    subprocess.run([f'/tmp/{name}'],check=True)

# ---- 1+2: foreground expiry and GPS cap/backoff ----
gps=grab('static void gps_schedule','static void start_round')
fg=grab('static void fg_arm','static void *bg_thread')
run('z6pwr1',r'''
#include <stdio.h>
#include <string.h>
#include <assert.h>
#define SNPRINTF snprintf
static unsigned NOW=10000;
static unsigned mono_sec(void){return NOW;}
static int renders; static void render(void){renders++;}
static volatile int g_fg; static int g_run,g_ncand,g_gps_fails;
static volatile int g_gps_want;
static unsigned g_fg0,g_next,g_gps_since,g_gps_next,g_gps_got;
static char g_last[40];
'''+gps+fg+r'''
int main(void){
  /* tap preempts a long backoff, stamps the deadline */
  g_gps_next=NOW+3600; g_next=NOW+300; fg_arm();
  assert(g_fg&&g_fg0==NOW&&!g_gps_next&&!g_next);
  gps_schedule(); assert(g_gps_want&&g_gps_since==NOW);
  /* 120s cap applies in the foreground too */
  NOW+=120; gps_schedule(); assert(g_gps_want);
  NOW+=1; gps_schedule();
  assert(!g_gps_want&&g_gps_fails==1&&g_gps_next==NOW+900&&g_fg);
  /* foreground cannot restart it early, however often we tick */
  { unsigned t; for(t=0;t<900;t++){ NOW++; gps_schedule();
      if(t<899) assert(!g_gps_want); } }
  assert(g_gps_want);                       /* backoff over: session 2 */
  NOW+=121; gps_schedule();
  assert(!g_gps_want&&g_gps_fails==2&&g_gps_next==NOW+1800);
  NOW=g_gps_next; gps_schedule(); assert(g_gps_want);
  NOW+=121; gps_schedule();
  assert(!g_gps_want&&g_gps_fails==3&&g_gps_next==NOW+3600);
  /* a fix ends the session in 5s, next in 5 min, fails reset */
  NOW=g_gps_next; gps_schedule(); assert(g_gps_want);
  g_gps_got=NOW+20; NOW+=24; gps_schedule(); assert(g_gps_want);
  NOW+=1; gps_schedule();
  assert(!g_gps_want&&!g_gps_fails&&g_gps_next==NOW+300);
  /* session already running at the tap keeps its original start */
  NOW=g_gps_next; gps_schedule(); assert(g_gps_want);
  { unsigned since=g_gps_since; NOW+=100; fg_arm(); gps_schedule();
    assert(g_gps_since==since&&g_gps_want);
    NOW=since+121; gps_schedule(); assert(!g_gps_want); }
  /* 3h foreground hold, no fix: GNSS on-time is minutes, not 3h */
  g_gps_fails=0; g_gps_want=0; fg_arm(); g_run=1;
  { int on=0,i; for(i=0;i<10800;i++){ gps_schedule(); on+=g_gps_want; NOW++; }
    printf("fg 3h GNSS on %ds\n",on); assert(on>0&&on<700); }
  /* foreground search expiry: 240s, only between rounds */
  g_run=0; fg_arm(); NOW=g_fg0+239; fg_expire(NOW); assert(g_fg);
  NOW++; fg_expire(NOW); assert(!g_fg&&g_next==NOW+60);
  fg_arm(); g_run=1; NOW=g_fg0+5000; fg_expire(NOW);
  assert(g_fg);                             /* round in flight: never cut */
  g_run=0; fg_expire(NOW); assert(!g_fg&&g_next==NOW+60);
  fg_expire(NOW+9999); assert(g_next==NOW+60);  /* idempotent when off */
  /* re-tap after expiry gets a fresh full window */
  fg_arm(); NOW=g_fg0+239; fg_expire(NOW); assert(g_fg);
  puts("FG/GPS POWER PASS"); return 0;
}
''')

# ---- 4: cmd5 at round end ----
rd=grab('static void stub_idle','static void restore')
run('z6pwr2',r'''
#include <stdio.h>
#include <string.h>
#include <assert.h>
#define SNPRINTF snprintf
#define MBOX 0x201a0640u
static unsigned NOW=50000; static unsigned mono_sec(void){return NOW;}
static void render(void){}
static int g_run,g_wait,g_ph,g_step,g_want_shot,g_fails,g_st,g_txn,g_bad,g_wfd=4;
static volatile int g_fg,g_want_svc=1;
static unsigned g_next; static char g_last[40],g_note[96],g_vbuf[32];
static int nadd,nsend,nsleep,prompt,txfail; static unsigned lasta; static int lastv;
static void tx_add(unsigned a,unsigned v,int h,unsigned l){
  (void)h;(void)l; nadd++; lasta=a; lastv=v; }
static int tx_send(int w,int t){ (void)w;(void)t; nsend++;
  if(txfail) return -1; g_wait=1; return 0; }
static void drain(void){}
static int count_of(const char*x){ (void)x; return prompt; }
static int mock_usleep(unsigned u){ (void)u; nsleep++; return 0; }
#define USLEEP mock_usleep
'''+rd+r'''
static void rst(void){ nadd=nsend=nsleep=0; prompt=1; txfail=0; g_bad=0;
  g_wfd=4; g_want_svc=1; g_run=1; g_ph=7; g_vbuf[0]=0; }
int main(void){
  rst(); g_fg=1; round_done(0);            /* no camera, foreground */
  assert(nadd==1&&lasta==MBOX+4&&lastv==5&&nsend==1);
  assert(!g_wait&&!g_run&&g_fg&&g_next==NOW+10&&!nsleep);
  rst(); prompt=0; round_done(0);          /* prompt never comes: bounded */
  assert(nsleep==10&&!g_wait&&!g_run);
  rst(); txfail=1; g_fg=1; round_done(0);  /* write fails: not fatal */
  assert(nsend==1&&!g_wait&&g_fg&&g_next==NOW+10);
  rst(); g_want_svc=0; round_done(1);      /* going away: cmd0 next tick */
  assert(!nadd&&!nsend);
  rst(); g_wfd=-1; round_done(0); assert(!nadd);
  rst(); g_bad=100; round_done(0); assert(nadd==1&&!nsend&&!g_wait);
  rst(); g_fg=1; strcpy(g_vbuf,"x"); round_done(2);
  assert(!g_fg&&lastv==5&&g_next==NOW+120);
  rst(); round_done(3); assert(lastv==5&&g_next==NOW+300);
  puts("CMD5 ROUND-END PASS"); return 0;
}
''')

# ---- 6: auth_poll timeout ----
ap=grab('static void auth_poll','static void on_poll')
run('z6pwr3',r'''
#include <stdio.h>
#include <string.h>
#include <assert.h>
#define SNPRINTF snprintf
static unsigned g_fr[42]; static unsigned g_last_push;
static int g_w0,g_rx0,g_t,g_ackw,g_seq,g_step,g_lastrc,g_id_ok,g_outcome;
static int g_rc[3],g_ws[3],g_want_disc,g_want_shot,g_have7,g_nrem,g_lastst;
static int g_st0,g_st1,g_stx,g_fix_pushed,g_fix_id,g_pushes;
static volatile int g_fg,g_want_svc=1;
static char g_vbuf[32],g_note[96],g_last[40];
static int ndisc,nrd,npoll,nrem,idle=200,fixp;
static void round_done(int o){ (void)o; nrd++; }
static void do_disconn(void){ ndisc++; }
static void poll_in(int t){ (void)t; npoll++; }
static const char*sn(void){ return "H1"; }
static void auth_fail(const char*f,int a){ (void)f;(void)a; ndisc++; }
static void send_s1(void){} static void got_s2(void){}
static void got_s4(void){} static void got_id(void){} static void after_id(void){}
static void hold_or_done(void){} static void maybe_loc(void){}
static void send_rem(void){ nrem++; } static void send_loc(void){}
static void wait_stamp(void){}
static int idle_left(void){ return idle; }
static int fix_pushable(void){ return fixp; }
static unsigned mono_sec(void){ return 90000; }
'''+ap+r'''
static void rst(void){ ndisc=nrd=npoll=nrem=0; g_t=0; g_ackw=0; g_step=0;
  g_want_disc=g_want_shot=g_have7=fixp=0; g_want_svc=1; idle=200;
  memset(g_fr,0,sizeof g_fr); g_w0=g_rx0=0; g_vbuf[0]=0; }
int main(void){
  int st[]={0,1,2,3,4,7,8,9,10},i;
  for(i=0;i<9;i++){ rst(); g_t=14; auth_poll(st[i]);
    assert(!ndisc&&npoll==1);              /* not yet */
    g_t=15; auth_poll(st[i]);
    assert(ndisc==1&&g_outcome==2&&strstr(g_vbuf,"TMO")); }
  rst(); auth_poll(6); assert(nrd==1&&!ndisc);   /* dropped round */
  rst(); g_step=6; g_t=500; auth_poll(7);
  assert(ndisc==1);                        /* link gone mid-hold: at once */
  rst(); g_step=6; g_t=500; auth_poll(5);
  assert(!ndisc&&npoll==1);                /* connected hold untouched */
  g_want_shot=1; auth_poll(5); assert(nrem==1&&!ndisc);
  rst(); g_step=6; idle=0; auth_poll(5);
  assert(ndisc==1&&g_outcome==1);          /* 5 min idle cap */
  rst(); g_step=0; g_t=6; auth_poll(5); assert(ndisc==1); /* step caps kept */
  rst(); g_ackw=1; g_seq=3; g_t=10; auth_poll(5); assert(ndisc==1);
  puts("AUTH POLL TMO PASS"); return 0;
}
''')

# ---- 5: manager thread exits and can run again ----
bg=grab('static void *bg_thread','static void btn_cb')
run('z6pwr4',r'''
#include <stdio.h>
#include <string.h>
#include <assert.h>
#define SNPRINTF snprintf
static unsigned NOW=100000; static unsigned mono_sec(void){return NOW;}
static volatile int g_svc,g_want_svc,g_fg,g_want_resel,g_thr;
static int g_wl_init,g_wl_held,g_fails,g_run,g_hooked;
static unsigned g_wl[30],g_svc0,g_gps_next,g_next;
static char g_err[32],g_serial[20],g_last[40];
static int starts,restores,sleeps,off_at,off2,advance,fail_start,restart_once;
#define PM_WL_INIT(a,b,c,d) ((void)0)
#define PM_WL_STAY(a) ((void)0)
static int get_file(const char*p,char*d,int n){(void)p;(void)d;(void)n;return -1;}
static int put_file(const char*p,const char*d,int n){(void)p;(void)d;(void)n;return 0;}
static int connected(void){ return 0; }
static void fg_arm(void){ g_fg=1; }
static void fg_expire(unsigned n){ (void)n; }
static void gps_schedule(void){} static void gps_process(void){}
static int fix_pushable(void){ return 0; }
static void start_round(void){ g_run=1; }
static void tick_run(void){}
static void start_run(void){ starts++;
  if(fail_start){ g_svc=0; g_want_svc=0; g_run=0; return; } /* finish() */
  g_hooked=1; g_run=0; }
static void restore(void){ restores++;   /* case 12 completion, in one step */
  g_hooked=0; g_run=0; g_svc=0; g_fg=0;
  if(restart_once){ restart_once=0; g_want_svc=1; } }
static int mock_usleep(unsigned u){ (void)u; sleeps++; NOW+=advance;
  if(sleeps==off_at||sleeps==off2) g_want_svc=0;
  assert(sleeps<500); return 0; }        /* an uncapped poll would loop here forever */
#define USLEEP mock_usleep
'''+bg+r'''
int main(void){
  /* manual off: thread returns, g_thr cleared */
  g_want_svc=1; g_thr=1; off_at=3; bg_thread(0);
  assert(starts==1&&restores==1&&!g_thr&&!g_svc);
  /* start again (timer sets g_thr): a fresh thread really runs it */
  sleeps=0; g_want_svc=1; g_thr=1; off_at=2; bg_thread(0);
  assert(starts==2&&restores==2&&!g_thr);
  /* 6h cap: want drops by itself, restore, exit */
  sleeps=0; off_at=0; advance=3600; g_want_svc=1; g_thr=1; bg_thread(0);
  assert(starts==3&&restores==3&&!g_thr&&!g_want_svc);
  advance=0;
  /* start failure (finish): exits at once, no 500ms wakeups */
  sleeps=0; fail_start=1; g_want_svc=1; g_thr=1; bg_thread(0);
  assert(starts==4&&!g_thr&&!sleeps); fail_start=0;
  /* user restarts during closing: same thread stays and serves */
  sleeps=0; off_at=2; off2=5; restart_once=1;
  g_want_svc=1; g_thr=1; bg_thread(0);
  assert(starts==6&&restores==5&&!g_thr);
  /* created but want already withdrawn: exits immediately */
  sleeps=0; g_want_svc=0; g_thr=1; bg_thread(0);
  assert(!g_thr&&!sleeps&&starts==6);
  puts("THREAD EXIT/RESTART PASS"); return 0;
}
''')

# ---- 3: page exit ----
lc=grab('static int on_destroy','static const char*app_name')
run('z6pwr5',r'''
#include <stdio.h>
#include <assert.h>
static void *g_label,*g_btn,*g_btn_label,*g_btn2,*g_btn2_label;
static void *g_btn3,*g_btn3_label,*g_u[19];
static volatile int g_fg; static int conn;
static int connected(void){ return conn; }
'''+lc+r'''
int main(void){
  g_fg=1; conn=0; on_lifecycle(0,3,0); assert(g_fg);   /* unknown codes: no guess */
  on_lifecycle(0,8,0); assert(!g_fg);                  /* framework exit */
  g_fg=1; conn=1; on_lifecycle(0,8,0); assert(g_fg);   /* hold keeps 5min cap */
  on_destroy(0); assert(g_fg);
  conn=0; g_label=(void*)1; g_u[3]=(void*)1; on_destroy(0);
  assert(!g_fg&&!g_label&&!g_u[3]);
  puts("PAGE EXIT PASS"); return 0;
}
''')

# wiring that host extraction cannot execute
assert 'fg_expire(now);' in s and 'else if(g_svc) fg_arm();' in s
assert 'if(!connected()) fg_arm();' in s          # reselect
assert '0x01010164' in s                          # detached attr
assert 'if(PTHREAD_CREATE(&th,attr,(void*)bg_thread,0)) g_thr=0;' in s
assert 'if(g_want_svc&&!g_thr)' in s
assert s.count('g_fg=1')==1, s.count('g_fg=1')    # only fg_arm sets it
print("ALL POWER HOST PASS")
