"""Render live storage and SMART state for the left console."""

import time

from smart import status
from storage import GIB, STATE, read

storage = read(STATE / "storage.json", {})
volume = storage.get("volume")
if volume:
    print(f"Claims filesystem   {volume['filesystemFreeBytes'] / GIB:.1f} GiB free")
    pool = volume["thinPoolFreeBytes"]
    print(
        "Thin pool           "
        + ("unavailable" if pool is None else f"{pool / GIB:.1f} GiB free")
    )
    print(f"Shared capacity     {volume['availableBytes'] / GIB:.1f} GiB free")
    for level in ("urgent", "warning"):
        if storage[level]["active"]:
            print(f"Storage {level}")
            break
smart = status(read(STATE / "smart.json", {}), time.time())
for row in smart["devices"]:
    temp = row["temperatureC"]
    label = "stale" if smart["stale"] else row["status"]
    print(
        f"{row['device']} SMART   {label}" + ("" if temp is None else f" · {temp} °C")
    )
