-- Bazzite Control Center, adjacent to but independent of the right dashboard.
require 'cairo'
require 'cairo_xlib'
local colors={
    ink={.92,.96,1}, dim={.69,.79,.88}, blue={.39,.87,.94}, green={.38,.89,.66},
    amber={1,.76,.43}, tile={.08,.13,.20}, panel={.10,.16,.24}, soft={.18,.28,.40},
}
local runtime=os.getenv('XDG_RUNTIME_DIR')
local layout={}
local recent=""
local recent_at=0

local function color(ctx,c) cairo_set_source_rgb(ctx,table.unpack(c)) end
local function rect(ctx,x,y,w,h,c)
    color(ctx,c); cairo_rectangle(ctx,x,y,w,h); cairo_fill(ctx)
end
local function text(ctx,s,x,y,size,c,bold)
    color(ctx,c)
    cairo_select_font_face(ctx,'DejaVu Sans',CAIRO_FONT_SLANT_NORMAL,
        bold and CAIRO_FONT_WEIGHT_BOLD or CAIRO_FONT_WEIGHT_NORMAL)
    cairo_set_font_size(ctx,size); cairo_move_to(ctx,x,y); cairo_show_text(ctx,s)
end
local function data()
    local out={}
    if not runtime then return out end
    local f=io.open(runtime..'/stean-control-state','r')
    if f then
        for i=1,16 do
            local line=f:read('*l')
            if not line or #line > 100 then break end
            local k,v=line:match('^([a-z_]+)\t([^\r\n]+)$')
            if k then out[k]=v end
        end
        f:close()
    end
    if not tonumber(out.timestamp) or os.time()-tonumber(out.timestamp)>18 then
        return {}
    end
    return out
end
local function feedback()
    if not runtime then return 'Session runtime unavailable' end
    local f=io.open(runtime..'/stean-control-action','r')
    if not f then return 'No control changed.' end
    local s=f:read('*l'); f:close()
    return s and s:sub(1,100) or 'No control changed.'
end
local function button(ctx,x,y,w,h,title,action,tint)
    layout[#layout+1]={x=x,y=y,w=w,h=h,action=action}
    rect(ctx,x,y,w,h,recent==action and os.time()-recent_at<3 and colors.soft or colors.panel)
    rect(ctx,x,y,2,h,tint or colors.blue)
    text(ctx,title,x+10,y+h/2+4,12,colors.ink,true)
end
local function slider(ctx,x,y,w,v,action,tint)
    layout[#layout+1]={x=x,y=y-10,w=w,h=26,action=action,scale=true}
    rect(ctx,x,y,w,8,colors.soft)
    if v then
        local length=math.max(0,math.min(100,v))/100*w
        rect(ctx,x,y,length,8,tint)
        color(ctx,colors.ink)
        cairo_arc(ctx,x+length,y+4,7,0,2*math.pi)
        cairo_fill(ctx)
    end
end
local function mode(s)
    return s=='On' and colors.green or (s=='Off' and colors.dim or colors.amber)
end
function conky_stean_control_draw()
    if not conky_window then return end
    local s,owns
    if type(conky_surface)=='function' then s=conky_surface()
    else s=cairo_xlib_surface_create(conky_window.display,conky_window.drawable,
        conky_window.visual,conky_window.width,conky_window.height); owns=true end
    if not s then return end
    local ctx=cairo_create(s)
    local d=data(); layout={}
    local w=math.min(500,conky_window.width-32)
    local split=math.floor((w-8)/2)
    local x=16
    text(ctx,'BAZZITE  /  CONTROLS',x,26,12,colors.blue,true)
    text(ctx,'Control Center',x,53,21,colors.ink,true)
    button(ctx,x+w-96,34,96,28,'Refresh','sample',colors.blue)
    rect(ctx,x,68,w,1,colors.soft)

    text(ctx,'REMOTE ACCESS',x,92,11,colors.blue,true)
    for i,name in ipairs({'ssh','rdp'}) do
        local h=x+(i-1)*(split+8); local a=d[name] or 'Unavailable'
        rect(ctx,h,103,split,98,colors.tile)
        text(ctx,name:upper()..'  /  '..a,h+10,125,15,mode(a),true)
        local p=name=='ssh' and '22' or (d.rdp_port or 'n/a')
        local peers=d[name..'_peers'] or 'n/a'
        text(ctx,'Port '..p..'   /   peers '..peers,h+10,145,11,colors.dim)
        local bw=math.floor((split-27)/2)
        button(ctx,h+10,158,bw,30,'On',name..'-on',colors.green)
        button(ctx,h+16+bw,158,bw,30,'Off',name..'-off',colors.amber)
    end
    text(ctx,'Active peers are protected. No firewall or credential changes.',x,220,10,colors.dim)

    rect(ctx,x,234,w,1,colors.soft)
    text(ctx,'DISPLAY',x,257,11,colors.blue,true)
    text(ctx,'Screen '..(d.screen or 'unavailable'),x,283,16,mode(d.screen),true)
    button(ctx,x+w-166,263,166,31,d.screen=='Off' and 'Wake screen' or 'Turn screen off','screen',colors.amber)
    text(ctx,'Screen-toggle shortcut: '..(d.binding or 'unavailable'),x,308,11,colors.dim)
    local brightness=tonumber(d.brightness)
    text(ctx,'Backlight   '..(brightness and brightness..'%' or 'n/a'),x,335,15,colors.ink,true)
    slider(ctx,x+7,351,w-14,brightness,'brightness',colors.blue)
    button(ctx,x,375,split,31,'Minimum · nonzero','min',colors.blue)
    button(ctx,x+split+8,375,split,31,'Restore regular','normal',colors.green)

    rect(ctx,x,420,w,1,colors.soft)
    text(ctx,'AUDIO',x,444,11,colors.blue,true)
    local vol=tonumber(d.volume)
    local desc=vol and vol..'%' or 'n/a'
    if d.muted=='yes' then desc=desc..' · muted' end
    text(ctx,'Output volume   '..desc,x,469,15,colors.ink,true)
    slider(ctx,x+7,484,w-14,vol,'volume',colors.green)
    local third=math.floor((w-16)/3)
    button(ctx,x,509,third,31,'− 5%','vol-down',colors.blue)
    button(ctx,x+third+8,509,third,31,d.muted=='yes' and 'Unmute' or 'Mute','mute',colors.amber)
    button(ctx,x+2*(third+8),509,third,31,'+ 5%','vol-up',colors.green)
    rect(ctx,x,554,w,1,colors.soft)
    text(ctx,feedback(),x,575,10,colors.dim)
    cairo_destroy(ctx)
    if owns then cairo_surface_destroy(s) end
end
function conky_stean_control_click(e)
    if e.type~='button_down' or e.button~='left' or type(e.x)~='number' or type(e.y)~='number' then return false end
    for _,b in ipairs(layout) do
        if e.x>=b.x and e.x<b.x+b.w and e.y>=b.y and e.y<b.y+b.h then
            local v=b.scale and tostring(math.floor((e.x-b.x)*100/b.w+.5)) or ''
            recent,recent_at=b.action,os.time()
            io.stderr:write('Deck control requested: '..b.action..'\n')
            os.execute('/usr/bin/python3 "$HOME/.config/conky/stean-bazzite-control/panel.py" '..b.action..' '..v..' </dev/null &')
            return true
        end
    end
    return false
end
