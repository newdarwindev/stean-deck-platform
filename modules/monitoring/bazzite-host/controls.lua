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
local tab_layout, action_layout
local performance = dofile(os.getenv('HOME') .. '/.config/conky/stean-bazzite-host/performance.lua')
local system = dofile(os.getenv('HOME') .. '/.config/conky/stean-bazzite-host/system.lua')
system.install(performance.read)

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
    local x, y = b.x + 27, top + 30
    cairo_set_source_rgb(ctx, table.unpack(b.rgb))
    cairo_arc(ctx, x, y, 16, 0, 2*math.pi)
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

local function shortcuts(ctx, width, bottom, toggle_available)
    -- On both tabs, the host shortcuts belong to the same action strip as
    -- Launch rather than below the fixed-height content and tabs.
    local y = top + height + 5
    if bottom-y < 23 or width < 394 then return end
    local span = math.floor((width - 32)/2)
    local function key(cap, x, w)
        cairo_set_source_rgb(ctx,.13,.21,.31)
        cairo_rectangle(ctx,x,y+3,w,18)
        cairo_fill_preserve(ctx)
        cairo_set_source_rgb(ctx,.35,.49,.64)
        cairo_set_line_width(ctx,1)
        cairo_stroke(ctx)
        cairo_set_source_rgb(ctx,.96,.98,1)
        label(ctx,cap,x+(cap == 'STEAM' and 5 or 6),y+16,10,true)
    end
    local routes = {
        {key='STEAM', width=48, action=toggle_available and 'Show / hide Workstation' or 'Workstation toggle unavailable', attribution='HOST'},
        {key='R1', width=25, action='Display on / off', attribution='HOST'},
    }
    for i, route in ipairs(routes) do
        local x=12+(i-1)*(span+8)
        cairo_set_source_rgb(ctx,.07,.11,.17)
        cairo_rectangle(ctx,x,y,span,23)
        cairo_fill(ctx)
        key('…',x+7,24)
        cairo_set_source_rgb(ctx,.66,.76,.85)
        label(ctx,'+',x+35,y+16,10,true)
        key(route.key,x+48,route.width)
        local action_x=x+57+route.width
        cairo_set_source_rgb(ctx,.88,.94,.99)
        local action = route.action
        if i==1 and not toggle_available and span < 270 then
            action = span >= 215 and 'Toggle unavailable' or 'Unavailable'
        end
        label(ctx,action,action_x,y+16,10,true)
        -- Static attribution is descriptive, never part of the hit map.
        if span >= 255 and (i==2 or toggle_available) then
            cairo_set_source_rgb(ctx,.59,.76,.88)
            label(ctx,route.attribution,x+span-34,y+16,8,true)
        end
    end
end

function conky_stean_host_buttons()
    if not conky_window then return end
    local surface, owns_surface
    if type(conky_surface) == 'function' then surface=conky_surface()
    else
        surface=cairo_xlib_surface_create(conky_window.display, conky_window.drawable,
            conky_window.visual, conky_window.width, conky_window.height)
        owns_surface=true
    end
    if not surface then return end
    local ctx = cairo_create(surface)
    action_layout=boxes(conky_window.width)
    for _, b in ipairs(action_layout) do
        local active = b.action == pressed and os.time() - pressed_at < 3
        if active then cairo_set_source_rgb(ctx, .18, .30, .43)
        else cairo_set_source_rgb(ctx, .09, .15, .23) end
        cairo_rectangle(ctx, b.x+.5, top+.5, b.w-1, height-1)
        cairo_fill_preserve(ctx)
        cairo_set_source_rgb(ctx,.21,.33,.45)
        cairo_set_line_width(ctx,1)
        cairo_stroke(ctx)
        cairo_set_source_rgb(ctx,table.unpack(b.rgb))
        cairo_rectangle(ctx,b.x+1,top+1,2,height-2)
        cairo_fill(ctx)
        icon(ctx, b)
        cairo_set_source_rgb(ctx, .94, .96, .99)
        label(ctx, b.action == 'accept' and b.w < 160 and 'Run checks' or b.text, b.x + 49, top + 27, b.action == 'accept' and 12 or 14, true)
        cairo_set_source_rgb(ctx, .73, .83, .93)
        label(ctx, b.hint, b.x + 49, top + 44, 10, false)
    end
    local state=performance.read()
    -- Anchor inside Deck's usable height: XWayland can report the untrimmed
    -- Conky layout during a redraw, beyond the visible physical window.
    local y=math.min(704,conky_window.height-38)
    local span=math.floor((conky_window.width-32)/2)
    local function percent(raw)
        local n=tonumber(raw)
        return n and string.format('%.0f%%',n) or 'n/a'
    end
    tab_layout={y=y,span=span}
    local gpu, temp, cpu, ram
    if state.meta and tonumber(state.meta[2]) and os.time()-tonumber(state.meta[2]) <= 32 then
        gpu=state.load.GPU and state.load.GPU[3]
        temp=state.temp.GPU and tonumber(state.temp.GPU[3])
        cpu=state.host and state.host[2]
        ram=state.host and state.host[3]
    end
    local tabs={
        {'System overview', 'CPU '..percent(cpu)..'    RAM '..percent(ram)},
        {'GPU & processes', 'GPU '..percent(gpu)..'    '..(temp and string.format('%.0f°C',temp) or 'Temp n/a')},
    }
    for i,tab in ipairs(tabs) do
        local x=12+(i-1)*(span+8)
        if view == i-1 then cairo_set_source_rgb(ctx,.12,.25,.38)
        else cairo_set_source_rgb(ctx,.09,.15,.23) end
        cairo_rectangle(ctx,x+.5,y+.5,span-1,31)
        cairo_fill_preserve(ctx)
        cairo_set_source_rgb(ctx,.21,.33,.45)
        cairo_set_line_width(ctx,1)
        cairo_stroke(ctx)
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
    if view == 1 then
        cairo_save(ctx)
        cairo_translate(ctx,0,-24)
        performance.draw(ctx, conky_window.width, state)
        cairo_restore(ctx)
    end
    shortcuts(ctx, conky_window.width, conky_window.height,
        state.meta and tonumber(state.meta[2]) and os.time()-tonumber(state.meta[2]) <= 32
        and state.deck_toggle == 'available')
    cairo_destroy(ctx)
    if owns_surface then cairo_surface_destroy(surface) end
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
    if e.type ~= 'button_down' or e.button ~= 'left' then return false end
    if type(e.y) ~= 'number' or type(e.x) ~= 'number' then return false end
    if tab_layout and e.y >= tab_layout.y and e.y < tab_layout.y+32 then
        local span=tab_layout.span
        if e.x >= 12 and e.x < 12+span then
            view=0; io.stderr:write('Stean Deck view: System overview\n'); return true
        end
        if e.x >= 20+span and e.x < 20+2*span then
            view=1; io.stderr:write('Stean Deck view: GPU and processes\n'); return true
        end
    end
    if e.y < top or e.y >= top + height then return false end
    for _, b in ipairs(action_layout or {}) do
        if e.x >= b.x and e.x < b.x + b.w then
            pressed_at, pressed = os.time(), b.action
            io.stderr:write('Stean Deck dashboard received ' .. b.action .. '\n')
            os.execute('/usr/bin/python3 "$HOME/.config/conky/stean-bazzite-host/controls.py" ' .. b.action .. ' </dev/null &')
            return true
        end
    end
    return false
end
