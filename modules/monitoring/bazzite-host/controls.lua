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
local performance = dofile(os.getenv('HOME') .. '/.config/conky/stean-bazzite-host/performance.lua')

function conky_stean_host_view()
    return view
end

local function label(ctx, text, x, y, size, bold)
    cairo_select_font_face(ctx, 'DejaVu Sans', CAIRO_FONT_SLANT_NORMAL,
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
    local state=performance.read()
    if view == 1 then
        cairo_save(ctx)
        cairo_translate(ctx,0,-24)
        performance.draw(ctx, conky_window.width, state)
        cairo_restore(ctx)
    end
    local y=conky_window.height-38
    local span=math.floor((conky_window.width-32)/2)
    local function percent(raw)
        local n=tonumber(raw)
        return n and string.format('%.0f%%',n) or 'n/a'
    end
    local gpu, temp
    if state.meta and tonumber(state.meta[2]) and os.time()-tonumber(state.meta[2]) <= 32 then
        gpu=state.load.GPU and state.load.GPU[3]
        temp=state.temp.GPU and tonumber(state.temp.GPU[3])
    end
    local tabs={
        {'System overview', 'CPU '..percent(conky_parse('${cpu cpu0}'))..'    RAM '..percent(conky_parse('${memperc}'))},
        {'GPU & processes', 'GPU '..percent(gpu)..'    '..(temp and string.format('%.0f°C',temp) or 'Temp n/a')},
    }
    for i,tab in ipairs(tabs) do
        local x=12+(i-1)*(span+8)
        if view == i-1 then cairo_set_source_rgb(ctx,.18,.34,.48)
        else cairo_set_source_rgb(ctx,.11,.19,.28) end
        cairo_rectangle(ctx,x,y,span,32)
        cairo_fill(ctx)
        if view == i-1 then
            cairo_set_source_rgb(ctx,.36,.87,.93)
            cairo_rectangle(ctx,x,y,span,2)
            cairo_fill(ctx)
        end
        cairo_set_source_rgb(ctx,.94,.97,1)
        label(ctx,tab[1],x+10,y+14,11,true)
        cairo_set_source_rgb(ctx,.73,.9,.97)
        label(ctx,tab[2],x+10,y+27,10,false)
    end
    cairo_destroy(ctx)
    cairo_surface_destroy(surface)
end

function conky_stean_host_status()
    local path = os.getenv('XDG_RUNTIME_DIR')
    if not path then return 'Choose a Deck action.' end
    local f = io.open(path .. '/stean-bazzite-host-controls.status', 'r')
    if f then
        local line = f:read(250)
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
    local ty=conky_window.height-38
    local span=math.floor((conky_window.width-32)/2)
    if e.y >= ty and e.y < ty+32 then
        if e.x >= 12 and e.x < 12+span then view=0; return true end
        if e.x >= 20+span and e.x < 20+2*span then view=1; return true end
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
