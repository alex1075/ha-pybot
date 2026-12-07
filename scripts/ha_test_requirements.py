"""Prints the requirements HA pins for the integrations the tests load (hassil etc.)."""
import json, pathlib, homeassistant.components as c
base = pathlib.Path(c.__path__[0])
reqs = []
for name in ("conversation", "assist_pipeline"):
    reqs += json.loads((base / name / "manifest.json").read_text()).get("requirements", [])
print(" ".join(reqs))
