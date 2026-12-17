-- System overview annotations share the existing read-only sampler with Performance.
local view = {}
local at, snapshot
function view.install(read)
    local function data()
        local now=os.time()
        if at~=now then
            at=now
            local s=read()
            local ts=s.meta and tonumber(s.meta[2])
            snapshot=ts and ts<=now+3 and now-ts<=32 and s or nil
        end
        return snapshot
    end
    local function load(key)
        local s=data()
        return s and s.load[key] and tonumber(s.load[key][3])
    end
    function conky_stean_system_has(key)
        return load(key) and 1 or 0
    end
    function conky_stean_system_gpu_graph() return load("GPU") or 0 end
    function conky_stean_system_vram_graph() return load("VRAM") or 0 end
    function conky_stean_system_thermals()
        local s=data()
        if not s then return 'Thermals: waiting for current readings' end
        local labels={}
        for _,key in ipairs({'CPU','GPU','SSD'}) do
            local r=s.temp[key] or {}
            local value,limit=tonumber(r[3]),tonumber(r[4])
            local state=not value and 'unavailable' or
                (not limit and 'limit unknown' or
                (value>=limit and 'AT LIMIT' or (value>=limit-10 and 'NEAR LIMIT' or 'limit '..string.format('%.0f°C',limit))))
            labels[#labels+1]=key..' '..state
        end
        return table.concat(labels,'  ·  ')
    end
    function conky_stean_system_process(rank)
        local s=data()
        local pid=conky_parse('${top pid '..rank..'}'):match('%d+')
        local name
        if pid and s then
            for _,group in ipairs({'CPU','RSS','VRAM'}) do
                for _,row in ipairs(s.process[group]) do
                    if row[4]==pid then name=row[3]; break end
                end
                if name then break end
            end
        end
        local generic=conky_parse('${top name '..rank..'}'):match('^%s*(.-)%s*$')
        local clean=(name or generic or '—'):gsub('[^%w_.+ -]','_'):sub(1,35)
        if clean=='' then clean='—' end
        return pid and clean..'  #'..pid or clean
    end
end
return view
