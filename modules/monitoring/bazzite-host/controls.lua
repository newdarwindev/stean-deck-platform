-- Conky X11 coordinates are relative to this window. Only these regions act.
require 'cairo'
require 'cairo_xlib'

local boxes = {
    {x=11, w=133, icon='▶', text='Launch Stean Deck', action='launch'},
    {x=152, w=148, icon='↻', text='Relaunch Stean Deck', action='relaunch'},
}
local top, height = 9, 23

function conky_stean_host_buttons()
    if not conky_window then return end
    local surface = cairo_xlib_surface_create(conky_window.display, conky_window.drawable,
        conky_window.visual, conky_window.width, conky_window.height)
    local ctx = cairo_create(surface)
    for _, b in ipairs(boxes) do
        cairo_set_source_rgb(ctx, .13, .21, .30)
        cairo_rectangle(ctx, b.x, top, b.w, height)
        cairo_fill(ctx)
        cairo_select_font_face(ctx, 'Noto Sans', CAIRO_FONT_SLANT_NORMAL, CAIRO_FONT_WEIGHT_BOLD)
        cairo_set_font_size(ctx, 12)
        cairo_set_source_rgb(ctx, .45, .86, .92)
        cairo_move_to(ctx, b.x + 7, top + 15)
        cairo_show_text(ctx, b.icon)
        cairo_set_source_rgb(ctx, .87, .91, .95)
        cairo_move_to(ctx, b.x + 22, top + 15)
        cairo_show_text(ctx, b.text)
    end
    cairo_destroy(ctx)
    cairo_surface_destroy(surface)
end

function conky_stean_host_click(e)
    if not conky_window or e.type ~= 'button_down' or e.button ~= 'left' then return false end
    if type(e.y) ~= 'number' or type(e.x) ~= 'number' or e.y < top or e.y >= top + height then return false end
    for _, b in ipairs(boxes) do
        if e.x >= b.x and e.x < b.x + b.w then
            os.execute('/usr/bin/python3 "$HOME/.config/conky/stean-bazzite-host/controls.py" ' .. b.action .. ' </dev/null >/dev/null 2>&1 &')
            return true
        end
    end
    return false
end
