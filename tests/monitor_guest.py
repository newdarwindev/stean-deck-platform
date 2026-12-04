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
    raise ValueError(p.status.get_text())


key = ("archive", "fixture-history")
until(lambda: key in p.inventory and p.cache)
assert (
    p.inventory[key]["traces"]
    == p.inventory[("conversations", "fixture-history")]["traces"]
)
slow = threading.Event()
before = p.projects["conversations"].observations


def delayed(*args, **kw):
    slow.wait(15)
    return before(*args, **kw)


p.projects["conversations"].observations = delayed
p.refresh()
p.select(key)
until(lambda: key in p.cache)
slow.set()
until(lambda: not p.inflight)
assert p.selected == key and all(r["projectId"] == "archive" for r in p.last_rows)
assert all("/project/archive/traces/" in r["_trace_url"] for r in p.last_rows)
rows = list(p.last_rows)
stamp = p.cache[key][1]


def unavailable(*a, **kw):
    raise ConnectionError()


p.projects["archive"].observations = unavailable
p.refresh()
until(lambda: "STALE" in p.status.get_text())
assert rows == p.last_rows and stamp in p.status.get_text()
print(
    "Scoped trace counts, late response isolation, stale rows and last-success timestamp verified"
)
