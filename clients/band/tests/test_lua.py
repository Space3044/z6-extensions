#!/usr/bin/env python3
"""Lua state-lock matrix: executes the minified loader script z6.lua
in a real Lua interpreter (lupa, Lua 5.4) with a virtual FS / lsmod.
Resource = the synthetic 59.bin, so no authentication material and
no stock watchface are needed: run `python3 ../build_z6.py
--synthetic` first (or point Z6_BAND_BUILD at another build
directory). SCRIPT_PATH is nil, so this covers the logic path only.

Covered: z+module-absent reset (files blanked+verified, fuse last,
counter untouched, then load/confirm), z+p42 present unchanged,
z+old p40loc present = reboot first, A-L/? LOCKED manual only,
x absent = STOP x manual only (never auto), x present, nil clean,
nil+txt, lsmod empty, clear write failure (z kept, retry works),
fuse write failure (z restored, retry works), 0 normal, z+missing txt.
"""
import os, sys
try:
    from lupa.lua54 import LuaRuntime  # 5.5 makes for-vars const; firmware Lua is not 5.5
except ImportError:
    sys.exit("error: lupa is not installed (pip install lupa); "
             "the other host tests do not need it")
BUILD = os.environ.get("Z6_BAND_BUILD") or os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "build")
for _n in ("z6.lua", "z6_sim_59.bin"):
    if not os.path.isfile(os.path.join(BUILD, _n)):
        sys.exit(f"error: {os.path.join(BUILD, _n)} missing; run "
                 f"`python3 ../build_z6.py --synthetic` first "
                 f"(or set Z6_BAND_BUILD)")
LUA = open(os.path.join(BUILD, "z6.lua")).read()
RES = open(os.path.join(BUILD, "z6_sim_59.bin"), "rb").read()
PF, PT, BIG, CNT = "/data/p40.fuse", "/data/p40s.txt", "/data/p40.txt", "/data/p39cnt.bin"
OLD_TXT = ("OLDRESULT" + " " * 512)[:512]
OLD_BIG = "B" * 12288
PRELUDE = r'''
FS={}; FAIL={}; FAIL_NEXT={}; INSMODS=0; LSMOD_TEXT=""
FS["/data/59.bin"]=RES
print=function() end
io={open=function(p,m)
  if m=="rb" then
    if FS[p]==nil then return nil,"no" end
    local s=FS[p]
    return {read=function(self,a) return s end, close=function() end}
  end
  if FAIL[p] then return nil,"fail" end
  if FAIL_NEXT[p] then FAIL_NEXT[p]=nil; return nil,"failnext" end
  local buf=""
  return {write=function(self,t) buf=buf..t end,
          close=function(self) FS[p]=buf end}
end}
os={remove=function(p) if FS[p]==nil then return nil end FS[p]=nil; return true end,
    rename=function(a,b) if FS[a]==nil then return nil end FS[b]=FS[a]; FS[a]=nil; return true end,
    execute=function(c)
      if string.sub(c,1,5)=="lsmod" then FS["/data/z6_lsmod.txt"]=LSMOD_TEXT
      elseif string.sub(c,1,6)=="insmod" then INSMODS=INSMODS+1
        LSMOD_TEXT=LSMOD_TEXT.."z6cam 19156\n" end
      return true end}
function GET(p) return FS[p] end
function SET(p,v) FS[p]=v end
'''

def scenario(fuse="z      \n", txt=OLD_TXT, big=OLD_BIG,
             lsmod="camapp 1\nfoo 2\n", cnt="CNT!"):
    r = LuaRuntime()
    r.globals().RES = RES
    r.execute(PRELUDE)
    g = r.globals()
    g.LSMOD_TEXT = lsmod
    for p, v in ((PF, fuse), (PT, txt), (BIG, big), (CNT, cnt)):
        if v is not None: g.SET(p, v)
    r.execute(LUA)
    return r

def tap(r): r.globals().Z6_TAP(); return r.globals().Z6_RENDER()
def scr(r): return r.globals().Z6_RENDER()
def get(r, p): return r.globals().GET(p)

n = 0
def ok(name, cond):
    global n; n += 1
    assert cond, name
    print(f"{n:2d} {name}: OK")

# 1 z, module absent, non-empty lsmod -> reset, then full load/confirm
r = scenario()
ok("z initial probe=z", "probe=z" in scr(r))
s = tap(r)
ok("z absent -> PREPARED probe=0 reset-z", "PREPARED" in s and "probe=0 reset-z" in s)
ok("z reset files blank exact", get(r, PF) == "0      \n" and get(r, PT) == " " * 512
   and get(r, BIG) == " " * 12288)
ok("z reset cnt untouched, no insmod yet", get(r, CNT) == "CNT!" and r.globals().INSMODS == 0)
s = tap(r); ok("after reset load", "INIT OK" in s and r.globals().INSMODS == 1)
s = tap(r); ok("after reset LOADED OK", "LOADED OK" in s)

# 2/3 same boot: module present (new or old) -> never reset
r = scenario(lsmod="camapp 1\nz6cam 19156\n")
s = tap(r)
ok("z p42 present LOADED, unchanged", "LOADED" in s and get(r, PF) == "z      \n"
   and get(r, PT) == OLD_TXT and get(r, BIG) == OLD_BIG)
r = scenario(lsmod="camapp 1\np40loc 19020\n")
s = tap(r)
ok("z old p40loc present reboot first, unchanged",
   "reboot first" in s and get(r, PF) == "z      \n" and get(r, PT) == OLD_TXT
   and r.globals().INSMODS == 0)

# 4 A-L and ? : LOCKED, tap clears only, no auto anything
for c in "ABCDEFGHIJKL":
    r = scenario(fuse=c + "      \n")
    assert f"LOCKED PROBE {c}" in scr(r), c
    assert get(r, PF) == c + "      \n"  # init alone changed nothing
    s = tap(r)  # manual clear only
    assert get(r, PF) == "0      \n" and get(r, PT) == " "*512, c
    s = tap(r)
    assert "PREPARED" in s and "reset-z" not in s and get(r, BIG) == " " * 12288, c
ok("A-L LOCKED manual clear only (12/12)", True)
for bad in ("Q      \n", "z\n", "        "):
    r = scenario(fuse=bad)
    assert "LOCKED PROBE ?" in scr(r), repr(bad)
ok("unknown/short/blank fuse LOCKED ?", True)

# 5 x: absent -> STOP x, manual only; present -> LOADED
r = scenario(fuse="x      \n")
s = tap(r)
ok("x absent STOP x photo / tap clear only",
   "STOP x photo" in s and "tap clear only" in s and get(r, PF) == "x      \n"
   and get(r, PT) == OLD_TXT and get(r, BIG) == OLD_BIG and r.globals().INSMODS == 0)
s = tap(r)  # the manual clear
ok("x manual clear", get(r, PF) == "0      \n" and get(r, PT) == " "*512 and get(r, CNT) == "CNT!")
s = tap(r)
ok("x after manual clear PREPARED", "PREPARED" in s and "reset-z" not in s)
r = scenario(fuse="x      \n", lsmod="z6cam 1\nfoo 2\n")
s = tap(r)
ok("x p42 present LOADED, unchanged", "LOADED" in s and get(r, PF) == "x      \n")

# 6 nil
r = scenario(fuse=None, txt=None, big=None)
s = tap(r)
ok("nil clean PREPARED probe=0", "PREPARED" in s and "probe=0" in s
   and "reset-z" not in s and get(r, CNT) == "CNT!")
r = scenario(fuse=None)
s = tap(r)
ok("nil + txt ERR FILES", "ERR FILES" in s and get(r, PF) is None)
s = tap(r); s = tap(r)
ok("nil + txt manual clear -> PREPARED", "PREPARED" in s)

# 7 lsmod empty proves nothing
r = scenario(lsmod="")
s = tap(r)
ok("z lsmod empty no reset", "lsmod empty" in s and get(r, PF) == "z      \n"
   and get(r, PT) == OLD_TXT)

# 8 clear write failure: fuse last, so z survives; retry works
r = scenario(); r.globals().FAIL[BIG] = True
s = tap(r)
ok("reset clear fail keeps z", "reset clear" in s and get(r, PF) == "z      \n"
   and get(r, BIG) == OLD_BIG)
r.globals().FAIL[BIG] = None
s = tap(r)
ok("reset clear retry PREPARED", "PREPARED" in s and "reset-z" in s
   and get(r, BIG) == " " * 12288)

# 9 fuse write failure: z restored, retry works
r = scenario(); r.globals().FAIL_NEXT[PF] = True
s = tap(r)
ok("reset fuse fail restores z", "reset clear" in s and get(r, PF) == "z      \n")
s = tap(r)
ok("reset fuse retry PREPARED", "PREPARED" in s and get(r, PF) == "0      \n")

# 10 normal 0, and z with missing/short result txt still re-arms
r = scenario(fuse="0      \n", txt=" " * 512, big=" " * 12288)
s = tap(r)
ok("0 normal PREPARED no reset", "PREPARED" in s and "reset-z" not in s)
r = scenario(txt=None, big=None)
s = tap(r)
ok("z missing txt reset ok", "PREPARED" in s and get(r, PT) == " " * 512)


# 11 dead state: own z, no module, an old camapp_v41 INIT-OK left,
# module absent. P42 marker is new; prepare must reset-z and load.
def scenario2(files, lsmod="camapp 1\nfoo 2\n"):
    r = LuaRuntime(); r.globals().RES = RES; r.execute(PRELUDE)
    g = r.globals(); g.LSMOD_TEXT = lsmod
    for p,v in files.items():
        if v is not None: g.SET(p,v)
    r.execute(LUA); return r
NOZ6 = ("NO Z6\nz6 ..000000 x0 r1914 nm0\n" + " "*512)[:512]
base = {PF:"z      \n", PT:NOZ6, BIG:OLD_BIG, CNT:"CNT!",
        "/data/camapp_v41.fuse":"P41 stage=INIT-OK\n",
        "/data/p41_lsmod.txt":"old\n", "/data/p41loc.elf":"OLD",
        "/data/p40mat.bin":"x"}
r = scenario2(dict(base))
s = tap(r)
ok("P41 leftovers -> PREPARED reset-z", "PREPARED" in s and "reset-z" in s
   and get(r,"/data/camapp_v41.fuse") is None)
s = tap(r); ok("P41 leftovers -> INIT OK", "INIT OK" in s and r.globals().INSMODS==1)

# 12 P42 own INIT-OK + z, confirm skipped, reboot: no dead end
f = dict(base); f["/data/camapp_z6.fuse"]="Z6 stage=INIT-OK\n"
r = scenario2(f)
ok("INIT-OK z initial CONFIRM", "CONFIRM" in scr(r))
s = tap(r); ok("absent -> INIT, MOD ABSENT", "INIT, MOD ABSENT" in s and r.globals().INSMODS==0)
s = tap(r); ok("manual mark clear", "STEP 1" in s)
s = tap(r); ok("then reset-z PREPARED", "PREPARED" in s and "reset-z" in s)
s = tap(r); ok("then load again", "INIT OK" in s and r.globals().INSMODS==1)

# 13 LOAD crash marker still LOCKED, manual only
f = dict(base); f["/data/camapp_z6.fuse"]="Z6 stage=LOAD\n"
r = scenario2(f)
ok("LOAD LOCKED", "LOCKED" in scr(r) and "stage LOAD" in scr(r))
s = tap(r); ok("LOAD manual clear -> STEP 1", "STEP 1" in s and r.globals().INSMODS==0)
# garbage marker
f = dict(base); f["/data/camapp_z6.fuse"]="garbage"
r = scenario2(f); ok("garbage mark LOCKED ?", "stage ?" in scr(r))
s = tap(r); s = tap(r); ok("garbage mark manual -> PREPARED", "PREPARED" in s)
# CLEAR marker = absent (delete-failed fallback)
f = dict(base); f["/data/camapp_z6.fuse"]="Z6 stage=CLEAR\n"
r = scenario2(f); ok("CLEAR mark = start", "STEP 1" in scr(r))

# 14 bad files: short txt with 0, missing txt, empty fuse, binary junk
for fuse,txt in (("0      \n","short"),("0      \n",None),("0      \n","x"*513)):
    r = scenario(fuse=fuse, txt=txt); s = tap(r)
    assert "ERR FILES" in s, s
    s = tap(r); s = tap(r); assert "PREPARED" in s, s
ok("bad/missing txt ERR FILES -> manual -> PREPARED", True)
for bad in ("", "\x00"*8, "z"*100, "A"):
    r = scenario(fuse=bad); assert "LOCKED PROBE ?" in scr(r), repr(bad)
    s=tap(r); s=tap(r); assert "PREPARED" in s
ok("junk fuse LOCKED ? -> manual -> PREPARED", True)

# 15 old p41loc in lsmod -> reboot first; three boots in a row
r = scenario(lsmod="camapp 1\np41loc 19156\n")
s = tap(r); ok("old p41loc reboot first", "reboot first" in s and r.globals().INSMODS==0)
r = scenario(lsmod="camapp 1\np42loc 19692\n")
s = tap(r); ok("old p42loc reboot first", "reboot first" in s and r.globals().INSMODS==0
   and get(r, PF) == "z      \n")
r = scenario(lsmod="camapp 1\np43rem 19904\n")
s = tap(r); ok("old p43rem reboot first", "reboot first" in s and r.globals().INSMODS==0)
f = dict(base); f["/data/camapp_v42.fuse"]="P42 stage=INIT-OK\n"
r = scenario2(f); s = tap(r)
ok("old leftovers z+v42 INIT-OK -> reset-z, v42 gone", "PREPARED" in s
   and "reset-z" in s and get(r,"/data/camapp_v42.fuse") is None
   and "REMOTE ON? check cam" in s)
files = dict(base)
for boot in range(3):
    r = scenario2(dict(files))
    for _ in range(6):
        s = tap(r)
        if "INIT OK" in s: break
    assert "INIT OK" in s, (boot,s)
    # app runs to z, confirm SKIPPED every time, then reboot:
    # carry whole FS except lsmod module presence (new runtime)
    files = {p:get(r,p) for p in (PF,PT,BIG,CNT,"/data/camapp_z6.fuse",
             "/data/z6_lsmod.txt")}
    files[PF]="z      \n"; files[PT]=NOZ6; files[BIG]=OLD_BIG
ok("3 boots, confirm skipped each time, all load", True)

# 16 UI text key: run shipping lua with mock lvgl, SCRIPT_PATH set
r = LuaRuntime(); r.globals().RES = RES; r.execute(PRELUDE)
r.execute(r"""
LABELS={}
local function obj()
  local o={}
  function o:Label(a) local l=obj(); l.args=a; LABELS[#LABELS+1]=l; return l end
  function o:set(a) self.lastset=a end
  function o:clear_flag() end function o:add_flag() end
  function o:onevent(e,f) self.cb=f end
  return o
end
package={loaded={}}
function require(x) return {
  Object=function(p,a) return obj() end,
  Label=function(p,a) local l=obj(); l.args=a; LABELS[#LABELS+1]=l; return l end,
  HOR_RES=function() return 336 end, VER_RES=function() return 480 end,
  OPA=function(x) return x end,
  FLAG={SCROLLABLE=1,CLICKABLE=2,EVENT_BUBBLE=3,GESTURE_BUBBLE=4},
  EVENT={SHORT_CLICKED=7}} end
SCRIPT_PATH="/data/"
""")
r.globals().SET(PF,"z      \n"); r.globals().SET(PT,NOZ6)
r.execute(LUA)
labs=r.globals().LABELS
a1=labs[1].args; a2=labs[2].args
ok("UI labels get text= (not tx)", a1.text=="Z6 CAM" and a2.text=="TAP HERE"
   and a1.tx is None and "STEP 1" in labs[1].lastset.text)

print(f"LUA MATRIX ALL PASS ({n} groups)")
