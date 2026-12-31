"""Run every automatic check on one design."""

import gmsh
import numpy as np

from . import __version__, fea, geometry
from .problem import load_problem

MIN_BUCKLING = 2  # optional in the challenge; required here


def _distance_to_hole(nodes, f, low, high):
    """Distance from each node to the cylindrical face of a hole spanning low..high along its axis."""
    d = nodes - f.at
    along = d @ f.into
    radial = np.linalg.norm(d - np.outer(along, f.into), axis=1)
    beyond = np.maximum(np.maximum(low - along, along - high), 0)
    return np.hypot(radial - f.hole / 2, beyond)


def check(problem_path, design_path):
    """Returns the report. `passed` is true when every automatic requirement holds."""
    problem = load_problem(problem_path)
    report = {
        "case": problem.id,
        "checker_version": __version__,
        "objective": problem.objective,
        "passed": False,
        "checks": {},
        "messages": [],
    }
    checks, messages = report["checks"], report["messages"]
    names = ["one_solid", "keep_outs", "interfaces", "installable", "wall", "mass", "strength", "buckling", "frequency"]
    checks.update({n: False for n in names})
    gmsh.initialize(interruptible=False)
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        gmsh.option.setNumber("General.NumThreads", 1)
        gmsh.option.setString("Geometry.OCCTargetUnit", "MM")
        gmsh.model.add("bracket")
        try:
            design = geometry.import_design(design_path)
        except Exception as error:
            messages.append(f"one_solid: {error}")
            return report
        checks["one_solid"] = True

        obstacles, behind = geometry.import_obstacles(problem)
        entered, behind_volume = geometry.overlap(design, obstacles), geometry.overlap(design, behind)
        checks["keep_outs"] = entered <= geometry.OVERLAP and behind_volume <= geometry.OVERLAP
        if entered > geometry.OVERLAP:
            messages.append(f"keep_outs: {entered:.1f} mm3 of the bracket is inside the obstacles")
        if behind_volume > geometry.OVERLAP:
            messages.append(f"keep_outs: {behind_volume:.1f} mm3 of the bracket is behind a mounting slab")

        interfaces, access = [], []
        for f in problem.fasteners:
            a, b = geometry.check_hole(design, obstacles, f)
            interfaces += a
            access += b
        checks["interfaces"] = not interfaces
        checks["installable"] = not interfaces and not access
        messages += [f"interfaces: {m}" for m in interfaces] + [f"installable: {m}" for m in access]

        mass = gmsh.model.occ.getMass(3, design) * 1e-9 * problem.density
        report["mass_kg"] = mass
        checks["mass"] = problem.max_mass is None or mass <= problem.max_mass
        if not checks["mass"]:
            messages.append(f"mass: {mass:.4f} kg is over the {problem.max_mass} kg limit")

        faces = {id(f): geometry.hole_faces(design, f) for f in problem.fasteners}
        if not all(faces.values()):
            messages.append("strength, frequency: not analysed, because fastener holes are missing")
            return report
        # Obstacles must not be meshed.
        gmsh.model.occ.remove([(3, t) for t in obstacles + behind], recursive=True)
        gmsh.model.occ.synchronize()
        faces = {id(f): geometry.hole_faces(design, f) for f in problem.fasteners}
        try:
            report.update(_analyse(problem, design, faces))
            # A finer mesh too, keeping the worse result, so a design cannot be tuned to one mesh.
            fine = _analyse(problem, design, faces, fine=True)
        except Exception as error:
            messages.append(f"strength, frequency: the analysis failed: {error}")
            return report

        for axis, stress in fine["max_von_mises_mpa"].items():
            if stress > report["max_von_mises_mpa"][axis]:
                report["max_von_mises_mpa"][axis] = stress
                report["peak_at_mm"][axis] = fine["peak_at_mm"][axis]
        report |= {key: fine[key] for key in ("frequencies_hz", "thin_share", "thinnest_mm", "thinnest_at_mm")}

        checks["wall"] = report["thin_share"] <= geometry.THIN_AREA
        if not checks["wall"]:
            messages.append(
                f"wall: {100 * report['thin_share']:.0f}% of the surface has less than {geometry.MIN_WALL:g} mm of material "
                f"behind it, for example {report['thinnest_mm']:.2f} mm at {report['thinnest_at_mm']}"
            )

        allowed = problem.yield_strength / problem.safety_factor
        worst = max(report["max_von_mises_mpa"].values())
        report["allowed_stress_mpa"] = allowed
        checks["strength"] = worst < allowed
        if not checks["strength"]:
            axis = max(report["max_von_mises_mpa"], key=report["max_von_mises_mpa"].get)
            messages.append(f"strength: {worst:.1f} MPa in load case {axis} at {report['peak_at_mm'][axis]}, allowed {allowed:.1f}")
        axis = min(report["buckling_factor"], key=report["buckling_factor"].get)
        factor = report["buckling_factor"][axis]
        checks["buckling"] = factor >= MIN_BUCKLING
        if not checks["buckling"]:
            messages.append(f"buckling: buckles at {factor:.2f} times load case {axis}, needs {MIN_BUCKLING}")
        frequency = report["frequencies_hz"][0]
        checks["frequency"] = problem.min_frequency is None or frequency >= problem.min_frequency
        if not checks["frequency"]:
            messages.append(f"frequency: first mode {frequency:.1f} Hz is under the {problem.min_frequency} Hz floor")
        report["passed"] = all(checks.values())
        return report
    finally:
        gmsh.finalize()


def _analyse(problem, design, faces, fine=False):
    """The coarse mesh gives buckling, which hardly depends on the mesh; the fine one gives wall thickness."""
    fixed_holes = [geometry.hole_extent(faces[id(f)], f) for f in problem.fixed]
    load_holes = [geometry.hole_extent(faces[id(f)], f) for load in problem.loads for f in load.fasteners]
    scale = 0.5 if fine else 1.0
    for limit in 5 * [fea.MAX_NODES] + [fea.MOST_NODES]:
        meshed = fea.mesh(design, fixed_holes, load_holes, scale, limit)
        if meshed and len(meshed[0]) <= limit:
            break
        scale *= 1.3
    else:
        raise RuntimeError(f"the mesh needs more than {fea.MOST_NODES} nodes; simplify the shape")
    nodes, elements, face_nodes = meshed
    excluded = np.zeros(len(nodes), bool)
    fixed = []
    for f in problem.fixed:
        index, _ = face_nodes(faces[id(f)])
        fixed.append(index)
        along = (nodes[index] - f.at) @ f.into
        excluded |= _distance_to_hole(nodes, f, along.min(), along.max()) <= 0.15 * f.hole
    loads = []
    for load in problem.loads:
        index, weight = face_nodes([t for f in load.fasteners for t in faces[id(f)]])
        loads.append((load.mass, load.at, index, weight))
    result = fea.analyse(problem, nodes, elements, np.unique(np.concatenate(fixed)), loads, excluded, buckling=not fine)
    if not fine:
        return result
    wall, points = geometry.wall_thickness(nodes, fea.surface(elements))
    thin = wall < geometry.MIN_WALL - 0.02
    result["thin_share"] = float(thin.mean())
    # The thickness that THIN_AREA of the surface is under: corners that taper to nothing do not set it.
    worst = np.argsort(wall)[int(geometry.THIN_AREA * len(wall))]
    result["thinnest_mm"] = float(wall[worst])
    result["thinnest_at_mm"] = points[worst].round(2).tolist()
    return result
