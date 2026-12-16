"""Wait for Langfuse enrollment without inserting sample turns."""

from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "monitoring"))
from observations_api import FETCH_ERRORS, Project


if __name__ == "__main__":
    project = Project()
    for attempt in range(90):
        try:
            project.verify()
            break
        except FETCH_ERRORS:
            if attempt == 89:
                raise
            time.sleep(2)
