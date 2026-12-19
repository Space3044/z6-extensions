-- Host mock (lua5.4 tests/test_home.lua): home_ui cards + addon (loader must stay inert until tap)
local objs={}
local function newobj(kind,parent,props)
  local o={kind=kind,parent=parent,props=props or {},flags={},events={}}
  objs[#objs+1]=o
  function o:clear_flag(f) self.flags[f]=nil end
  function o:add_flag(f) self.flags[f]=true end
  function o:set(t) for k,v in pairs(t) do self.props[k]=v end end
  function o:onevent(c,fn) self.events[c]=fn end
  function o:Label(t) return newobj("label",self,t) end
  function o:Image(t) local i=newobj("image",self,t)
    function i:get_img_size() return 72,22 end; return i end
  return o
end
lvgl={FLAG={HIDDEN="H",SCROLLABLE="S",CLICKABLE="C",EVENT_BUBBLE="E",GESTURE_BUBBLE="G"},
 EVENT={SHORT_CLICKED="SC"}, ALIGN={CENTER=1}}
function lvgl.OPA(n) return n end
function lvgl.Object(p,t) return newobj("obj",p,t) end
function lvgl.Font(f,s) error("lvgl.Font must not be used: host ignores it") end
function imgPath(n) return n..".bin" end
rootbase=newobj("root",nil,{}); mainPage=newobj("main",rootbase,{w=336,h=450})
TEXT_FONT="F22"; isS3=false; version='v1.7'
local shown
function showPage(wd) shown=wd; if wd==mainPage then mainPage:clear_flag("H") else mainPage:add_flag("H") end end
local starts=0
function Z6_START() starts=starts+1; assert(Z6_PAGE~=nil) end
-- home_ui declares locals; load it in same chunk as the card calls + addon
local here=arg[0]:match("^(.*)/[^/]*$") or "."
local function rd(p) local f=assert(io.open(p)); local s=f:read("*a"); f:close(); return s end
local chunk=rd(here.."/../merged-watchface/home_ui.lua")..[[
mhz_header(mainPage)
local bindNew = mhz_row(mainPage, "rebind", 356, "hz_reb", "hz_reb_s", true)
local apps = mhz_row(mainPage, "apps", 164, "hz_apps", "hz_apps_s")
local df = mhz_row(mainPage, "storage", 228, "hz_stor", "hz_stor_s")
local ls = mhz_row(mainPage, "clean", 292, "hz_clean", "hz_clean_s")
for k,o in pairs(MHZ_CARDS) do o:onevent(lvgl.EVENT.SHORT_CLICKED, function() end) end
]]..rd(here.."/../merged-watchface/z6_page_addon_head.lua")
assert(load(chunk))()
assert(starts==0,"loader must not run at load")
local expect={z6={14,68,308,82},apps={14,164,308,56},storage={14,228,308,56},
              clean={14,292,308,56},rebind={14,356,308,56}}
for k,e in pairs(expect) do local o=MHZ_CARDS[k]; assert(o,k)
  assert(o.props.x==e[1] and o.props.y==e[2] and o.props.w==e[3] and o.props.h==e[4],k)
  assert(o.props.y+o.props.h<=450,k.." fits 450"); assert(o.events.SC,k.." clickable") end
MHZ_CARDS.z6.events.SC(); assert(starts==1 and mainPage.flags.H)
Z6_BACK(); assert(not mainPage.flags.H)
MHZ_CARDS.z6.events.SC(); assert(starts==1,"reopen does not re-run loader")
local nimg=0; for k,o in pairs(MHZ_IMGS) do nimg=nimg+1
  assert(o.props.src==k..".bin",k); assert(not o.flags.C,k.." not clickable") end
assert(nimg==11,"11 text images, got "..nimg)
assert(MHZ_IMGS.hz_apps_s.props.x==206+7,"sub centred in 86 slot")
print("HOST HOME TEST PASS: 5 cards in 336x450, inert at load, start once")
