-- Identical geometry drives rendering and X11 hit testing.
require 'cairo'
require 'cairo_xlib'
dofile(os.getenv('HOME') .. '/.config/conky/storage.lua')

local specs = {
    {text='Launch', hint='Open workstation', action='launch', rgb={.13,.62,.39}},
    {text='Relaunch', hint='Reopen window', action='relaunch', rgb={.39,.33,.75}},
    {text='Run Acceptance', hint='Refresh receipt', action='accept', rgb={.65,.36,.14}},
}
local function boxes(width)
    local w=math.floor((width-40)/3)
    local out={}
    for i,b in ipairs(specs) do
        out[i]={x=12+(i-1)*(w+8),w=w,text=b.text,hint=b.hint,action=b.action,rgb=b.rgb}
    end
    return out
end
local top, height = 10, 62
local pressed_at, pressed = 0, nil
local view = 0
local draw_performance = dofile(os.getenv('HOME') .. '/.config/conky/stean-bazzite-host/performance.lua')

function conky_stean_host_view()
    return view
end

local function label(ctx, text, x, y, size, bold)
    cairo_select_font_face(ctx, 'Noto Sans', CAIRO_FONT_SLANT_NORMAL,
        bold and CAIRO_FONT_WEIGHT_BOLD or CAIRO_FONT_WEIGHT_NORMAL)
    cairo_set_font_size(ctx, size)
    cairo_move_to(ctx, x, y)
    cairo_show_text(ctx, text)
end

local function icon(ctx, b)
    -- Draw emoji-style pictograms directly, independent of emoji font support.
    local x, y = b.x + 29, top + 31
    cairo_set_source_rgb(ctx, table.unpack(b.rgb))
    cairo_arc(ctx, x, y, 19, 0, 2*math.pi)
    cairo_fill(ctx)
    cairo_set_source_rgb(ctx, .98, .99, 1)
    if b.action == 'accept' then
        cairo_set_line_width(ctx, 3)
        cairo_move_to(ctx, x-7, y)
        cairo_line_to(ctx, x-2, y+6)
        cairo_line_to(ctx, x+8, y-6)
        cairo_stroke(ctx)
    elseif b.action == 'launch' then
        cairo_move_to(ctx, x-5, y-8)
        cairo_line_to(ctx, x+9, y)
        cairo_line_to(ctx, x-5, y+8)
        cairo_close_path(ctx)
        cairo_fill(ctx)
    else
        cairo_set_line_width(ctx, 2.8)
        cairo_arc(ctx, x, y, 8, -.53, 4.72)
        cairo_stroke(ctx)
        cairo_move_to(ctx, x+6, y-9)
        cairo_line_to(ctx, x+12, y-3)
        cairo_line_to(ctx, x+5, y)
        cairo_close_path(ctx)
        cairo_fill(ctx)
    end
end

function conky_stean_host_buttons()
    if not conky_window then return end
    local surface = cairo_xlib_surface_create(conky_window.display, conky_window.drawable,
        conky_window.visual, conky_window.width, conky_window.height)
    local ctx = cairo_create(surface)
    for _, b in ipairs(boxes(conky_window.width)) do
        local active = b.action == pressed and os.time() - pressed_at < 3
        if active then cairo_set_source_rgb(ctx, .27, .41, .55)
        else cairo_set_source_rgb(ctx, .14, .22, .31) end
        cairo_rectangle(ctx, b.x, top, b.w, height)
        cairo_fill(ctx)
        icon(ctx, b)
        cairo_set_source_rgb(ctx, .94, .96, .99)
        label(ctx, b.action == 'accept' and b.w < 160 and 'Run checks' or b.text, b.x + 51, top + 29, b.action == 'accept' and 13 or 18, true)
        cairo_set_source_rgb(ctx, .73, .83, .93)
        label(ctx, b.hint, b.x + 51, top + 48, b.action == 'accept' and 9 or 10, false)
    end
    for i, title in ipairs({'System overview', 'GPU & processes'}) do
        local x = 12 + (i - 1) * 201
        if view == i - 1 then cairo_set_source_rgb(ctx, .22, .36, .49)
        else cairo_set_source_rgb(ctx, .14, .22, .31) end
        cairo_rectangle(ctx, x, 78, 192, 23)
        cairo_fill(ctx)
        cairo_set_source_rgb(ctx, .9, .95, 1)
        label(ctx, title, x + 10, 94, 12, true)
    end
    if view == 1 then draw_performance(ctx, conky_window.width) end
    cairo_destroy(ctx)
    cairo_surface_destroy(surface)
end

function conky_stean_host_status()
    local path = os.getenv('XDG_RUNTIME_DIR')
    if not path then return 'Choose a Deck action.' end
    local f = io.open(path .. '/stean-bazzite-host-controls.status', 'r')
    if f then
        local line = f:read(250)
        local at = tonumber(f:read(1) or '')
        f:close()
        if line and line ~= '' then
            return line:gsub('[\r\n].*', ''):gsub('[$#{}]', '')
        end
    end
    if pressed and os.time() - pressed_at < 3 then return 'Checking Stean Deck…' end
    return 'Choose a Deck action.'
end

function conky_stean_host_click(e)
    if not conky_window or e.type ~= 'button_down' or e.button ~= 'left' then return false end
    if type(e.y) ~= 'number' or type(e.x) ~= 'number' then return false end
    if e.y >= 78 and e.y < 101 then
        if e.x >= 12 and e.x < 204 then view = 0; return true end
        if e.x >= 213 and e.x < 405 then view = 1; return true end
    end
    if e.y < top or e.y >= top + height then return false end
    for _, b in ipairs(boxes(conky_window.width)) do
        if e.x >= b.x and e.x < b.x + b.w then
            pressed_at, pressed = os.time(), b.action
            io.stderr:write('Stean Deck dashboard received ' .. b.action .. '\n')
            os.execute('/usr/bin/python3 "$HOME/.config/conky/stean-bazzite-host/controls.py" ' .. b.action .. ' </dev/null &')
            return true
        end
    end
    return false
end
