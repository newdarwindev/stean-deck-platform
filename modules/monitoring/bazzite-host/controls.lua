-- Identical geometry drives rendering and X11 hit testing.
require 'cairo'
require 'cairo_xlib'
dofile(os.getenv('HOME') .. '/.config/conky/storage.lua')

local view = 0
local tab_layout
-- Resolve siblings from the same immutable generation loaded by Conky.
local source = debug.getinfo(1, 'S').source
local asset_dir = assert(source:match('^@(.+)/controls%.lua$'), 'Expected a file-backed telemetry renderer')
local performance = dofile(asset_dir .. '/performance.lua')
local system = dofile(asset_dir .. '/system.lua')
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
    cairo_set_source_rgb(ctx,.88,.94,.99)
    label(ctx,'BAZZITE  /  HOST TELEMETRY',12,23,14,true)
    cairo_set_source_rgb(ctx,.62,.76,.88)
    label(ctx,'Physical system   •   Live samples',12,42,10,false)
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
    cairo_destroy(ctx)
    if owns_surface then cairo_surface_destroy(surface) end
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
    return false
end
