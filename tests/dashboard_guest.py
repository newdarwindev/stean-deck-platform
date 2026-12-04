"""Verify the local fixture inputs, identity joins and the rendered chart."""
import sys
sys.path.insert(0,"/opt/stean/modules/monitoring/right")
from fleet import get,slots,repository_text
from kpi_data import model
from kpi_chart import pixels

data=get("/snapshot")
status=slots(data)
assert "assigned · Validation" in status[0] and "completed · Camera CI" in status[1]
assert status[2].endswith("unverified association") and "Integration" not in status[2]
view=repository_text(data)
assert all(s in view for s in ("2/3 checked","stale","601/2","offline","unregistered"))
chart=model()
group=chart["runspindle"]["months"]["2026-12"]["groups"][0]
assert (group["n"],group["p50"],group["p90"],group["p95"])==(3,80,96,98)
rgb,w,h=pixels(chart)
assert len(rgb)==w*h*3 and len(set(rgb))>32
print("Local fleet and KPI evidence verified")
