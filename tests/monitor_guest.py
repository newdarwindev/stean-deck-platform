import sys, time, threading

sys.path.insert(0, "/opt/stean/modules/monitoring/left")
from observations import Pane, Gtk

p = Pane()
p.hide()


def until(check):
    end = time.monotonic() + 25
    while time.monotonic() < end:
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        if check():
            return
        time.sleep(0.05)
    raise ValueError(
        dict(
            badge=p.badge.get_text(),
            catalog=p.catalog_status,
            discovered=len(p.records),
            pending=len(p.discovering),
            unavailable=len(p.unavailable),
            cached=len(p.cache),
        )
    )


key = ("archive", "fixture-history")
until(
    lambda: (
        key[1] in p.records.get(key[0], {}) and p.cache and "conversations" in p.records
    )
)
assert (
    p.records[key[0]][key[1]]["traces"]
    == p.records["conversations"]["fixture-history"]["traces"]
)
slow = threading.Event()
before = p.projects["conversations"].observations


def delayed(*args, **kw):
    slow.wait(15)
    return before(*args, **kw)


p.projects["conversations"].observations = delayed
p.request_refresh()
p.open_project(*key)
until(lambda: key in p.cache)
slow.set()
until(lambda: not p.inflight)
assert p.selection == key and all(r["projectId"] == "archive" for r in p.last_rows)
assert all("/project/archive/traces/" in r["_trace_url"] for r in p.last_rows)
rows = list(p.last_rows)
stamp = p.cache[key][1]


def unavailable(*a, **kw):
    raise ConnectionError()


p.projects["archive"].observations = unavailable
p.request_refresh()
until(lambda: p.current_status == "STALE")
assert rows == p.last_rows and stamp.strftime("%H:%M:%S") in p.updated.get_text()
assert "langfuse_pane" in sys.modules
assert sys.modules["langfuse_pane"].__file__.startswith("/opt/stean/packaged/")
p.quit()
p.connection.close()
print(
    "Scoped trace counts, late response isolation, stale rows and last-success timestamp verified"
)
