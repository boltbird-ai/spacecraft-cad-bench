import json
import sys

try:
    report = json.load(open(sys.argv[1]))
except (OSError, ValueError):
    report = {"passed": False, "checks": {}}
checks = report["checks"]
reward = {"reward": float(report["passed"]), "checks_passed": sum(checks.values()) / max(len(checks), 1)}
if report["passed"]:
    reward["mass_kg"] = report["mass_kg"]
    reward["frequency_hz"] = report["frequencies_hz"][0]
json.dump(reward, open(sys.argv[2], "w"))
