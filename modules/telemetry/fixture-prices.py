"""Supply a synthetic catalog for the offline usage submission fixture."""

import json
import os
from pathlib import Path
import time

cache = Path(os.environ["XDG_CONFIG_HOME"]) / "tokscale/cache"
cache.mkdir(parents=True, exist_ok=True)
model = "stean-fixture-model"
price = {"input_cost_per_token": 0.000001, "output_cost_per_token": 0.000002}
for provider in ("litellm", "openrouter", "models-dev"):
    key = "openai/" + model if provider == "models-dev" else model
    target = cache / f"pricing-{provider}.json"
    temp = target.with_suffix(".new")
    temp.write_text(json.dumps({"timestamp": int(time.time()), "data": {key: price}}))
    temp.replace(target)
