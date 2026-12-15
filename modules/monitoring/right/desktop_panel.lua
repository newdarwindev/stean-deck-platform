-- Keep the exact upstream Conky/Lua renderer. Supply only a private backing
-- surface so Xfce can tile, scroll and reflow its content at RDP widths.
require 'cairo'
local name = assert(os.getenv('STEAN_PANEL'))
local output = assert(os.getenv('XDG_RUNTIME_DIR')) .. '/' .. name .. '.png'
local width, height = table.unpack(({clock={508,774}, repos={1376,774}, kpi={1896,270}})[name])
local scale = name == 'clock' and 1.5 or 2
local w, h = math.floor(width * scale), math.floor(height * scale)
local surface = cairo_image_surface_create(CAIRO_FORMAT_ARGB32, w, h)
local env = setmetatable({
    conky_surface = function() return surface end,
    conky_window = {width=w, height=h},
}, {__index=_G})
local source = assert(os.getenv('CONKY_DIR')) .. '/kpi.lua'
assert(loadfile(source,'t',env))()

function conky_stean()
    env.conky_dashboard(name)
    assert(cairo_surface_write_to_png(surface, output .. '.tmp') == 0)
    assert(os.rename(output .. '.tmp', output))
    return 'FRAME ' .. name
end
