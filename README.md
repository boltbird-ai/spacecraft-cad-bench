# Spacecraft CAD Benchmark

Can an AI model design a real spacecraft bracket, and does the CAD system it works in matter?

![Problem A44, designed by Claude Opus 5.6: a 4.2 g frame, colored by measured stress](results/renders/hero.webp)

**[See the results](https://www.boltbird.ai/benchmarks/spacecraft)** · **[Read the story](https://www.boltbird.ai/blog/spacecraft-cad-benchmark)**

Each task is one of the 18 bracket problems in NASA's
[Text-to-Structure Design Challenge](https://github.com/nasa/T2S) (dataset v0.56, CC0). A coding agent
gets the problem, one CAD system and 45 minutes in a sandbox, and must save a STEP file. A checker then
measures the design: strength, vibration, buckling, mass, keep-outs, bolt holes and access for tools.

This is an independent benchmark by [Boltbird](https://www.boltbird.ai). NASA did not make, review or
endorse it, and these results are not entries on NASA's own leaderboard.

## Results so far

Three of the 18 problems, one run each. All 12 designs passed.

| Model | CAD system | Score | A15, stiffest | A44, lightest | A68, lightest | Average cost* |
| --- | --- | --- | --- | --- | --- | --- |
| Claude Opus 5.6 | SolidCraft | **98** | 328 Hz | 4.4 g | **43.6 g** | $4.87 |
| Claude Opus 5.6 | text-to-cad | 93 | **331 Hz** | **4.2 g** | 54.4 g | $3.15 |
| Claude Sonnet 5.6 | text-to-cad | 52 | 246 Hz | 6.2 g | 334 g | $1.00 |
| Claude Sonnet 5.6 | SolidCraft | 46 | 155 Hz | 7.5 g | 122 g | $1.34 |

\* Tokens per run at the model's list price, as the agent reports it.

One run each cannot separate the two CAD systems. On A68, a mesh limit in the checker then in use
(0.3.0) rejected lighter designs that Sonnet tried in text-to-cad, so 334 g is heavier than it might
have been. Version 0.3.1 raises that limit and gives the same numbers for these 12 designs. Everything is
measured in simulation. Nothing has been built or tested.

Every design is in [`results/designs`](results/designs) as a STEP file, and every run in
[`results/results.json`](results/results.json).

| Claude Opus 5.6, SolidCraft: 43.6 g | Claude Sonnet 5.6, SolidCraft: 122 g |
| --- | --- |
| ![Frame of thin lattice arms](results/renders/a68-solidcraft-claude-opus-5-6-3ba22165.webp) | ![Frame of plain straight bars](results/renders/a68-solidcraft-claude-sonnet-5-6-0de6c7a9.webp) |

*Problem A68: hold a 1 kg unit 41 cm from its mounting bolts.*

## What this adds to NASA's release

NASA published problems for people to solve. This repository turns them into a test for AI models.

| | NASA's challenge | This benchmark |
| --- | --- | --- |
| Question | Who has the best design for each bracket? | Which model and CAD system design best? |
| Who takes part | Anyone, with any method | AI agents working alone |
| Conditions | No deadline | Same prompt, 45 minutes, same machine |
| Checking | NASA re-runs each submission in its own model | An open checker anyone can run |
| Buckling | Optional extra credit | Required |
| Thin walls | No fixed minimum | 1 mm minimum |
| Cost and time | Not recorded | Recorded for every run |

The last rules came from experience. In our first sample, all four designs passed with bars as thin as
0.6 mm. With a 1 mm rule, all four passed again, but would have buckled at 45% to 70% of the load. Those
scores are not published.

If you have a design to submit, NASA's own challenge is the place for it.

## What is compared

A row on the leaderboard is a **model** and a **CAD system** together. Today's systems:

| System | Geometry kernel | Version |
| --- | --- | --- |
| [text-to-cad](https://github.com/earthtojake/text-to-cad) | OpenCASCADE, through build123d | 0.11.31 |
| [SolidCraft](https://github.com/tangency-labs/solidcraft) | its own | 0.78.0 |

Every agent gets the same prompt, the same problem files, the same checker and the same machine
(4 CPUs, 16 GB). Only the CAD system, with its own official skills, differs. (Boltbird's own product uses SolidCraft.) Agents have no internet
access beyond their model, and are told not to install packages. Modal's own Python package mirror stays
reachable from its sandboxes, so check the logs for installs before publishing a run.

## How a design is scored

A design **passes** when every automatic requirement holds:

| Requirement (NASA's number) | How it is checked |
| --- | --- |
| Strength (M1) | Linear finite elements, quadratic tetrahedra, three load cases, 1.5 on yield, NASA's exclusion zone at the fixed holes |
| Buckling (optional in NASA's rules, required here) | Linear buckling, at least 2 times each load case, in either direction |
| Frequency (M2), mass (M3) | First mode with the components as point masses on load-distributing connections; CAD volume times density |
| Keep-outs (M4) | Solid intersection with the obstacles and with the space behind each 10 mm mounting slab |
| Interfaces (M5) | Every hole present, at the right diameter, touching its mating surface |
| Installable (M8) | 1.5 diameters of thread, a flat seat for the head, a clear straight path for the tool |
| Thickness (our rule, not NASA's) | At most 1% of the surface has less than 1 mm of material behind it |

Material (M6) is fixed by the problem. **Manufacturable (M7) is only partly checked**, through the 1 mm
rule: without it, the lightest passing designs were webs of 0.6 mm struts. The agent also names a method,
which the results file keeps as the agent's claim.

Stress is solved on two mesh sizes and the worse one counts, so a design cannot be tuned to one mesh.

A pair's **score** is the average over its runs: 0 for a design that fails, otherwise how close it comes
to the best passing design seen for that case (best mass / its mass, or its frequency / best frequency),
times 100. A better design from a newer model therefore lowers older scores slightly.

The checker's solver is tested against beam and column theory and against CalculiX (`tests/test_fea.py`), and the
geometry checks against brackets broken on purpose (`tests/test_check.py`). It is our reading of NASA's
rules, not NASA's verification.

## Run it

Needs Python 3.12, [Harbor](https://github.com/harbor-framework/harbor) and a sandbox provider; we use Modal.

```bash
uv tool install 'harbor[modal]==0.32.0'
python make_tasks.py

# Plumbing check, no model: must score 1.0
harbor run -p tasks -i '*a29*' -a oracle -e modal

# One model on every case and system
harbor run -p tasks -a claude-code -m anthropic/claude-opus-5-6 -e modal -n 4

python collect.py jobs/<job>
```

Claude Code reads `ANTHROPIC_API_KEY`, or `CLAUDE_CODE_OAUTH_TOKEN` with `CLAUDE_FORCE_OAUTH=1`.

**Another model:** change `-a` and `-m`, for example `-a codex -m openai/<model>`. If its API host is not
in `MODEL_HOSTS` in `make_tasks.py`, add it.

**Another CAD system:** add `systems/<name>/` with a `Dockerfile` fragment that installs it and its skills
into `/skills`, and a `system.toml` with its name, version, link, kernel, one-line prompt and any MCP
server. Then run `make_tasks.py`.

## Pictures

`sh render/all.sh` draws every design in `results/designs` in its measured stress colors, from blue (none)
to red (at the limit). It needs the checker (`pip install -e grader`) and, in `BLENDER_PYTHON`, a Python
3.13 with `pip install bpy`. `render/render.py --scene` draws a design in place, with the part it carries.

## Layout

- `dataset/`: NASA's cases, unchanged
- `grader/`: the checker, `bracketcheck design.step --problem problem.json`
- `systems/`: one folder per CAD system
- `templates/`, `make_tasks.py`: build the Harbor tasks (`tasks/` is generated, not committed)
- `render/`: pictures of the designs
- `collect.py`: adds finished jobs to `results/results.json`, which the website reads
- `results/`: the runs, the STEP files and their pictures

## License

Code: MIT. `dataset/` is NASA's, under CC0 1.0 (`dataset/LICENSE`). The CAD systems keep their own licenses.
