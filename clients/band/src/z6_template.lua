-- Z6 CAM loader page, m67 (camera REMOTE must be ON). The UI text key
-- must stay "text" (a minifier rename to tx once made labels show the
-- LVGL default Text; tools/lua_minify.py never renames it). No dead
-- states: INIT-OK marker with module absent, bad/missing files and tap
-- errors all show a code and have a manual tap path. On-device state
-- files stay /data/p40.* (compatibility contract, see z6cam.c). Top
-- level only reads two small files in pcall and draws UI: zero shell,
-- zero load. Loading happens only on the second explicit tap.
local ELF = nil
local ELF_LEN = 0
local resvia = 0
local P = "/data/z6cam.elf"
local T = "/data/z6cam.elf.tmp"
local LSMOD = "/data/z6_lsmod.txt"
local FUSE = "/data/camapp_z6.fuse"
local PFUSE = "/data/p40.fuse"
local PTXT = "/data/p40s.txt"
local pstage = "new"
local MARK_LOAD = "Z6 stage=LOAD\n"
local MARK_INIT = "Z6 stage=INIT-OK\n"
local MARK_CLEAR = "Z6 stage=CLEAR\n"
local taps = 0
local state = "start"
local status = "STEP 1"
local hint = "tap: prepare"
local extra = ""
local via = "tap: ?"
local ret_text = ""
local busy = false
local label = nil
local function read_all(path)
    local ok, d = pcall(function()
        local f = io.open(path, "rb")
        if not f then return nil end
        local s = f:read("*a")
        f:close()
        return s
    end)
    if ok then return d end
    return nil
end
local function write_file(path, text)
    return pcall(function()
        local f, fe = io.open(path, "wb")
        if not f then error("open: " .. tostring(fe)) end
        f:write(text)
        f:close()
    end)
end

local POK = {["0"]=1,z=1,x=1}
local PUP = {A=1,B=1,C=1,D=1,E=1,F=1,G=1,H=1,I=1,J=1,K=1,L=1}
local function probe_byte()
    local pf = read_all(PFUSE)
    if pf == nil then return nil end
    if #pf ~= 8 then return "?" end
    local c = string.sub(pf, 1, 1)
    if POK[c] or PUP[c] then return c end
    return "?"
end
local function init_state()
    local pc = probe_byte()
    pstage = pc or "new"
    if pc ~= nil and not POK[pc] then
        state = "plocked"
        status = "LOCKED PROBE " .. pc
        hint = "photo, no tap"
        extra = "tap: clear only"
        return
    end
    local mark = read_all(FUSE)
    if mark == MARK_INIT then
        state = "confirm"
        status = "CONFIRM\nstage INIT-OK"
        hint = "tap: check module"
        extra = "rebooted? photo"
    elseif mark ~= nil and mark ~= MARK_CLEAR then
        state = "locked"
        if mark == MARK_LOAD then
            status = "LOCKED\nstage LOAD"
        else
            status = "LOCKED\nstage ?"
        end
        hint = "photo, tap clear"
        extra = ""
    else
        state = "start"
        status = "STEP 1"
        hint = "tap: prepare"
        extra = "probe=" .. pstage
    end
end
local init_ok, init_err = pcall(init_state)
if not init_ok then
    state = "err"
    status = "ERR INIT"
    hint = "tap: retry"
    extra = string.sub(tostring(init_err), 1, 28)
end
local function render()
    local text = "Z6 CAM\n" .. via ..
        "\ntaps=" .. tostring(taps) ..
        "\n" .. status .. "\n" .. hint .. "\n" .. extra
        .. "\nREMOTE ON? check cam"
    print("[Z6] "..state.." "..status)
    if label then
        pcall(function() label:set { text = text } end)
    end
    return text
end
local function scan_lsmod()
    pcall(os.remove, LSMOD)
    pcall(os.execute, "lsmod > " .. LSMOD)
    local d = read_all(LSMOD)
    if not d then return nil, 0 end
    local fd, n, old = nil, 0, nil
    for line in (d .. "\n"):gmatch("(.-)\n") do
        line = string.gsub(line, "\r", "")
        if #line > 0 then
            n = n + 1
            if string.sub(line, 1, 6) == "z6cam " or line == "z6cam" then
                fd = string.sub(line, 1, 36)
            end
            if string.sub(line, 1, 7) == "p40loc " or line == "p40loc"
                    or string.sub(line, 1, 7) == "p41loc " or line == "p41loc"
                    or string.sub(line, 1, 7) == "p42loc " or line == "p42loc"
                    or string.sub(line, 1, 7) == "p43rem " or line == "p43rem"
                    or string.sub(line, 1, 7) == "p44rem " or line == "p44rem" then
                old = string.sub(line, 1, 36)
            end
        end
    end
    return fd, n, old
end
local function fail_prepare(why)
    state = "start"
    status = "FAIL " .. why
    hint = "tap: again"
end
local function u32le(d, i)
    return string.byte(d, i) + string.byte(d, i+1) * 256
        + string.byte(d, i+2) * 65536 + string.byte(d, i+3) * 16777216
end
local function bytesum(d)
    local sm = 0
    for i = 1, #d do sm = sm + string.byte(d, i) end
    return sm
end
local function read_resource()
    local paths = {}
    if SCRIPT_PATH ~= nil then
        paths[1] = SCRIPT_PATH .. "59.bin"
        paths[2] = SCRIPT_PATH .. "lua/59.bin"
        paths[3] = SCRIPT_PATH .. "/59.bin"
        paths[4] = SCRIPT_PATH .. "/lua/59.bin"
    end
    paths[#paths+1] = "/data/59.bin"
    local why = "nil"
    for i = 1, #paths do
        local d = read_all(paths[i])
        if d ~= nil then
            if #d ~= 31652 then why = "len" .. tostring(#d)
            elseif string.sub(d, 1, 4) ~= "Z6CR" then why = "magic"
            else resvia = i; return d end
        end
    end
    return nil, why
end
local function ensure_elf()
    if not ELF then
        local d, why = read_resource()
        if not d then return "RES " .. tostring(why) end
        ELF_LEN = u32le(d, 5)
        local esum = u32le(d, 9)
        local mlen = u32le(d, 13)
        local msum = u32le(d, 17)
        if ELF_LEN < 1000 or mlen ~= 4232 or 20 + ELF_LEN + mlen > 31652 then
            return "RES hdr"
        end
        local elf = string.sub(d, 21, 20 + ELF_LEN)
        local mat = string.sub(d, 21 + ELF_LEN, 20 + ELF_LEN + mlen)
        if string.sub(elf, 2, 4) ~= "ELF" or bytesum(elf) ~= esum then
            return "RES elf sum"
        end
        if bytesum(mat) ~= msum then return "RES mat sum" end
        if read_all("/data/p40mat.bin") ~= mat then
            local mok = write_file("/data/p40mat.bin", mat)
            if not mok or read_all("/data/p40mat.bin") ~= mat then
                return "mat write"
            end
        end
        ELF = elf
    end
    local cur = read_all(P)
    if cur == ELF then
        extra = "res" .. tostring(resvia) .. " OK " .. tostring(ELF_LEN)
        return nil
    end
    local ok, e = write_file(T, ELF)
    if not ok then return "write " .. tostring(e) end
    if read_all(T) ~= ELF then return "tmp verify" end
    if cur then
        local dok, dres = pcall(os.remove, P)
        if not dok or not dres then pcall(os.execute, "rm " .. P) end
    end
    local rok, rres = pcall(os.rename, T, P)
    if not rok or not rres then
        pcall(os.execute, "mv " .. T .. " " .. P)
    end
    if read_all(P) ~= ELF then return "final verify" end
    extra = "res" .. tostring(resvia) .. " verified"
    return nil
end
local function blank512()
    local blank = "        "
    for i = 1, 6 do blank = blank .. blank end
    return blank
end
local function rearm_files()
    local blank = blank512()
    local big = string.rep(blank, 24)
    local ok1 = write_file(PTXT, blank)
    local ok2 = write_file("/data/p40.txt", big)
    if not ok1 or not ok2 or read_all(PTXT) ~= blank
            or read_all("/data/p40.txt") ~= big then
        return false
    end
    local ok3 = write_file(PFUSE, "0      \n")
    return ok3 and probe_byte() == "0"
end
local function clear_mark()
    pcall(os.remove, FUSE)
    if read_all(FUSE) ~= nil then write_file(FUSE, MARK_CLEAR) end
    local m = read_all(FUSE)
    return m == nil or m == MARK_CLEAR
end
local function do_prepare()
    local found, n, old = scan_lsmod()
    if found then
        state = "done"
        status = "LOADED"
        hint = "list: Z6CAM"
        extra = found
        return
    end
    if n == 0 then fail_prepare("lsmod empty"); return end
    if old then fail_prepare("reboot first"); return end
    pcall(os.remove, "/data/camapp_v43.fuse")
    pcall(os.remove, "/data/camapp_v42.fuse")
    pcall(os.remove, "/data/camapp_v41.fuse")
    pcall(os.remove, "/data/camapp_v40.fuse")
    if read_all("/data/z6cam.id") == nil then
        write_file("/data/z6cam.id", string.rep(string.char(0), 20))
    end
    local err = ensure_elf()
    if err then fail_prepare(err); return end
    local pc = probe_byte()
    if pc ~= nil and not POK[pc] then init_state(); return end
    local reset = ""
    if pc == "x" then
        -- module absent (rebooted) but x = stopped mid-hazard:
        -- never auto-reset; photo first, manual clear only
        state = "plocked"
        status = "STOP x photo"
        hint = "photo first"
        extra = "tap clear only"
        return
    elseif pc == "z" then
        -- z = finished cleanly, and neither z6cam nor p40loc is
        -- in a non-empty lsmod, so the band has rebooted since:
        -- safe to re-arm. Blank last run's result files first and
        -- verify, fuse LAST, so a failed clear leaves z in place
        -- and the next tap retries. /data/p39cnt.bin never touched.
        if not rearm_files() then
            if probe_byte() ~= "z" then write_file(PFUSE, "z      \n") end
            fail_prepare("reset clear"); return
        end
        pc = "0"
        reset = " reset-z"
    end
    if pc == nil and read_all(PTXT) == nil then
        if not rearm_files() then fail_prepare("probe files"); return end
        pstage = "0"
    elseif pc == nil or read_all(PTXT) == nil or #read_all(PTXT) ~= 512 then
        state = "badfiles"
        status = "ERR FILES " .. tostring(pc)
        hint = "photo, tap clear"
        extra = "txt bad/missing"
        return
    else
        pstage = pc
    end
    extra = extra .. " probe=" .. pstage .. reset
    state = "prepared"
    status = "PREPARED"
    hint = "tap LOAD, WAIT"
end
local function do_load()
    local fok, e = write_file(FUSE, MARK_LOAD)
    if not fok or read_all(FUSE) ~= MARK_LOAD then
        status = "FAIL fuse"
        hint = "tap: LOAD again"
        extra = tostring(e)
        return
    end
    local ok, a, b, c = pcall(os.execute, "insmod " .. P .. " z6cam")
    ret_text = tostring(a) .. "," .. tostring(b) .. "," .. tostring(c)
    local mok = write_file(FUSE, MARK_INIT)
    state = "confirm"
    status = "INIT OK WAIT 5s"
    hint = "list, back, tap"
    extra = "ret " .. ret_text
    if not mok or read_all(FUSE) ~= MARK_INIT then
        extra = "MARK FAIL ret " .. ret_text
    end
end
local function do_check()
    local found, n, old = scan_lsmod()
    if found then
        local cok = clear_mark()
        state = "done"
        status = "LOADED OK"
        hint = "list: Z6CAM"
        extra = cok and found or "mark there"
    elseif n == 0 then
        status = "FAIL lsmod empty"
        hint = "tap again"
        extra = "ret " .. ret_text
    elseif old then
        status = "FAIL reboot first"
        hint = "old module there"
        extra = old
    else
        -- INIT-OK means insmod RETURNED (a crash during load leaves
        -- LOAD, still LOCKED). Module absent = rebooted since, or
        -- load did not take. Never a dead end: show it, manual tap
        -- clears only this marker, prepare re-checks everything.
        state = "initabsent"
        status = "INIT, MOD ABSENT"
        hint = "tap: clear mark"
        extra = "probe=" .. tostring(probe_byte())
    end
end
local function do_tap()
    taps = taps + 1
    if state == "plocked" or state == "badfiles" then
        if rearm_files() then
            init_state()
            extra = "cleared, tap"
        else
            status = "CLEAR FAIL"
            hint = "photo, tap again"
        end
    elseif state == "locked" or state == "initabsent" then
        if clear_mark() then
            init_state()
            extra = "mark cleared, tap"
        else
            status = "CLEAR FAIL"
            hint = "photo, tap again"
        end
    elseif state == "err" then
        init_state()
    elseif state == "start" then
        do_prepare()
    elseif state == "prepared" then
        do_load()
    elseif state == "confirm" then
        do_check()
    else
        local found = scan_lsmod()
        if found then
            status = "LOADED OK"
            hint = "list: Z6CAM"
            extra = found
        else
            state = "start"
            status = "NOT LOADED"
            hint = "tap: prepare"
            extra = ""
        end
    end
end
local function on_tap()
    if busy then return end
    busy = true
    local ok, err = pcall(do_tap)
    if not ok then
        state = "err"
        status = "TAP ERR"
        hint = "tap: retry"
        extra = string.sub(tostring(err), 1, 28)
    end
    busy = false
    render()
end
Z6_TAP = on_tap
Z6_RENDER = render
if SCRIPT_PATH ~= nil then
    local ui_ok, ui_err = pcall(function()
        local lvgl = require("lvgl")
        local root = lvgl.Object(nil, {
            w = lvgl.HOR_RES(),
            h = lvgl.VER_RES(),
            bg_color = 0,
            bg_opa = lvgl.OPA(100),
            border_width = 0,
            pad_all = 0,
        })
        pcall(function() root:clear_flag(lvgl.FLAG.SCROLLABLE) end)
        pcall(function() root:clear_flag(lvgl.FLAG.CLICKABLE) end)
        pcall(function() root:add_flag(lvgl.FLAG.EVENT_BUBBLE) end)
        local lok, lerr = pcall(function()
            label = root:Label { text = "Z6 CAM", x = 8, y = 36, w = 320 }
        end)
        if not lok then
            print("[Z6] label "..tostring(lerr))
            label = lvgl.Label(root,
                { text = "Z6 CAM", x = 8, y = 36, w = 320 })
        end
        pcall(function() label:set { text_color = 0xFFFFFF } end)
        pcall(function() label:clear_flag(lvgl.FLAG.CLICKABLE) end)
        local btn = lvgl.Object(root, {
            x = 48,
            y = 300,
            w = 240,
            h = 90,
            bg_color = 0x2255AA,
            bg_opa = lvgl.OPA(100),
            border_width = 0,
            pad_all = 0,
        })
        pcall(function() btn:clear_flag(lvgl.FLAG.SCROLLABLE) end)
        pcall(function() btn:add_flag(lvgl.FLAG.CLICKABLE) end)
        pcall(function() btn:add_flag(lvgl.FLAG.GESTURE_BUBBLE) end)
        pcall(function() btn:add_flag(lvgl.FLAG.EVENT_BUBBLE) end)
        local blabel = nil
        local bok = pcall(function()
            blabel = btn:Label { text = "TAP HERE", x = 76, y = 34, w = 160 }
        end)
        if not bok then
            pcall(function()
                blabel = lvgl.Label(btn,
                    { text = "TAP HERE", x = 76, y = 34, w = 160 })
            end)
        end
        if blabel then
            pcall(function() blabel:set { text_color = 0xFFFFFF } end)
            pcall(function() blabel:clear_flag(lvgl.FLAG.CLICKABLE) end)
        end
        local attached = false
        if type(lvgl.EVENT) == "table"
                and lvgl.EVENT.SHORT_CLICKED ~= nil then
            attached = pcall(function()
                btn:onevent(lvgl.EVENT.SHORT_CLICKED, on_tap)
            end)
            if attached then via = "tap: SHORT_CLICKED" end
        end
        if not attached then
            attached = pcall(function() btn:onClicked(on_tap) end)
            if attached then
                via = "tap: onClicked"
            else
                via = "tap: ATTACH FAIL"
            end
        end
        render()
    end)
    if not ui_ok then
        print("[Z6] UI "..tostring(ui_err))
    end
else
    print("[Z6] logic")
    render()
end
function ScreenStateChangedCB(pre, now, reason)
    if now == "ON" then pcall(render) end
end
