
-- ===== Z6CAM entry (appended; home visuals restyled above
-- callbacks unchanged). At boot/display this only builds a hidden page and a
-- Z6 card: the v6 loader below is wrapped in Z6_START() and runs
-- for the first time only when the user taps the Z6 card. No shell,
-- no file access, no loading before that tap. Loader semantics are
-- v6 verbatim (prepare tap, then LOAD tap, fuse/stage marks,
-- LOCKED with manual clear only, deferred app-list add inside the
-- module); only its root object and label y were adapted to this
-- page, and its tap button was recoloured to the home grey
-- (asserted in build_merged_watchface.py).
local z6_ok, z6_err = pcall(function()
    local started = false
    local page = lvgl.Object(rootbase, {
        outline_width = 0, border_width = 0, pad_all = 0,
        bg_opa = lvgl.OPA(100), bg_color = 0,
        align = lvgl.ALIGN.CENTER, w = 336, h = 450
    })
    page:clear_flag(lvgl.FLAG.SCROLLABLE)
    page:add_flag(lvgl.FLAG.EVENT_BUBBLE)
    local back = lvgl.Object(page, {
        x = 6, y = 8, w = 96, h = 44,
        bg_color = 0x1E2022, bg_opa = lvgl.OPA(100),
        border_width = 0, outline_width = 0, pad_all = 0
    })
    back:clear_flag(lvgl.FLAG.SCROLLABLE)
    back:add_flag(lvgl.FLAG.CLICKABLE)
    back:add_flag(lvgl.FLAG.GESTURE_BUBBLE)
    pcall(function() back:set { radius = 22 } end)
    local kl = back:Label {
        w = 96, h = 40, x = 0, y = 6, text = "< Back",
        text_color = '#ffffff', bg_color = 0x1E2022, font_size = 24,
        border_width = 0, text_font = TEXT_FONT,
        text_align = lvgl.ALIGN.CENTER
    }
    pcall(function() kl:clear_flag(lvgl.FLAG.CLICKABLE) end)
    local function go_back()
        page:add_flag(lvgl.FLAG.HIDDEN)
        showPage(mainPage)
        print("[MHZ] z6 back")
    end
    back:onevent(lvgl.EVENT.SHORT_CLICKED, go_back)
    page:add_flag(lvgl.FLAG.HIDDEN)
    local cap = mhz_z6_card(mainPage)
    local function open_page()
        showPage(page)
        page:clear_flag(lvgl.FLAG.HIDDEN)
        print("[MHZ] z6 open")
        if not started then
            started = true
            Z6_PAGE = page
            local ok, err = pcall(Z6_START)
            if not ok then print("[MHZ] loader FAIL " .. tostring(err)) end
        elseif Z6_RENDER then
            pcall(Z6_RENDER)
        end
    end
    cap:onevent(lvgl.EVENT.SHORT_CLICKED, open_page)
    Z6_OPEN = open_page; Z6_BACK = go_back
    print("[MHZ] z6 entry ready")
end)
if not z6_ok then
    print("[MHZ] z6 entry FAIL " .. tostring(z6_err))
end
