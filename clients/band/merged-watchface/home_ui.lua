
-- ===== Home restyle (design A): self-drawn cards only. The four
-- original callbacks below are attached unchanged to these objects;
-- no shell/file/loading/timer here.
-- Chinese text is pre-rendered images (hz_*.bin, home_text_images.py):
-- this host's lvgl.Font ignores name and
-- size entirely (bogus name / any size / BUILTIN_FONT.DEFAULT all the
-- same pointer, a Latin-only default), so Chinese Labels can only be
-- boxes.  ASCII (version, ">") stays Labels in TEXT_FONT, untouched.
MHZ_CARDS = {}
MHZ_IMGS = {}
local function mhz_obj(parent, x, y, w, h, color, radius)
    local o = lvgl.Object(parent, {
        x = x, y = y, w = w, h = h, bg_color = color,
        bg_opa = lvgl.OPA(100), border_width = 0,
        outline_width = 0, pad_all = 0
    })
    o:clear_flag(lvgl.FLAG.SCROLLABLE)
    if radius then pcall(function() o:set { radius = radius } end) end
    return o
end
local function mhz_label(parent, x, y, w, h, text, color)
    local l = parent:Label {
        x = x, y = y, w = w, h = h, text = text,
        text_color = color, border_width = 0, text_font = TEXT_FONT,
        text_align = lvgl.ALIGN.CENTER
    }
    pcall(function() l:clear_flag(lvgl.FLAG.CLICKABLE) end)
    return l
end
-- centre_w: if given, x is the left edge of a centre_w-wide slot and
-- the image is centred in it once its real width is known.
local function mhz_img(parent, x, y, name, centre_w)
    local im = parent:Image { src = imgPath(name), x = x, y = y }
    pcall(function() im:clear_flag(lvgl.FLAG.CLICKABLE) end)
    if centre_w then
        pcall(function()
            local w = im:get_img_size()
            if w and w > 0 then
                im:set { x = x + math.floor((centre_w - w) / 2) }
            end
        end)
    end
    MHZ_IMGS[name] = im
    return im
end
local function mhz_header(root)
    mhz_img(root, 18, 18, "hz_title")
    mhz_label(root, 262, 24, 56, 24, version, '#777c82')
    mhz_obj(root, 18, 56, 28, 4, 0xFFCC00, 2)
end
local function mhz_row(root, key, y, title_img, sub_img, dim)
    local c = mhz_obj(root, 14, y, 308, 56, dim and 0x171313 or 0x1A1C1E, 16)
    c:add_flag(lvgl.FLAG.CLICKABLE)
    c:add_flag(lvgl.FLAG.GESTURE_BUBBLE)
    local d = mhz_obj(c, 20, 24, 8, 8, dim and 0x8A5A52 or 0x9AA0A6, 4)
    pcall(function() d:clear_flag(lvgl.FLAG.CLICKABLE) end)
    mhz_img(c, 42, 16, title_img)
    mhz_img(c, 206, 17, sub_img, 86)
    MHZ_CARDS[key] = c
    return c
end
local function mhz_z6_card(root)
    local c = mhz_obj(root, 14, 68, 308, 82, 0x1E2022, 18)
    c:add_flag(lvgl.FLAG.CLICKABLE)
    c:add_flag(lvgl.FLAG.GESTURE_BUBBLE)
    local a = mhz_obj(c, 18, 15, 52, 52, 0x2E3033, 26)
    local b = mhz_obj(a, 7, 7, 38, 38, 0x0B0B0C, 19)
    mhz_obj(b, 11, 11, 16, 16, 0xFFCC00, 8)
    pcall(function() a:clear_flag(lvgl.FLAG.CLICKABLE) end)
    mhz_img(c, 88, 13, "hz_z6")
    mhz_img(c, 88, 50, "hz_z6sub")
    mhz_label(c, 278, 30, 24, 24, ">", '#777c82')
    MHZ_CARDS.z6 = c
    return c
end
