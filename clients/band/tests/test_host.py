#!/usr/bin/env python3
"""Host tests: real gps_process/fix_pushable extracted from z6cam.c,
real nikon_geo, real stub dispatch reset/read (addresses mocked)."""
import os,re,subprocess,struct
H=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),'src')
s=open(os.path.join(H,'z6cam.c')).read()
def grab(a,b): return s[s.index(a):s.index(b,s.index(a))]
gps=grab('static int fix_age','static void uv_gps_cb')
code=r'''
#include <stdio.h>
#include <string.h>
#include <assert.h>
#include "nikon_geo.c"
static unsigned NOW=1000;
static unsigned mono_sec(void){return NOW;}
static int now_epoch(unsigned*o){*o=1797563816u+NOW;return 0;}
static void render(void){}
static volatile unsigned char g_gf[2][136];
static volatile int g_gseq,g_gps_skip;
static int g_gseen,g_fix_id,g_fix_pushed,g_fix_ok,g_fix_lat,g_fix_lon,g_fix_use;
static unsigned g_fix_ep,g_fix_mono,g_gps_got;
static unsigned long long g_prevts;
static int g_cand[3][4],g_ncand;
'''+gps+r'''
static void frame(unsigned long long ts,float la,float lo,int use,int cn0){
  unsigned char d[136]={0};
  memcpy(d,&ts,8); memcpy(d+0x10,&la,4); memcpy(d+0x14,&lo,4);
  memcpy(d+0x4c,&use,4); d[0x80]=cn0;
  gps_cb(0,0,d); gps_process();
}
int main(void){
  /* no fix: empty GGA, filtered 0, low use, cn0 0 */
  unsigned neg0=0x80000000; float nz; memcpy(&nz,&neg0,4);
  frame(1000000,nz,nz,0,0); frame(2000000,0,0,8,25);
  frame(3000000,39.9f,116.4f,3,25); frame(4000000,39.9f,116.4f,9,0);
  assert(!g_fix_ok && !fix_pushable());
  /* 2 good not enough, 3rd scattered rejected */
  frame(5000000,39.9087f,116.3974f,9,28);
  frame(6000000,39.9088f,116.3975f,9,30);
  assert(!g_fix_ok);
  frame(7000000,39.95f,116.45f,9,30); assert(!g_fix_ok);
  /* stable 3 */
  g_ncand=0;
  frame(8000000,39.9087f,116.3974f,9,28);
  frame(9000000,39.9088f,116.3975f,10,32);
  frame(10000000,39.9087f,116.3974f,9,29);
  assert(g_fix_ok && g_fix_use==10 && fix_pushable());
  printf("fix %d %d u%d\n",g_fix_lat,g_fix_lon,g_fix_use);
  assert(g_fix_lat>39908000&&g_fix_lat<39909000);
  /* old fix: >30min not pushable, timestamp unchanged */
  unsigned ep=g_fix_ep; NOW+=1801; assert(!fix_pushable()&&g_fix_ep==ep);
  NOW-=1801; g_fix_pushed=g_fix_id; assert(!fix_pushable());
  /* geo frame */
  geo_fix_t fx; fx.lat_microdeg=g_fix_lat; fx.lon_microdeg=g_fix_lon;
  fx.satellites=g_fix_use; fx.altitude_m=0;
  assert(!epoch_to_utc(g_fix_ep,0,&fx.utc));
  unsigned char out[41]; assert(!nikon_geo_encode(&fx,out));
  assert(out[0]==0x7f&&out[2]=='N'&&out[7]=='E'&&out[12]==10&&out[24]==1);
  /* time frames UTC vs local */
  utc_t u; unsigned char t[10];
  epoch_to_utc(1797563716LL,0,&u); /* check only the tail */
  assert(!nikon_time_encode(&u,0,8,0,t)); assert(t[7]==0&&t[8]==8&&t[9]==0);
  /* replayed ts ignored */
  int id=g_fix_id; frame(10000000,40.0f,117.0f,12,35); assert(g_fix_id==id);
  puts("GPS/GEO HOST PASS"); return 0;
}
'''
open('/tmp/z6host.c','w').write(code)
subprocess.run(['gcc','-I',H,'-o','/tmp/z6host','/tmp/z6host.c'],check=True)
subprocess.run(['/tmp/z6host'],check=True)

# stub: cmd7 reset keeps heap/timer/seq, DE00-only latch, read op, 41 cap
st=open(os.path.join(H,'stub.c')).read()
for a,b in [("0x060a5cf9u","mock_orig"),("0x060ae11du","mock_mgr"),("0x060ae2c9u","mock_get"),
 ("0x060ac7a9u","mock_ss"),("0x060ac3fdu","mock_stop"),("0x060ae4f9u","mock_get"),
 ("0x060ac889u","mock_conn"),("0x060ac4fdu","mock_dc"),("0x060ab949u","mock_disc"),
 ("0x0601b619u","mock_z"),("0x060ab9cdu","mock_wr"),("0x060aba15u","mock_cc"),
 ("0x060ab989u","mock_rd"),("0x06037be1u","mock_ti"),("0x06037d19u","mock_ts"),
 ("0x06037c13u","mock_tp")]:
    assert a in st,a; st=st.replace(a,b)
st=st.replace('__asm__ volatile("isb");','').replace('__attribute__((section(".text.hook"))) ','')
# relocate mailbox to host arrays
st=st.replace('#define M ((volatile unsigned*)0x201a0640u)','#define M gM')
st=st.replace('#define Z6 ((unsigned char*)0x201a06e0u)','#define Z6 gZ6')
st=re.sub(r'#define (SCAN_CB|SCAN_PAR|GATT_CB|ZERO16).*','',st)
st=st.replace('#define CONN_LIST (*(volatile unsigned*)0x20190e60u)','')
head=r'''
#include <stdio.h>
#include <string.h>
#include <assert.h>
#include <stdlib.h>
static volatile unsigned gM[40]; static unsigned char gZ6[48];
static unsigned char SCAN_CB_[16],SCAN_PAR_[16],GATT_CB_[36],ZERO16_[16];
#define SCAN_CB ((void*)SCAN_CB_)
#define SCAN_PAR ((void*)SCAN_PAR_)
#define GATT_CB ((void*)GATT_CB_)
#define ZERO16 ((const unsigned char*)ZERO16_)
static int nwr,nrd,lastn; static void *tmrcb;
static void mock_orig(void*h){(void)h;}
static void* mock_mgr(void){return (void*)1;}
static void* mock_get(void*a){(void)a;return (void*)1;}
static int mock_ss(void**h,void*a,void*b,void*c){(void)a;(void)b;(void)c;*h=(void*)7;return 0;}
static int mock_stop(void*h){(void)h;return 0;}
static int mock_conn(void**h,const unsigned char*a,void*c){(void)a;(void)c;*h=(void*)9;return 0;}
static int mock_dc(void*h){(void)h;return 0;}
static int mock_disc(void*h,const unsigned char*a){(void)h;(void)a;return 0;}
static void* mock_z(unsigned n){return calloc(1,n);}
static int mock_wr(void*h,void*r,const unsigned char*d,unsigned n){(void)h;(void)r;(void)d;nwr++;lastn=n;return 0;}
static int mock_cc(void*h,void*r,int v){(void)h;(void)r;(void)v;return 0;}
static int mock_rd(void*h,void*r){(void)h;(void)r;nrd++;return 0;}
static int mock_ti(void*a,void*b){(void)a;(void)b;return 0;}
static unsigned long long tmrper; static int tmrstop;
static int mock_ts(void*h,void*cb,unsigned long long a,unsigned long long b){(void)h;(void)b;tmrcb=cb;tmrper=a;return 0;}
static int mock_tp(void*h){(void)h;tmrstop++;return 0;}
'''
# FR uses M[17] as address: on 64-bit heap ptr truncated -> use mmap low? instead redefine
st=st.replace('#define FR ((volatile unsigned*)(M[17]+3072))','#define FR ((volatile unsigned*)((char*)gheap+3072))')
st=st.replace('M[17]+3072+144','((char*)gheap+3072+144)')
st=st.replace('M[17]+M[29]*32','((char*)gheap+M[29]*32)')
st=st.replace('(void*)(M[17]+3072+64)','(void*)((char*)gheap+3072+64)')
st=st.replace('(unsigned char*)(M[17]+3072+96)','(unsigned char*)((char*)gheap+3072+96)')
st=st.replace('M[17]=(unsigned)ZALLOC(3264)','gheap=ZALLOC(3264); M[17]=gheap?0x201a1000:0')
head+='static void *gheap;\n'
main=r'''
int main(void){
  M[1]=1; dispatch(); assert(M[2]==1&&gheap);
  /* name-only adv must NOT latch; DE00 must */
  unsigned char r[96]={0}; r[0]=1; r[10]=10;
  memcpy(r+11,"\x02\x01\x06\x05\x09Z_6_",10); on_result(0,r); assert(!M[5]);
  unsigned char ad[]={2,1,6,17,7,0x61,0x55,0xbd,0xb9,0xc7,0x6d,0x62,0x8d,0x55,0x42,0xd4,0x3d,0,0xde,0,0};
  r[10]=sizeof ad; memcpy(r+11,ad,sizeof ad); on_result(0,r); assert(M[5]==1);
  on_started(0); M[1]=2; dispatch(); assert(M[2]==2);
  on_stopped(0); dispatch(); assert(M[2]==4);
  on_state(0,0,2); assert(M[2]==5); dispatch(); /* discover */
  volatile unsigned *fr=(volatile unsigned*)((char*)gheap+3072);
  fr[0]=1; fr[1]=2; fr[2]=41; dispatch(); assert(nwr==1&&lastn==41&&fr[3]==1);
  fr[0]=2; fr[1]=2; fr[2]=42; dispatch(); assert(nwr==1); /* cap */
  fr[0]=3; fr[1]=3; fr[2]=0; dispatch(); assert(nrd==1);
  unsigned char e[32]={0}; on_read(0,0,e,(unsigned char*)"SIMZ60001",9,0);
  assert(!memcmp((char*)gheap+3072+144,"SIMZ60001",9)&&fr[8]==1);
  M[1]=3; dispatch(); assert(M[2]==7); on_state(0,0,0); assert(M[2]==6);
  void *hp=gheap; M[39]=0x1234; M[1]=7; dispatch();
  assert(M[2]==0&&M[1]==5&&gheap==hp&&M[17]&&M[39]==0x1234&&fr[0]==3&&!M[29]&&!M[5]);
  M[1]=1; dispatch(); assert(M[2]==1); /* second round */
  /* v6 cmd5 idle, real uv_cb: 200ms while active, 2s between rounds */
  M[37]=0; M[32]=0; M[1]=2; M[2]=3; uv_cb(0);
  assert(tmrper==200);                    /* scanning round: stays fast */
  M[1]=5; uv_cb(0); assert(tmrper==2000); /* cmd5: really drops */
  M[2]=6; M[32]=0; uv_cb(0); assert(tmrper==2000); /* after disconnect too */
  M[2]=1; M[37]=0; uv_cb(0); assert(tmrper==200);   /* scanning keeps 200ms */
  M[1]=7; M[2]=3; uv_cb(0);
  assert(M[1]==5&&M[2]==0&&tmrper==2000); /* reset lands, still slow tick */
  M[1]=1; uv_cb(0); assert(M[2]==1&&tmrper==200);   /* scan start: fast again */
  { int n=tmrstop; M[1]=0; uv_cb(0); assert(tmrstop==n+1); } /* cmd0 stops */
  puts("STUB HOST PASS"); return 0;
}
'''
open('/tmp/z6stub.c','w').write(head+st+main)
subprocess.run(['gcc','-w','-o','/tmp/z6stub','/tmp/z6stub.c'],check=True)
subprocess.run(['/tmp/z6stub'],check=True)
print("ALL HOST PASS")

# tty_probe: real probe/drain/count code, scripted tty
probe=grab('static int g_probe_how','static void a_fail')
util=grab('static int find_from','/* THE only tty write')
code=r'''
#include <stdio.h>
#include <string.h>
#include <assert.h>
static int g_rfd=3,g_wfd=4,g_rn; static char g_rx[4097],g_note[96];
static char inq[8192]; static int in_n,in_p,writes,kicks,reply_on,sleeps;
static int slen(const char*s){int n=0;while(s[n])n++;return n;}
static void render(void){}
static int mock_usleep(unsigned u){(void)u;sleeps++;return 0;}
#define USLEEP mock_usleep
#define SNPRINTF snprintf
static void btmsg_kick(int s){(void)s;kicks++;}
static int mock_read(int fd,void*d,unsigned n){(void)fd;
  int a=in_n-in_p; if(a<=0)return -1; if(a>(int)n)a=n;
  memcpy(d,inq+in_p,a); in_p+=a; return a;}
static int mock_write(int fd,const void*d,unsigned n){(void)fd;
  assert(n==1&&!memcmp(d,"\n",1)); writes++;
  if(reply_on&&writes>=reply_on){ const char*r="\r\nsensor> \033[K";
    int l=strlen(r); memcpy(inq+in_n,r,l); in_n+=l; }
  return 1;}
#define XREAD mock_read
#define XWRITE mock_write
'''+util+probe+r'''
static void reset(const char*pre,int ro){ in_n=in_p=writes=kicks=sleeps=0; reply_on=ro;
  if(pre){ in_n=strlen(pre); memcpy(inq,pre,in_n);} g_rn=0; g_probe_how=0; }
int main(void){
  reset("banner\r\nsensor> \033[K",0); assert(tty_probe()==1&&g_probe_how==1&&!writes&&!kicks);
  reset("",1); assert(tty_probe()==1&&g_probe_how==4&&writes==1&&kicks==2); /* empty-ring case */
  reset("random log no prompt\n",2); assert(tty_probe()==1&&g_probe_how==5&&writes==2);
  reset("",0); assert(tty_probe()==0&&writes==2);  /* silence: bounded, 2 empty lines only */
  reset("",1); assert(tty_probe()==1);             /* retry after failure works */
  puts("TTY PROBE HOST PASS"); return 0;
}
'''
open('/tmp/z6probe.c','w').write(code)
subprocess.run(['gcc','-w','-o','/tmp/z6probe','/tmp/z6probe.c'],check=True)
subprocess.run(['/tmp/z6probe'],check=True)
print("TTY START HOST PASS")

# tz_frame: real code, scripted localtime_r
tz=grab('struct ztm','static void after_id')
code=r'''
#include <stdio.h>
#include <string.h>
#include <assert.h>
#include "nikon_geo.c"
#define PF printf
static int OFF_MIN; static const char*ZONE="CST"; static int LT_FAIL,EXTRA_SEC;
struct mtm { int f[10]; const char*z; };
static void* mock_lt(void*tp,void*mp){
  if(LT_FAIL) return 0;
  long long ep=*(long long*)tp; utc_t u; struct mtm*m=mp;
  assert(!epoch_to_utc(ep+OFF_MIN*60LL+EXTRA_SEC,0,&u));
  memset(m,0,sizeof *m);
  m->f[0]=u.second; m->f[1]=u.minute; m->f[2]=u.hour; m->f[3]=u.day;
  m->f[4]=u.month-1; m->f[5]=u.year-1900; m->f[9]=OFF_MIN*60; m->z=ZONE;
  return mp;
}
#define LOCALTIME mock_lt
'''+tz+r'''
int main(void){
  /* a fixed UTC instant, +14 offset shape */
  unsigned ep=1797596444u; unsigned char o[10]; int i;
  utc_t u; assert(!epoch_to_utc(ep,0,&u));
  printf("ep UTC %d-%02d-%02d %02d:%02d:%02d\n",u.year,u.month,u.day,u.hour,u.minute,u.second);
  struct {int off,h,m;} ok[]={{480,8,0},{540,9,0},{-660,-11,0},{780,13,0},
    {-270,-4,30},{-210,-3,30},{210,3,30},{270,4,30},{330,5,30},{345,5,45},
    {390,6,30},{570,9,30},{0,0,0},{-300,-5,0},{120,2,0}};
  for(i=0;i<15;i++){ OFF_MIN=ok[i].off; ZONE=ok[i].off?"CST":"GMT";
    assert(!tz_frame(ep,o));
    assert(o[0]==(2026&255)&&o[1]==2026>>8&&o[2]==12&&o[3]==18); /* UTC civil, not local */
    assert(o[4]==u.hour&&o[5]==u.minute&&o[6]==u.second);
    assert(o[7]==0&&(signed char)o[8]==ok[i].h&&o[9]==ok[i].m);
    /* stock parser 0x102b0220 round-trip */
    int h=(signed char)o[8]; assert((h>=0?60*h+o[9]:60*h-o[9])==ok[i].off);
    assert(!(o[0]==0x34&&o[1]==0x08)); } /* never 2100 code */
  /* every whole hour in table, and only those */
  for(i=-14;i<=15;i++){ OFF_MIN=i*60; ZONE="GMT";
    assert((tz_frame(ep,o)==0)==(i>=-11&&i<=13)); }
  /* off-table: +14 -12 +12:45 +13:45 -0:30 +5:15 +8:30 */
  int bad[]={840,-720,765,825,-30,315,510,-690,810};
  for(i=0;i<9;i++){ OFF_MIN=bad[i]; ZONE="X"; assert(tz_frame(ep,o)==-1); }
  OFF_MIN=0; ZONE="UTC"; assert(tz_frame(ep,o)==-1);   /* libc fallback */
  ZONE=0; assert(tz_frame(ep,o)==-1);
  OFF_MIN=480; ZONE="CST"; LT_FAIL=1; assert(tz_frame(ep,o)==-1); LT_FAIL=0;
  EXTRA_SEC=30; assert(tz_frame(ep,o)==-1); EXTRA_SEC=0; /* non-minute offset */
  /* date boundary: UTC late evening, Beijing next day; frame stays UTC */
  OFF_MIN=480; assert(!tz_frame(ep+11*3600,o));
  assert(o[3]==18&&o[4]==23&&(signed char)o[8]==8);
  puts("TZ FRAME HOST PASS"); return 0;
}
'''
open('/tmp/z6tz.c','w').write(code)
subprocess.run(['gcc','-w','-I',H,'-o','/tmp/z6tz','/tmp/z6tz.c'],check=True)
subprocess.run(['/tmp/z6tz'],check=True)
print("TIME HOST PASS")
