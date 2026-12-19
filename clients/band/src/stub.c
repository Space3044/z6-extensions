/* Z6CAM v6 sensor stub, m67 v1.6.113 ONLY: bluelet-loop uv_timer
 * self-drive, scan/connect/discover skeleton + GENERIC transceiver.
 * The AP picks handles; the stub knows no UUID and no LsSec. Ops
 * (heap frame area, seq-numbered): 1 CCCD subscribe (the stack
 * picks 02 00 from req props 0x2a and finds the CCCD itself),
 * 2 write one frame (Write Request; the cap covers the 41B location
 * frame), plus the read/reset/idle commands in dispatch below.
 * Write/CCCD completion -> wcb slot; indications (stack auto-0x1e)
 * -> rx slot, anything else counted odd. One op at a time,
 * seq!=ack executes once, disconnect wins over a pending op.
 * Callbacks only bookkeep; stack calls only after the original
 * consumer returns. Diagnostics are trimmed for the code budget.
 * Heap: entries 96x32B at +0, frame area 168B at +3072:
 *  w0 tx_seq 1 op 2 len 3 ack 4 rc 5 wcnt 6 whandle 7 wstatus
 *  8 rx_seq 9 rx_handle 10 rx_len 11 odd_cnt 12 odd_handle
 *  13 odd_len 14 odd_first 15 - ; req 32B +64, tx 48B +96, rx +144
 * Code 0x201a0080 (max 1472B), data ends 0x201a0768. */
#define M ((volatile unsigned*)0x201a0640u)
#define Z6 ((unsigned char*)0x201a06e0u)
typedef void (*vfn)(void*);
#define ORIG_CB ((vfn)0x060a5cf9u)
#define MGR_GET ((void*(*)(void))0x060ae11du)
#define SCAN_GET ((void*(*)(void*))0x060ae2c9u)
#define SCAN_START ((int(*)(void**,void*,void*,void*))0x060ac7a9u)
#define SCAN_STOP ((int(*)(void*))0x060ac3fdu)
#define GATTC_GET ((void*(*)(void*))0x060ae4f9u)
#define GATTC_CONN ((int(*)(void**,const unsigned char*,void*))0x060ac889u)
#define GATTC_DISC ((int(*)(void*))0x060ac4fdu)
#define GATTC_DISCOVER ((int(*)(void*,const unsigned char*))0x060ab949u)
#define GATTC_WRITE ((int(*)(void*,void*,const unsigned char*,unsigned))0x060ab9cdu)
#define GATTC_CCCD ((int(*)(void*,void*,int))0x060aba15u)
#define GATTC_READ ((int(*)(void*,void*))0x060ab989u)
#define FR ((volatile unsigned*)(M[17]+3072))
#define ZALLOC ((void*(*)(unsigned))0x0601b619u)
#define GAP_ORIG ((vfn)0x060a4afdu)
#define SCAN_CB ((void*)0x201a0710u)
#define SCAN_PAR ((void*)0x201a0720u)
#define GATT_CB ((void*)0x201a0730u)
#define ZERO16 ((const unsigned char*)0x201a0758u)
#define CONN_LIST (*(volatile unsigned*)0x20190e60u)
/* libuv timer on the bluelet loop itself (
 * init type13 0x06037be0, start 0x06037d18 cb+0x30 due+0x40
 * repeat+0x48 id+0x50, handle 0x58 as stock miwear mallocs at
 * 0x06040e10; stop 0x06037c12). Started from the hook = loop
 * thread, loop = [async handle+4]. After the first queue wakeup
 * (phone sync) the timer re-runs dispatch every 200 ms, so ops
 * written by AP over tty execute without further phone activity.
 * cmd==0 (AP clean restore / withdrawn start) stops it. */
#define TIMER_INIT ((int(*)(void*,void*))0x06037be1u)
#define TIMER_START ((int(*)(void*,void*,unsigned long long,unsigned long long))0x06037d19u)
#define TIMER_STOP ((int(*)(void*))0x06037c13u)

void on_started(void*h){ (void)h; M[8]++; }
void on_stopped(void*h){ (void)h; M[9]++; }
void on_other(void){ M[33]++; }   /* read/write/notify/rssi/phy: count only */


void on_result(void*h, unsigned char*r){
  unsigned i,j,l,f=0,same=1;
  (void)h;
  if(!r) return;
  if(M[2]!=1) return;
  M[4]++; l=r[10]; if(l>64)l=64;
  /* DE00 128-bit Nikon base, LE: 61 55 bd b9 .. 00 de 00 00 */
  for(i=0;i+15<l;i++)
    if(r[11+i]==0x61&&r[12+i]==0x55&&r[13+i]==0xbd&&r[14+i]==0xb9
       &&r[23+i]==0&&r[24+i]==0xde) f|=1;
  if(M[5]){ for(j=0;j<6;j++) if(Z6[j]!=r[j]) same=0; }
  if(M[5]&&!same) return;                      /* first candidate wins */
  if(!M[5]&&!f) return;                        /* 128b DE00 only (product) */
  if(!M[5]){
    for(j=0;j<6;j++) Z6[j]=r[j];
    Z6[6]=r[8]; Z6[7]=r[6];
  }
  M[5]|=f; M[6]++;
}

void on_state(void*c, unsigned char*a, unsigned s){
  (void)c; (void)a;
  M[22]=s;
  if(s==2){ M[35]|=16; if(M[2]==4) M[2]=5; }
  else if(s==0&&(M[2]==4||M[2]==5||M[2]==7)) M[2]=6;
}
void on_mtu(void*c, unsigned char*a, unsigned v){
  (void)c; (void)a;
  M[26]=v;
}
void on_disc(void*c, unsigned char*a, unsigned char*e, unsigned n){
  unsigned i,j;
  (void)c; (void)a;
  M[28]++;
  if(!e||!M[17]||n>256) return;
  for(i=0;i<n;i++){
    unsigned char*s=e+i*32;
    if(M[29]>=96) continue;
    for(j=0;j<32;j++) ((unsigned char*)(M[17]+M[29]*32))[j]=s[j];
    M[29]++;
  }
}

void on_write(void*c, unsigned char*a, unsigned char*e, unsigned st){
  (void)c; (void)a;
  if(!M[17]) return;
  FR[6]=e?*(unsigned*)e:0; FR[7]=st; FR[5]++;
}
void on_notify(void*c, unsigned char*a, unsigned char*e,
               unsigned char*d, unsigned n){
  unsigned i; (void)c; (void)a;
  if(!M[17]||!d) return;
  if(n==17){                     /* auth-shaped: copy now, data dies on return */
    for(i=0;i<17;i++) ((unsigned char*)(M[17]+3072+144))[i]=d[i];
    FR[9]=e?*(unsigned*)e:0; FR[10]=n; FR[8]++;
  }
}
void on_read(void*c, unsigned char*a, unsigned char*e,
             unsigned char*d, unsigned n, unsigned st){
  unsigned i; (void)c; (void)a;
  if(!M[17]) return;
  if(n>24) n=24;                 /* rx area 144..168 */
  for(i=0;i<24;i++) ((unsigned char*)(M[17]+3072+144))[i]=(d&&i<n)?d[i]:0;
  FR[9]=e?*(unsigned*)e:0; FR[10]=n; FR[12]=st; FR[8]++;
}
static void do_start(void){
  void*mgr; int rc;
  if(!M[17]) M[17]=(unsigned)ZALLOC(3264); /* 3072+192; kept for window 2 */
  if(!M[17]){ M[11]=(unsigned)-102; M[2]=8; return; }
  mgr=MGR_GET();
  if(!SCAN_GET(mgr)){ M[11]=(unsigned)-100; M[2]=8; return; }
  rc=SCAN_START((void**)(void*)&M[13],0,SCAN_PAR,SCAN_CB);
  M[11]=(unsigned)rc; M[2]=rc?8:1;
#if defined(Z6_SIM) && !defined(Z6_SIM_NOZ6)
  /* SIM ONLY, never shipped: the emulator never delivers scan
   * results (known HCI->GAP disease on this firmware), so
   * pre-latch the peer controller's public address
   * C0:FF:EE:00:00:01 to exercise the real stack connect/discover
   * path. Public needs no scan-cache type refill. */
  *(unsigned*)Z6=0xee000001u; *(unsigned*)(Z6+4)=0xc0ffu; M[5]=5; M[6]=1; M[34]=1; M[36]=1;
#endif
}
static void do_connect(void){
  int rc;
  if(!GATTC_GET(MGR_GET())){ M[18]=(unsigned)-100; M[2]=10; return; }
  M[19]=0;
  rc=GATTC_CONN((void**)(void*)&M[19],Z6,GATT_CB);  /* addr LE as scanned */
  M[18]=(unsigned)rc; M[2]=rc?10:4;
}
static void dispatch(void){
  if(M[1]==7&&(M[2]==0||M[2]==3||M[2]==6||M[2]==10)){
    /* new round: clear round fields, keep heap/timer/hooks/seq */
    unsigned i;
    for(i=4;i<37;i++) if(i!=10&&i!=17) M[i]=0;
    M[2]=0; M[1]=5;
  }
  else if(M[1]==3&&(M[2]==4||M[2]==5)){
    M[21]=(unsigned)(M[19]?GATTC_DISC((void*)M[19]):-101);
    M[2]=7;
  }
  else if(M[2]==5&&!(M[35]&1)){    /* connected: snapshot B + discover all */
    M[35]|=1;
    M[20]=(unsigned)GATTC_DISCOVER((void*)M[19],ZERO16);
  }
  else if(M[2]==2&&M[9]){     /* scan stopped */
    if(M[5]) do_connect();    /* AP verifies DE00 service on site */
    else M[2]=3;              /* NOZ6 this window */
  }
  else if(M[1]==4&&M[2]==3){  /* window 2: counts cumulative */
    M[8]=M[9]=M[5]=M[6]=0; M[2]=0; do_start();
  }
  else if(M[1]==1&&M[2]==0) do_start();
  else if(M[1]==2&&M[2]==1&&M[8]){
    int rc=M[13]?SCAN_STOP((void*)M[13]):-101;
    M[12]=(unsigned)rc; M[2]=rc?9:2;
  }
  else if(M[2]==5&&M[17]&&FR[0]&&FR[0]!=FR[3]){
    unsigned op=FR[1], n=FR[2];
    FR[3]=FR[0];               /* ack first: never execute twice */
    if(op==1) FR[4]=(unsigned)GATTC_CCCD((void*)M[19],
                       (void*)(M[17]+3072+64),1);
    else if(op==2&&n&&n<=41) FR[4]=(unsigned)GATTC_WRITE((void*)M[19],
                       (void*)(M[17]+3072+64),
                       (unsigned char*)(M[17]+3072+96),n);
    else if(op==3) FR[4]=(unsigned)GATTC_READ((void*)M[19],
                       (void*)(M[17]+3072+64));
    else FR[4]=(unsigned)-103;
  }
}
static void uv_cb(void*h){
  unsigned want;
  if(!M[1]){ TIMER_STOP(h); return; }
  if(M[17]) FR[15]++;
  /* watchdogs: scan >~35s or if AP dies (conn timeout is AP manager's). M[37]=scan ticks. */
  if(M[2]==1){ if(++M[37]>175){ M[5]=0; M[1]=2; } } else M[37]=0;
  dispatch();
  want=(M[1]==5&&M[2]!=1)?2000:200;
  if(M[32]!=want){ M[32]=want; TIMER_STOP(h);
    TIMER_START(h,(void*)uv_cb,want,want); }
}
__attribute__((section(".text.hook"))) void hook_entry(void*h){
  __asm__ volatile("isb");
  M[3]++;
  ORIG_CB(h);                 /* consume queue first, always */
  if(!M[39]){ void*t=ZALLOC(88);
    if(t){ M[39]=(unsigned)t;
      TIMER_INIT(*(void**)((char*)h+4),t);
      TIMER_START(t,(void*)uv_cb,200,200); } }
  dispatch();
}
