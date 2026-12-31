"""Turn a design into what render.py draws: a smooth surface, the stress on it, its bolts and the keep-outs.

python render/prepare.py design.step dataset/cases/A29/problem.json out.npz
"""

import sys

import gmsh
import numpy as np
from bracketcheck import fea, geometry
from bracketcheck.check import _analyse
from bracketcheck.problem import load_problem


def triangles(solids):
    """Triangles of the solids with their CAD face, so that only real edges look sharp."""
    points, faces, labels = [], [], []
    count = 0
    for _, face in gmsh.model.getBoundary(solids, combined=False, oriented=False):
        tags, xyz, _ = gmsh.model.mesh.getNodes(2, face, includeBoundary=True)
        tags, first = np.unique(tags, return_index=True)
        _, conn = gmsh.model.mesh.getElementsByType(2, face)
        points.append(xyz.reshape(-1, 3)[first])
        faces.append(np.searchsorted(tags, conn).reshape(-1, 3) + count)
        labels.append(np.full(len(faces[-1]), face))
        count += len(tags)
    return np.concatenate(points), np.concatenate(faces), np.concatenate(labels)


def surface_mesh(size):
    gmsh.model.mesh.clear()
    for f in gmsh.model.mesh.field.list():
        gmsh.model.mesh.field.remove(f)
    for name, value in dict(MeshSizeFromCurvature=48, MeshSizeMin=size / 200, MeshSizeMax=size, Algorithm=6).items():
        gmsh.option.setNumber(f"Mesh.{name}", value)
    gmsh.model.mesh.generate(2)


def main(design_path, problem_path, out):
    problem = load_problem(problem_path)
    gmsh.initialize(interruptible=False)
    gmsh.option.setNumber("General.Terminal", 0)
    design = geometry.import_design(design_path)
    holes = {id(f): geometry.hole_faces(design, f) for f in problem.fasteners}
    bolts = []
    for f in problem.fasteners:
        faces = holes[id(f)]
        _, axis, length, _ = geometry.hole_extent(faces, f) if faces else (f.at, f.into, 0, 0)
        bolts.append([*f.at, *f.into, f.nominal, f.head, length, f.threaded])

    # The checker's own analysis; keep the stress it computes for each load case.
    seen = []
    analyse, stress = fea.analyse, fea.Model.stress

    def keep_mesh(problem, nodes, elements, fixed, loads, excluded, buckling):
        seen.append((nodes, elements))
        return analyse(problem, nodes, elements, fixed, loads, excluded, buckling)

    def keep_stress(model, u):
        seen.append(stress(model, u))
        return seen[-1]

    fea.analyse, fea.Model.stress = keep_mesh, keep_stress
    _analyse(problem, design, holes, fine=True)
    (nodes, elements), *cases = seen
    shell = fea.surface(elements)
    used, shell = np.unique(shell, return_inverse=True)

    box = np.array(gmsh.model.getBoundingBox(3, design))
    surface_mesh(np.linalg.norm(box[3:] - box[:3]) / 40)
    points, faces, labels = triangles([(3, design)])

    gmsh.model.add("obstacles")
    solids = geometry.import_obstacles(problem)[0]
    # What the bracket is bolted to, and everything else around it (mostly what it carries).
    spots = [gmsh.model.occ.addPoint(*f.at) for f in problem.fixed]
    base = [t for t in solids if any(gmsh.model.occ.getDistance(0, p, 3, t)[0] < geometry.GAP for p in spots)]
    gmsh.model.occ.synchronize()
    surface_mesh(1e3)
    around = {}
    for name, tags in (("base", base), ("load", [t for t in solids if t not in base])):
        around[name], around[name + "_faces"], _ = triangles([(3, t) for t in tags]) if tags else (np.zeros((0, 3)), np.zeros((0, 3), int), 0)
    gmsh.finalize()
    np.savez_compressed(
        out,
        points=points, faces=faces, labels=labels,
        shell_points=nodes[used], shell=shell.reshape(-1, 3), stress=np.max(cases, 0)[used],
        allowed=problem.yield_strength / problem.safety_factor,
        bolts=np.array(bolts, float), **around,
    )  # fmt: skip


if __name__ == "__main__":
    main(*sys.argv[1:])
