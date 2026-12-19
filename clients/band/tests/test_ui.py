#!/usr/bin/env python3
"""Host tests: real UI layer + real button callbacks extracted from
z6cam.c, LVGL mocked. Checks state classification, raw diagnostics
kept, shutter colours, English fallback, and the two-tap guard
(single tap no-op / second executes / 4s timeout / other button
cancels / state change voids + swallows tap / start still two-step)."""
import os,re,subprocess
H=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),'src')
s=open(os.path.join(H,'z6cam.c')).read()
ui=s[s.index('/* ---- UI layer'):s.index('static int find_from')]
btns=s[s.index('static void btn_cb'):s.index('#ifdef Z6_SIM\nstatic NI void simlog')]
fgarm=s[s.index('static void fg_arm'):s.index('static void fg_expire')]  # v6
assert 'g_arm=g_arm_off=0' in s   # on_create: reopen cancels pending
assert 'g_tick++; pend();' in s    # timer: timeout/state auto-cancel
ui='\n'.join(l for l in ui.splitlines()
             if not re.match(r'#define (OBJ_CREATE|ADD_FLAG|CLR_FLAG|ST_\w+|BTN_BG|FONT_CREATE)\s',l))
code=r'''
#include <stdio.h>
#include <string.h>
#include <assert.h>
#define PF printf
#define SNPRINTF snprintf
static char TXT[64][160]; static unsigned BG[64],TC[64]; static int HID[64],NSZ[64];
static void*mk(int i){return (void*)(long)(i+1);}
static int ID(void*o){return (int)(long)o-1;}
#define OBJ_CREATE ((void*(*)(void*))mkobj)
static int nobj; static void*mkobj(void*p){(void)p;return mk(nobj++);}
static void*LABEL_CREATE_(void*p){(void)p;return mk(nobj++);}
#define LABEL_CREATE LABEL_CREATE_
static void LABEL_SET_TEXT(void*o,const char*t){strncpy(TXT[ID(o)],t,159);}
static void ADD_FLAG(void*o,int f){if(f==1)HID[ID(o)]=1;}
static void CLR_FLAG(void*o,int f){if(f==1)HID[ID(o)]=0;}
static void ST_BG(void*o,unsigned c,int s){(void)s;BG[ID(o)]=c;}
static void BTN_BG(void*o,unsigned c){BG[ID(o)]=c;}
static void ST_TCOL(void*o,unsigned c,int s){(void)s;TC[ID(o)]=c;}
static void ST_OPA(void*o,int a,int b){(void)o;(void)a;(void)b;}
static void ST_RAD(void*o,int a,int b){(void)o;(void)a;(void)b;}
static void ST_FONT(void*o,void*a,int b){(void)o;(void)a;(void)b;}
static void ST_TALIGN(void*o,int a,int b){(void)o;(void)a;(void)b;}
static void ST_PAD16(void*o,int a,int b){(void)o;(void)a;(void)b;}
static void ST_PAD17(void*o,int a,int b){(void)o;(void)a;(void)b;}
static void ST_PAD18(void*o,int a,int b){(void)o;(void)a;(void)b;}
static void ST_PAD19(void*o,int a,int b){(void)o;(void)a;(void)b;}
static void OBJ_SET_WIDTH(void*o,int w){NSZ[ID(o)]=w;}
static void OBJ_SET_SIZE(void*o,int w,int h){(void)h;NSZ[ID(o)]=w;}
static void OBJ_ALIGN(void*o,int a,int b,int c){(void)o;(void)a;(void)b;(void)c;}
static void*BTN_CREATE(void*p){(void)p;return mk(nobj++);}
static void OBJ_ADD_EVENT(void*o,void*a,int b,void*c){(void)o;(void)a;(void)b;(void)c;}
static int fontfail;
static void*FONT_CREATE(const char*n,int s,int z){(void)n;(void)z;
  return fontfail?(void*)0x3c0942dc:(void*)(long)(0x1000+s);}
static void *g_label,*g_btn,*g_btn_label,*g_btn2,*g_btn2_label,*g_btn3,*g_btn3_label;
static volatile int g_svc,g_fg,g_want_svc,g_dirty,g_want_resel;
static int g_run,g_arm,g_step,g_nrem,g_pushes,g_arm_off,g_tick;
static int g_want_shot,g_want_disc; static unsigned g_next,g_fg0,g_gps_next;
static int g_fix_ok,g_fix_use=9; static volatile int g_gps_on,g_gps_want;
static char g_serial[20],g_last[40]="ready",g_err[32],g_note[96];
static unsigned g_svc0; static int conn_;
static int connected(void){return conn_;}
static int fix_age(void){return g_fix_ok?180:-1;}
static unsigned mono_sec(void){return 1000;}
static int slen(const char*s){return strlen(s);}
'''+ui+fgarm+btns+r'''
static void setup(void){ int i; nobj=0;
  g_label=mk(nobj++); for(i=0;i<19;i++) g_u[i]=mk(nobj++);
  g_btn=mk(nobj++); g_btn_label=mk(nobj++);
  g_btn2=mk(nobj++); g_btn2_label=mk(nobj++);
  g_btn3=mk(nobj++); g_btn3_label=mk(nobj++); }
static void rst(void){ g_svc=g_fg=g_run=g_arm=g_step=conn_=0; g_err[0]=g_note[0]=0;
  g_arm_off=g_want_svc=g_want_shot=g_want_disc=g_want_resel=g_dirty=0; g_tick=100;
  strcpy(g_last,"ready"); g_fix_ok=0; g_gps_on=g_gps_want=0; }
#define HEAD TXT[ID(g_label)]
#define SUB TXT[ID(g_u[4])]
#define INFO TXT[ID(g_u[7])]
#define BTN TXT[ID(g_btn_label)]
int main(void){
  /* font failure -> English, no crash, not blank */
  fontfail=1; ui_fonts(); assert(g_zh==0);
  setup(); strcpy(g_serial,"12345678"); rst(); ui_render();
  assert(strstr(HEAD,"Offline")&&strstr(SUB,"5678")&&!strcmp(BTN,"CONNECT"));
  assert(TXT[ID(g_btn2_label)][0]&&TXT[ID(g_btn3_label)][0]);
  g_font_tried=0; fontfail=0; ui_fonts(); assert(g_zh==1);
  rst(); ui_render();                      /* service off: grey */
  assert(!strcmp(HEAD,"未连接")&&BG[ID(g_u[5])]==0xff3a3e46u);
  assert(strstr(SUB,"尾号 5678")&&strstr(SUB,"未开启"));
  assert(!strcmp(TXT[ID(g_u[10])],"先开后台服务")&&HID[ID(g_u[8])]);
  g_arm=1; ui_render();                    /* confirm: wide amber */
  assert(NSZ[ID(g_btn2)]==304&&BG[ID(g_btn2)]==0xffffb020u);
  assert(!HID[ID(g_u[14])]&&HID[ID(g_btn)]&&HID[ID(g_btn3)]);
  assert(!strcmp(TXT[ID(g_btn2_label)],"确认开启"));
  rst(); g_svc=1; g_svc0=0; g_run=1; g_fg=1; g_gps_on=1;
  strcpy(g_note,"scanning 4/10"); ui_render();
  assert(!strcmp(HEAD,"正在找相机")&&strstr(SUB,"扫描 4/10"));
  assert(BG[ID(g_u[5])]==0xff2f7cffu&&!strcmp(BTN,"取消"));
  assert(!strcmp(TXT[ID(g_u[3])],"搜星中")&&strstr(INFO,"自动关闭"));
  g_fg=0; ui_render(); assert(!strcmp(BTN,"连接")); /* bg round: tap=connect, not cancel */
  strcpy(g_note,"WAKE Z6 half-press\nsend 30/90"); ui_render();
  assert(!strcmp(HEAD,"请半按相机快门")&&strstr(INFO,"send 30/90"));
  strcpy(g_note,"SYNC PHONE ONCE"); ui_render();
  assert(!strcmp(HEAD,"请同步一次手机"));
  strcpy(g_note,"AUTH H2 3"); ui_render();
  assert(!strcmp(HEAD,"正在连接")&&!strcmp(INFO,"AUTH H2 3"));
  rst(); g_svc=1; conn_=1; g_step=6; g_nrem=12; ui_render();
  assert(!strcmp(HEAD,"已连接")&&BG[ID(g_btn)]==0xffe60012u&&!strcmp(BTN,"拍摄"));
  assert(!strcmp(TXT[ID(g_btn3_label)],"断开连接")&&!HID[ID(g_u[8])]);
  g_step=5; ui_render(); assert(!strcmp(BTN,"拍摄中")&&BG[ID(g_btn)]!=0xffe60012u);
  rst(); g_svc=1; g_fix_ok=1; strcpy(g_last,"location sent"); ui_render();
  assert(!strcmp(HEAD,"位置已发送")&&strstr(SUB,"3 分钟前")&&strstr(SUB,"9 颗星"));
  assert(!strcmp(TXT[ID(g_u[3])],"已定位")&&BG[ID(g_u[5])]==0xfff2f3f5u);
  rst(); g_svc=1; strcpy(g_last,"camera dropped"); ui_render();
  assert(!strcmp(HEAD,"连接已断开")&&!strcmp(INFO,"camera dropped"));
  assert(BG[ID(g_u[5])]==0xffff5a4eu&&!strcmp(BTN,"重新连接"));
  strcpy(g_last,"FAIL@H1 st3"); ui_render();
  assert(!strcmp(HEAD,"连接失败")&&!strcmp(INFO,"FAIL@H1 st3")); /* diag not swallowed */
  strcpy(g_last,"WRONG CAM - reselect?"); ui_render();
  assert(!strcmp(HEAD,"不是这台相机"));
  strcpy(g_last,"no Z6 found"); ui_render(); assert(!strcmp(HEAD,"没找到相机"));
  rst(); strcpy(g_err,"NO SENSOR REPLY"); ui_render();
  assert(!strcmp(HEAD,"手环蓝牙无回应")&&!strcmp(INFO,"NO SENSOR REPLY"));
  strcpy(g_err,"BT STUCK - reboot band"); ui_render();
  assert(!strcmp(HEAD,"蓝牙卡住")&&strstr(SUB,"重启"));
  rst(); g_serial[0]=0; ui_render(); assert(strstr(SUB,"尚未选择相机"));
  /* ---- two-tap guard, real callbacks ---- */
  rst(); g_svc=1; g_want_svc=1; conn_=1; g_step=6;
  btn3_cb(0); assert(!g_want_disc&&g_arm_off<0);        /* 1 tap: no disc */
  ui_render(); assert(BG[ID(g_btn3)]==0xffe60012u&&TC[ID(g_u[10])]==0xffffffffu);
  assert(!strcmp(TXT[ID(g_u[10])],"再点一次")&&!strcmp(TXT[ID(g_btn3_label)],"断开连接"));
  g_tick+=4; btn3_cb(0); assert(g_want_disc&&!g_arm_off); /* 2nd in 4s: disc */
  rst(); g_svc=1; g_want_svc=1;
  btn2_cb(0); assert(g_want_svc&&g_arm_off>0);          /* 1 tap: still on */
  ui_render(); assert(BG[ID(g_btn2)]==0xffffb020u&&TC[ID(g_btn2_label)]==0xff1a1200u);
  assert(!strcmp(TXT[ID(g_u[9])],"再点一次"));
  g_tick+=7; assert(pend()==1);                          /* 3.5s: live */
  g_tick++; assert(pend()==2&&!g_arm_off&&g_want_svc);   /* 4s: auto-cancel */
  ui_render(); assert(BG[ID(g_btn2)]==0xff23262cu&&strstr(TXT[ID(g_u[9])],"运行中"));
  btn2_cb(0); assert(g_want_svc&&g_arm_off>0);           /* fresh 1st tap */
  btn2_cb(0); assert(!g_want_svc&&!g_arm_off);           /* 2nd: off */
  rst(); g_want_svc=1;                                   /* starting up */
  btn2_cb(0); assert(g_want_svc&&g_arm_off>0); ui_render();
  assert(BG[ID(g_btn2)]==0xffffb020u);
  btn2_cb(0); assert(!g_want_svc);
  rst(); g_svc=1; g_want_svc=1; conn_=1; g_step=6;       /* other buttons */
  btn3_cb(0); btn_cb(0);
  assert(!g_arm_off&&!g_want_disc&&g_want_shot);         /* shutter cancels+shoots */
  btn2_cb(0); assert(g_arm_off>0); btn3_cb(0);
  assert(g_arm_off<0&&g_want_svc&&!g_want_disc);         /* disc tap replaces svc */
  btn2_cb(0); assert(g_arm_off>0&&!g_want_disc);         /* and back */
  rst(); g_svc=1; g_want_svc=1; btn2_cb(0); btn3_cb(0);  /* reselect cancels */
  assert(!g_arm_off&&g_want_resel&&g_want_svc);
  rst(); g_svc=1; g_want_svc=1; conn_=1; g_step=6;       /* camera drops */
  btn3_cb(0); conn_=0; btn3_cb(0);
  assert(!g_arm_off&&!g_want_disc&&!g_want_resel);       /* void + tap swallowed */
  btn3_cb(0); assert(g_want_resel);                      /* next tap is normal */
  rst(); g_svc=1; g_want_svc=1; btn2_cb(0);              /* 6h auto-off */
  g_svc=0; g_want_svc=0; btn2_cb(0);
  assert(!g_arm_off&&!g_arm&&!g_want_svc);               /* no phantom start */
  rst(); btn2_cb(0); assert(g_arm==1&&!g_want_svc);      /* start: two-step */
  ui_render(); assert(!strcmp(TXT[ID(g_btn2_label)],"确认开启"));
  btn2_cb(0); assert(!g_arm&&g_want_svc);                /* not three taps */
  rst(); g_svc=1; g_want_svc=1; conn_=1; g_step=6; g_zh=0; /* English */
  btn3_cb(0); ui_render();
  assert(!strcmp(TXT[ID(g_u[10])],"tap again")&&BG[ID(g_btn3)]==0xffe60012u);
  g_zh=1;
  printf("UI HOST TESTS PASS\n"); return 0;
}
'''
open('/tmp/test_ui.c','w').write(code)
subprocess.run(['cc','-std=c99','-Wall','-Wno-unused-function','-o','/tmp/test_ui','/tmp/test_ui.c'],check=True)
subprocess.run(['/tmp/test_ui'],check=True)
