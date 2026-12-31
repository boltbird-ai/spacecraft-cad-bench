"""Write tasks/<case>-<system>/ for every case and CAD system, in Harbor's task format.

    python make_tasks.py            # everything
    python make_tasks.py --cases A29 --systems solidcraft
"""

import argparse
import json
import shutil
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT / "grader"))
from bracketcheck.problem import load_problem  # noqa: E402

AGENT_MINUTES = 45
# The agent may reach its own model and nothing else.
MODEL_HOSTS = [
    "api.anthropic.com", "platform.claude.com", "claude.ai",
    "api.openai.com", "chatgpt.com", "auth.openai.com",
    "generativelanguage.googleapis.com", "api.x.ai",
]
GOALS = {
    "minimize_mass": "the lightest bracket that meets every requirement.",
    "maximize_stiffness": "the highest first natural frequency, within the mass limit.",
}


def instruction(problem, system):
    def row(f, holds):
        at, into = (", ".join(f"{v:.4g}" if k else f"{v:.3f}" for v in vec + 0.0) for k, vec in ((0, f.at), (1, f.into)))
        kind = "threaded" if f.threaded else "clearance"
        return f"| {f.name} | {holds} | {f.size} | {kind} | {f.hole:.3f} | {f.head:.2f} | ({at}) | ({into}) |"

    rows = [row(f, "structure (fixed)") for f in problem.fixed]
    rows += [row(f, f"{load.name}, {load.mass:g} kg") for load in problem.loads for f in load.fasteners]
    return (ROOT / "templates/instruction.md").read_text().format(
        case=problem.id,
        goal=GOALS[problem.objective],
        safety=problem.safety_factor,
        yield_mpa=problem.yield_strength,
        frequency=f" The first natural frequency is at least {problem.min_frequency:g} Hz." if problem.min_frequency else "",
        mass=f" The bracket weighs at most {problem.max_mass:g} kg." if problem.max_mass else "",
        fasteners="\n".join(rows),
        system=system["prompt"],
        minutes=AGENT_MINUTES,
    )


def task_toml(case, key, system):
    servers = "".join(
        f"\n[[environment.mcp_servers]]\n" + "".join(f"{k} = {json.dumps(v)}\n" for k, v in s.items())
        for s in system.get("mcp_servers", [])
    )
    return f"""schema_version = "1.4"
artifacts = ["/app/design.step", "/app/design.json"]

[task]
name = "boltbird-ai/spacecraft-cad-{case.lower()}-{key}"
description = "NASA Text-to-Structure case {case}, designed with {system['name']}."
keywords = ["cad", "structures", "spacecraft"]

[metadata]
case = "{case}"
system = "{key}"
system_version = "{system['version']}"

[agent]
timeout_sec = {AGENT_MINUTES * 60}
network_mode = "allowlist"
allowed_hosts = {json.dumps(MODEL_HOSTS)}

[verifier]
timeout_sec = 1800
environment_mode = "separate"

[verifier.environment]
network_mode = "no-network"
build_timeout_sec = 1800
cpus = 4
memory_mb = 16384

[environment]
network_mode = "public"
build_timeout_sec = 1800
cpus = 4
memory_mb = 16384
workdir = "/app"
skills_dir = "/skills"
{servers}"""


def write(case_dir, key, system, out):
    case = case_dir.name
    task = out / f"{case.lower()}-{key}"
    shutil.rmtree(task, ignore_errors=True)
    env, tests = task / "environment", task / "tests"
    ignore = shutil.ignore_patterns("__pycache__", "*.egg-info", "build")
    for place in (env, tests):
        shutil.copytree(ROOT / "grader", place / "grader", ignore=ignore)
        shutil.copytree(case_dir, place / "case")
    shutil.copy(ROOT / "dataset/rules.md", env / "case")
    shutil.copytree(ROOT / "systems" / key, env / "system", ignore=shutil.ignore_patterns("Dockerfile", "system.toml"))
    base = (ROOT / "templates/base.Dockerfile").read_text()
    (env / "Dockerfile").write_text(base + (ROOT / "systems" / key / "Dockerfile").read_text() + "WORKDIR /app\nCOPY case/ /app/\n")
    (tests / "Dockerfile").write_text(base + (ROOT / "templates/verifier.Dockerfile").read_text())
    for name in ("test.sh", "reward.py"):
        shutil.copy(ROOT / "templates" / name, tests)
    (tests / "test.sh").chmod(0o755)
    (task / "instruction.md").write_text(instruction(load_problem(case_dir / "problem.json"), system))
    (task / "task.toml").write_text(task_toml(case, key, system))
    # Cases with a reference design get an oracle solution, to test the plumbing without a model.
    reference = ROOT / "tests" / f"reference_{case.lower()}.py"
    if reference.exists():
        (task / "solution").mkdir()
        shutil.copy(reference, task / "solution/reference.py")
        (task / "solution/solve.sh").write_text("#!/bin/bash\n/opt/check/bin/python /solution/reference.py /app/design.step\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--cases", nargs="*")
    parser.add_argument("--systems", nargs="*")
    parser.add_argument("--out", type=Path, default=ROOT / "tasks")
    args = parser.parse_args()
    cases = [d for d in sorted((ROOT / "dataset/cases").iterdir()) if not args.cases or d.name in args.cases]
    systems = [d for d in sorted((ROOT / "systems").iterdir()) if not args.systems or d.name in args.systems]
    for system in systems:
        spec = tomllib.loads((system / "system.toml").read_text())
        for case in cases:
            write(case, system.name, spec, args.out)
    print(f"{len(cases) * len(systems)} tasks in {args.out}")


if __name__ == "__main__":
    main()
