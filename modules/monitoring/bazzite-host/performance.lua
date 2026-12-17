-- Vendor-neutral measured performance presentation for the physical Deck.
local P = {
    ink={.94,.97,1}, dim={.67,.76,.87}, rule={.21,.33,.45},
    card={.09,.15,.23}, raised={.12,.19,.29},
    cyan={.30,.86,.92}, violet={.70,.60,.99}, green={.34,.85,.67},
    amber={1,.74,.41}, red={1,.42,.50},
}

local function color(c, value, alpha)
    cairo_set_source_rgba(c, value[1], value[2], value[3], alpha or 1)
end

local function panel(c, x, y, w, h, fill)
    color(c, fill or P.card)
    cairo_rectangle(c, x, y, w, h)
    if fill then cairo_fill(c)
    else
        cairo_fill_preserve(c)
        color(c,P.rule)
        cairo_set_line_width(c,1)
        cairo_stroke(c)
    end
end

local function line(c, x, y, x2, y2, hue, alpha)
    color(c, hue, alpha)
    cairo_set_line_width(c, 1)
    cairo_move_to(c, x, y)
    cairo_line_to(c, x2, y2)
    cairo_stroke(c)
end

local function words(c, description, x, y, px, hue, bold, right)
    cairo_select_font_face(c, "DejaVu Sans", CAIRO_FONT_SLANT_NORMAL,
        bold and CAIRO_FONT_WEIGHT_BOLD or CAIRO_FONT_WEIGHT_NORMAL)
    cairo_set_font_size(c, px)
    if right then
        local ext = cairo_text_extents_t:create()
        cairo_text_extents(c, description, ext)
        x = x - ext.x_advance
    end
    color(c, hue or P.ink)
    cairo_move_to(c, x, y)
    cairo_show_text(c, description)
end

local function chart(c, history, x, y, w, h, low, high, hue)
    if not history or high <= low then return end
    for frac = .25, .75, .25 do
        line(c, x, y+h*frac, x+w, y+h*frac, P.rule, .65)
    end
    local last
    for i, v in ipairs(history) do
        v = tonumber(v)
        if v then
            -- Right-align partial samples to the same fixed five-minute time span.
            local px = x + w * (30-#history+i-1)/29
            local py = y+h*(1-math.max(0, math.min(1, (v-low)/(high-low))))
            if last then line(c, last[1], last[2], px, py, hue) end
            last = {px, py}
        else last = nil end
    end
    if last then
        color(c, hue)
        cairo_arc(c, last[1], last[2], 2.3, 0, 2*math.pi)
        cairo_fill(c)
    end
end

-- Invoke only the paired, reviewed Python telemetry reader. No runtime path
-- or cache content enters the command; the helper validates open descriptors.
local source = debug.getinfo(1, 'S').source
local asset_dir = assert(source:match('^@(.+)/performance%.lua$'), 'Expected a file-backed telemetry renderer')
local helper = "'" .. (asset_dir .. "/metrics.py"):gsub("'", "'\\''") .. "'"

local function empty()
    return {load={}, temp={}, history={}, process={VRAM={},CPU={},RSS={}}}
end

local function load_checked()
    local state = empty()
    local f = io.popen("/usr/bin/python3 -I " .. helper .. " --read-panel", "r")
    if not f then return state end
    for i=1,40 do
        local row = f:read("*l")
        if not row or #row > 512 then break end
        local a={}
        for v in (row .. "\t"):gmatch("(.-)\t") do a[#a+1]=v end
        if a[1] == "meta" then state.meta=a
        elseif a[1] == "host" then state.host=a
        elseif a[1] == "load" then state.load[a[2]]=a
        elseif a[1] == "temp" then state.temp[a[2]]=a
        elseif a[1] == "gpu-status" then state.gpu_status=a[2]
        elseif a[1] == "cpu-status" then state.cpu_status=a[2]
        elseif a[1] == "history" then
            local values={}
            for j=3,#a do values[#values+1]=a[j] end
            state.history[a[2]]=values
        elseif a[1] == "process" and state.process[a[2]] then
            local list=state.process[a[2]]
            if #list < 3 and tonumber(a[4]) and tonumber(a[5]) then list[#list+1]=a end
        end
    end
    local ok = f:close()
    return ok and state or empty()
end

-- Both tabs share the last checked snapshot, like the ten-second sampler.
-- No new bytes are consumed between checks. Drop failed/changed sources and
-- expired data rather than keeping the previous good snapshot on failure.
local MAX_AGE, READ_INTERVAL = 32, 8
local cached, checked_at, runtime_key
local function read()
    local runtime = os.getenv("XDG_RUNTIME_DIR")
    if not runtime or runtime:sub(1,1) ~= "/" then
        cached, checked_at, runtime_key = nil, nil, nil
        return empty()
    end
    local now = os.time()
    if not checked_at or runtime ~= runtime_key or now < checked_at
            or now - checked_at >= READ_INTERVAL then
        cached = load_checked()
        checked_at, runtime_key = now, runtime
    end
    local stamp = cached.meta and tonumber(cached.meta[2])
    if not stamp or stamp > now + 3 or now - stamp > MAX_AGE then
        local unavailable = empty()
        unavailable.expired = stamp ~= nil
        return unavailable
    end
    return cached
end

local function bytes(v)
    if not v then return "n/a" end
    if v >= 1073741824 then return string.format("%.2f GiB",v/1073741824) end
    return string.format("%.0f MiB",v/1048576)
end

local function draw(c, width, state)
    state=state or read()
    local left, available = 12, math.max(370,width-24)
    local ts=state.meta and tonumber(state.meta[2])
    local age=ts and math.max(0,os.time()-ts)
    local fresh=age and age <= 32
    local subtitle= fresh and string.format("%ss ago  /  %s processes",age,state.meta[3] or "?")
                   or ((ts or state.expired) and "STALE SAMPLE" or "WAITING FOR FIRST SAMPLE")
    words(c,"GPU & PROCESSES",left,202,14,P.ink,true)
    words(c,subtitle,left+available,202,11,fresh and P.dim or P.amber,false,true)
    line(c,left,218,left+available,218,P.rule)

    -- Four graphs in the original two-panel footprint.
    local cards={
        {"CPU","HOST CPU",P.green,"Whole host"},
        {"RAM","HOST RAM",P.amber},
        {"GPU","GPU ENGINE",P.cyan,"AMDGPU busy"},
        {"VRAM","VIDEO MEMORY",P.violet},
    }
    local card_width=(available-8)/2
    for j, card in ipairs(cards) do
        local key,title,hue,note=table.unpack(card)
        local x=left+((j-1)%2)*(card_width+8)
        local y=226+math.floor((j-1)/2)*57
        local row=fresh and state.load[key] or {}
        local v=tonumber(row[3])
        panel(c,x,y,card_width,52)
        panel(c,x,y,card_width,2,hue)
        words(c,title,x+10,y+16,10,hue,true)
        words(c,v and string.format("%.0f%%",v) or "n/a",x+card_width-10,y+17,14,P.ink,true,true)
        chart(c,fresh and state.history[key],x+10,y+23,card_width-20,14,0,100,hue)
        words(c,note or (bytes(tonumber(row[4])) .. " / " .. bytes(tonumber(row[5]))),
            x+10,y+47,9,P.dim)
        words(c,"5 MIN",x+card_width-10,y+47,8,P.dim,false,true)
    end

    local temp_width=(available-16)/3
    words(c,"THERMAL SENSORS",left,359,11,P.amber,true)
    words(c,"5 MIN  /  DRIVER LIMITS",left+available,359,9,P.dim,false,true)
    for j,key in ipairs({"CPU","GPU","SSD"}) do
        local x=left+(j-1)*(temp_width+8)
        local row=fresh and state.temp[key] or {}
        local v, limit=tonumber(row[3]),tonumber(row[4])
        local hue, hint=P.dim,"Limit unavailable"
        if not v then hint="Sensor unavailable"
        elseif limit then
            hue=v>=limit and P.red or (v>=limit-10 and P.amber or P.green)
            hint=(v>=limit and "LIMIT " or (v>=limit-10 and "NEAR " or "Limit ")) .. string.format("%.0f°C",limit)
        end
        panel(c,x,367,temp_width,86)
        words(c,key,x+10,384,10,P.dim,true)
        if row[5] and row[5]~="" then
            words(c,row[5],x+temp_width-10,384,9,P.dim,false,true)
        end
        words(c,v and string.format("%.0f°C",v) or "n/a",x+10,408,20,P.ink,true)
        words(c,hint,x+10,424,9,hue)
        chart(c,fresh and state.history[key.."temp"],x+10,430,temp_width-20,15,20,
              limit and math.max(limit,21) or 100,hue)
    end

    local groups = {
        {"VRAM","GPU RESIDENT VRAM","Readable AMD clients / ≥256 MiB",P.violet},
        {"CPU","CPU HOST SHARE","Across all logical CPUs",P.cyan},
        {"RSS","RAM RESIDENT SET","Per-process RSS",P.green},
    }
    for j,g in ipairs(groups) do
        local key,title,scope,hue=table.unpack(g)
        local y=465+(j-1)*79
        panel(c,left,y,available,73)
        panel(c,left,y,3,73,hue)
        words(c,title,left+12,y+17,11,hue,true)
        words(c,scope,left+available-10,y+17,9,P.dim,false,true)
        local data=fresh and state.process[key] or {}
        if #data==0 then
            local msg=not fresh and "Waiting for a fresh sample" or
                (key=="VRAM" and (state.gpu_status=="visible" and "No observed clients above cutoff" or "Per-process VRAM unavailable")) or
                (key=="CPU" and (state.cpu_status=="sampling" and "Collecting a second CPU sample" or "No measurable host CPU activity")) or
                "RSS unavailable"
            words(c,msg,left+12,y+43,12,P.dim)
        end
        for i,a in ipairs(data) do
            local baseline=y+18+i*16
            if i % 2 == 1 then panel(c,left+7,baseline-13,available-14,16,P.raised) end
            local v=tonumber(a[5])
            local amount=key=="VRAM" and bytes(v*1048576) or
                         (key=="RSS" and bytes(v) or string.format("%.1f%%",v))
            words(c,string.format("%02d",i),left+12,baseline,10,P.dim)
            words(c,a[3],left+38,baseline,12,P.ink,true)
            words(c,"PID "..a[4],left+available-115,baseline,10,P.dim,false,true)
            words(c,amount,left+available-12,baseline,12,hue,true,true)
        end
    end
    words(c,"Shared VRAM and RSS can be counted in more than one process.",left,710,9,P.dim)
end

return {draw=draw, read=read}
