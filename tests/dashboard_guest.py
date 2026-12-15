"""Check actual local observations, verified joins and packaged dashboard output."""

from io import BytesIO
import sys
from pathlib import Path
import tempfile
import time
import cairo

sys.path.insert(0, "/opt/stean/modules/monitoring/right")
from fleet import get, slots, repository_text
from kpi_data import model
from conky_adapter import repo_snapshot, repo_stream, kpi_stream, frame, SIZES, package

data = get("/snapshot")
status = slots(data)
assert "assigned · Validation" in status[0] and "completed · Camera CI" in status[1]
assert status[2].endswith("unverified association") and "Integration" not in status[2]
view = repository_text(data)
assert all(
    s in view for s in ("2/3 checked", "stale", "601/2", "offline", "unregistered")
)
chart = model()
group = chart["runspindle"]["months"]["2026-12"]["groups"][0]
assert (group["n"], group["p50"], group["p90"], group["p95"]) == (3, 80, 96, 98)

now = time.time()
repos, h = repo_stream(repo_snapshot(data, now), now)
assert "Inventory unavailable" in repos and "stale" in repos
assert "Commit unavailable" in repos and "By push" in repos
assert 120 <= h <= 774
kpi = kpi_stream(chart)
assert all(
    label in kpi
    for label in (
        "+36",
        "−12",
        "6 passed",
        "p50 80 / p90 96 / p95 98",
        "7 / 10 eligible",
        "Local workflow receipt",
    )
)
assert "Waiting for GitHub" not in kpi
assert package().desktop.Processes().sample()[0] > 1
with tempfile.TemporaryDirectory() as directory:
    for kind, stream in (("repos", repos), ("kpi", kpi)):
        raw = frame(Path(directory), kind, stream)
        image = cairo.ImageSurface.create_from_png(BytesIO(raw))
        width, height = SIZES[kind]
        assert (image.get_width(), image.get_height()) == (width * 2, height * 2)
        assert len(set(bytes(image.get_data()))) > 32
print("Verified local fleet and pinned Conky chart renderers")
