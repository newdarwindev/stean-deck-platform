"""Guest slot state for the Resources panel."""
from fleet import get, slots

try:
    print("Local fleet fixture")
    print(*slots(get("/snapshot")),sep="\n")
except (OSError,ValueError,KeyError):
    print("Local fleet fixture unavailable")
