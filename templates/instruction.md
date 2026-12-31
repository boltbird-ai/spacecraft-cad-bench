Design a spacecraft bracket and save it as `/app/design.step`.

This is case {case} of NASA's Text-to-Structure Design Challenge. The files are in `/app`:

- `problem.json`: the full problem (fasteners, supported components, loads, material, limits). It is the source of truth.
- `obstacles.step`: volumes the bracket must stay out of, in the same millimetre coordinate frame.
- `preview.png`: a picture for orientation only.
- `rules.md`: the challenge's own rules, including the analysis conventions.

**Goal:** {goal}

**Every requirement must hold, or the design does not count:**

1. One connected solid in one STEP file, in millimetres, in the frame of `problem.json`.
2. No material inside the obstacles, or in the space directly behind a mounting slab.
3. A hole for every fastener below, of exactly the listed diameter, with the bracket touching the mating surface around it. Model holes as plain cylinders.
4. Every fastener can be installed: a threaded hole is at least 1.5 fastener diameters deep; a clearance hole ends in a flat seat for the head; and the bracket leaves a straight, head-wide path for the fastener and its tool.
5. Peak von Mises stress times {safety} stays below the {yield_mpa:g} MPa yield strength in each load case.{frequency}{mass}
6. It does not buckle under twice any load case (linear buckling load factor of at least 2, with the load in either direction).
7. No wall, rib or strut is thinner than 1 mm.
8. It can be made. Choose the method (for example 3-axis milling, 5-axis milling, additive manufacturing).

**Fasteners** (all diameters in mm; "into bracket" points from the mating point into the bracket material):

| Name | Holds | Size | Hole | Hole diameter | Head diameter | Mating point | Into bracket |
| --- | --- | --- | --- | --- | --- | --- | --- |
{fasteners}

**Checker:** run `bracketcheck /app/design.step --problem /app/problem.json`. It takes one to two minutes (more for large parts) and reports every requirement above except 8, with the measured mass, stresses and frequency. The final score comes from the same program, run on your `/app/design.step` in a clean machine, so use it as often as you like.

**CAD system:** {system}

Also write `/app/design.json` with `{{"manufacturing_method": "...", "manufacturing_plan": "one or two sentences"}}`.

You have {minutes} minutes and no internet access. Use only the software already installed: do not install packages. Save a design that passes early, then improve it: whatever is at `/app/design.step` when time runs out is what gets scored.
