"""Turn finished Harbor jobs into results/results.json, the one file the leaderboard page reads.

    python collect.py jobs/<job> [jobs/<job> ...]

Runs already in results.json are kept, and a run collected twice is replaced, so new models and
CAD systems only ever add rows.
"""

import argparse
import json
import shutil
import tomllib
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).parent
RESULTS = ROOT / "results/results.json"
DATASET = "NASA Text-to-Structure Design Challenge v0.56"


def read(trial):
    result = json.loads((trial / "result.json").read_text())
    config = result["config"]
    meta = tomllib.loads((Path(config["task"]["path"]) / "task.toml").read_text())["metadata"]
    agent, info = result.get("agent_result") or {}, result["agent_info"]
    timing = result.get("agent_execution") or {}
    report_path = trial / "verifier/report.json"
    report = json.loads(report_path.read_text()) if report_path.exists() else None
    error = (result.get("exception_info") or {}).get("exception_type")
    minutes = None
    if timing.get("started_at") and timing.get("finished_at"):
        start, end = (datetime.fromisoformat(timing[k].replace("Z", "+00:00")) for k in ("started_at", "finished_at"))
        minutes = round((end - start).total_seconds() / 60, 1)
    row = {
        "id": result["id"],
        "date": (result.get("finished_at") or "")[:10],
        "case": meta["case"],
        "system": meta["system"],
        "system_version": meta["system_version"],
        "model": (info.get("model_info") or {}).get("name") or info["name"],
        "agent": info["name"],
        "agent_version": info["version"],
        # A run counts once it was scored. Running out of time is a result; a broken sandbox is not.
        "valid": bool(result.get("verifier_result")) and error in (None, "AgentTimeoutError"),
        "timed_out": error == "AgentTimeoutError",
        "error": error,
        "passed": bool(report and report["passed"]),
        "checks": report["checks"] if report else {},
        "messages": report["messages"] if report else ["no design was saved"],
        "minutes": minutes,
        "cost_usd": agent.get("cost_usd"),
        "input_tokens": agent.get("n_input_tokens"),
        "output_tokens": agent.get("n_output_tokens"),
    }
    if report:
        row |= {
            "objective": report["objective"],
            "mass_kg": report.get("mass_kg"),
            "frequency_hz": (report.get("frequencies_hz") or [None])[0],
            "peak_stress_mpa": max((report.get("max_von_mises_mpa") or {0: None}).values()),
        }
    plan = trial / "artifacts/app/design.json"
    if plan.exists():
        try:
            row["manufacturing_method"] = str(json.loads(plan.read_text()).get("manufacturing_method"))[:80]
        except (ValueError, AttributeError):
            pass
    step = trial / "artifacts/app/design.step"
    if step.exists() and row["valid"]:
        design = f"designs/{row['case'].lower()}-{row['system']}-{row['model'].split('/')[-1]}-{row['id'][:8]}.step"
        (RESULTS.parent / "designs").mkdir(parents=True, exist_ok=True)
        shutil.copy(step, RESULTS.parent / design)
        row["design"] = design
    return row


def quality(row, best):
    """0 for a design that fails; otherwise how close it is to the best passing design for its case."""
    if not row["passed"]:
        return 0.0
    if row["objective"] == "minimize_mass":
        return best[row["case"]] / row["mass_kg"]
    return row["frequency_hz"] / best[row["case"]]


def requirements(case):
    """What the dataset asks of a design. It has no reference designs or results to compare with."""
    problem = json.loads((ROOT / "dataset/cases" / case / "problem.json").read_text())
    limits = problem["design_constraints"]
    return {
        "max_stress_mpa": round(problem["material"]["yield_strength (MPa)"] / limits["safety_factor"], 1),
        "min_frequency_hz": limits.get("min_natural_frequency (Hz)"),
        "max_mass_kg": limits.get("max_mass (kg)"),
    }


def leaderboard(runs):
    runs = [r for r in runs if r["valid"]]
    best = {}
    for r in runs:
        if r["passed"]:
            low = r["objective"] == "minimize_mass"
            value = r["mass_kg"] if low else r["frequency_hz"]
            best[r["case"]] = (min if low else max)(best.get(r["case"], value), value)
    table = []
    for model, system in sorted({(r["model"], r["system"]) for r in runs}):
        mine = [r for r in runs if (r["model"], r["system"]) == (model, system)]

        def mean(key):
            values = [r[key] for r in mine if r[key] is not None]
            return round(sum(values) / len(values), 3) if values else None

        table.append({
            "model": model,
            "system": system,
            "cases": len({r["case"] for r in mine}),
            "runs": len(mine),
            "passed": sum(r["passed"] for r in mine),
            "pass_rate": round(sum(r["passed"] for r in mine) / len(mine), 3),
            "score": round(100 * sum(quality(r, best) for r in mine) / len(mine), 1),
            "mean_cost_usd": mean("cost_usd"),
            "mean_minutes": mean("minutes"),
        })
    return sorted(table, key=lambda t: -t["score"])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("jobs", nargs="*", type=Path)
    args = parser.parse_args()
    runs = {r["id"]: r for r in json.loads(RESULTS.read_text())["runs"]} if RESULTS.exists() else {}
    for job in args.jobs:
        for path in sorted(job.glob("*/result.json")):
            row = read(path.parent)
            if row["agent"] != "oracle":
                runs[row["id"]] = row
    systems = {}
    for path in sorted((ROOT / "systems").glob("*/system.toml")):
        spec = tomllib.loads(path.read_text())
        systems[path.parent.name] = {k: spec[k] for k in ("name", "version", "url", "kernel")}
    cases = sorted(p.name for p in (ROOT / "dataset/cases").iterdir())
    ordered = sorted(runs.values(), key=lambda r: (r["case"], r["model"], r["system"], r["id"]))
    out = {
        "dataset": DATASET,
        "updated": datetime.now(timezone.utc).date().isoformat(),
        "cases": cases,
        "requirements": {case: requirements(case) for case in cases},
        "systems": systems,
        "leaderboard": leaderboard(ordered),
        "runs": ordered,
    }
    RESULTS.parent.mkdir(exist_ok=True)
    RESULTS.write_text(json.dumps(out, indent=1) + "\n")
    for row in out["leaderboard"]:
        print(f"{row['score']:6.1f}  {row['passed']}/{row['runs']} passed  {row['model']}  {row['system']}")


if __name__ == "__main__":
    main()
