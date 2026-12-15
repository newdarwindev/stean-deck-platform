-- Frozen offline input for the original Lua clock. Never read a live Conky
-- variable from a publishable frame. Fail closed on a newly requested field.
local samples = {
    ["tztime America/New_York %Z"]="EST", ["tztime Asia/Tbilisi %Z"]="+04",
    ["tztime America/New_York %H:%M"]="11:34", ["tztime Asia/Tbilisi %H:%M"]="20:34",
    ["tztime America/New_York %S"]="40", ["tztime Asia/Tbilisi %S"]="40",
    ["tztime America/New_York %A, %d %B %Y"]="Tuesday, 15 December 2026",
    ["tztime Asia/Tbilisi %A, %d %B %Y"]="Tuesday, 15 December 2026",
    ["cpu cpu0"]="24", ["loadavg 1"]="0.25", ["loadavg 2"]="0.10", ["loadavg 3"]="0.15",
    memperc="68", mem="1.5 GiB", memmax="2.2 GiB", memavail="688 MiB",
    diskio_read="1 MiB", diskio_write="8 KiB", nodename="right", kernel="demo",
    uptime_short="2h 18m"
}
local fake = setmetatable({}, {__index=_G})
fake._G=fake
fake.conky_parse=function(expr)
    return assert(samples[expr:sub(3,-2)], "Missing fixture field")
end
local path=assert(os.getenv('STEAN_ADAPTER'))
assert(loadfile(path,'t',fake))()
conky_stean=fake.conky_stean
