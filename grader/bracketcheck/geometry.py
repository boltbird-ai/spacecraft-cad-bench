"""Geometry checks: one solid, keep-outs, holes, seats, access. Uses gmsh's OpenCASCADE kernel."""

import gmsh
import numpy as np
from scipy.spatial import cKDTree

occ = gmsh.model.occ

GAP = 0.2  # mm: how far a mating face may sit from the surface it bolts to
HOLE_TOLERANCE = 0.05  # mm on the hole radius and on the axis position
OVERLAP = 1.0  # mm3 of overlap allowed as numerical noise
SLAB = 10.0  # mm: thickness that marks a mounting slab in the dataset
MIN_WALL = 1.0  # mm: thinnest wall allowed, a common floor for milled and printed metal
THIN_AREA = 0.01  # share of the surface that may be thinner, for edges that taper to nothing
FAR = 3000.0  # mm: longer than any case
ANGLES = np.linspace(0, 2 * np.pi, 12, endpoint=False) + 0.01


class DesignError(Exception):
    """The file cannot be read as one bracket."""


def frame(axis):
    a = np.eye(3)[np.argmin(np.abs(axis))]
    u = np.cross(axis, a)
    u /= np.linalg.norm(u)
    return u, np.cross(axis, u)


def ring(fastener, radius, t):
    """Points on a circle around the fastener axis, t mm into the bracket."""
    u, v = frame(fastener.into)
    return fastener.at + t * fastener.into + radius * (np.outer(np.cos(ANGLES), u) + np.outer(np.sin(ANGLES), v))


def import_design(path):
    shapes = occ.importShapes(str(path), highestDimOnly=False)
    occ.synchronize()
    solids = [t for d, t in gmsh.model.getEntities(3)]
    if not solids:
        raise DesignError("the STEP file holds no solid")
    if len(solids) > 1:
        fused, _ = occ.fuse([(3, solids[0])], [(3, t) for t in solids[1:]])
        occ.synchronize()
        solids = [t for d, t in fused if d == 3]
    if len(solids) != 1:
        raise DesignError(f"the bracket must be one connected solid, found {len(solids)} separate ones")
    # Drop anything loose (stray surfaces, curves) that came with the file.
    keep = {(3, solids[0])} | set(gmsh.model.getBoundary([(3, solids[0])], combined=False, oriented=False, recursive=False))
    occ.remove([s for s in gmsh.model.getEntities(2) if s not in keep], recursive=True)
    occ.synchronize()
    if occ.getMass(3, solids[0]) <= 0:
        raise DesignError("the solid has no volume")
    return solids[0]


def import_obstacles(problem):
    """Obstacle solids, plus the space behind each mounting slab."""
    solids = []
    for path in problem.obstacles:
        solids += [t for d, t in occ.importShapes(str(path)) if d == 3]
    occ.synchronize()
    behind = []
    for tag in solids:
        found = _slab(tag, problem.fasteners)
        if found:
            face, direction = found
            copy = occ.copy([(2, face)])
            swept = occ.extrude(copy, *(direction * FAR))
            behind += [t for d, t in swept if d == 3]
    occ.synchronize()
    return solids, behind


def _slab(tag, fasteners):
    """(back face, direction away from the bracket) when this solid is a plain 10 mm slab at a fastener."""
    volume = occ.getMass(3, tag)
    faces = [t for _, t in gmsh.model.getBoundary([(3, tag)], oriented=False) if gmsh.model.getType(2, t) == "Plane"]
    for f in fasteners:
        front = back = None
        for face in faces:
            normal = np.array(gmsh.model.getNormal(face, [0.0, 0.0]))
            if abs(normal @ f.into) < 0.9999:
                continue
            offset = (np.array(occ.getCenterOfMass(2, face)) - f.at) @ f.into
            if abs(offset) < 0.02:
                front = face
            elif abs(offset + SLAB) < 0.02:
                back = face
        if front and back and abs(volume - SLAB * occ.getMass(2, back)) < 1e-3 * volume:
            return back, -f.into
    return None


def overlap(design, others):
    """Volume of the design inside each of the other solids, mm3."""
    total = 0.0
    a = np.array(gmsh.model.getBoundingBox(3, design))
    for tag in others:
        b = np.array(gmsh.model.getBoundingBox(3, tag))
        if (a[:3] > b[3:]).any() or (b[:3] > a[3:]).any():
            continue
        common, _ = occ.intersect([(3, design)], [(3, tag)], removeObject=False, removeTool=False)
        total += sum(occ.getMass(d, t) for d, t in common if d == 3)
        occ.remove(common, recursive=True)
    occ.synchronize()
    return total


def inside(tags, points):
    """For each point, is it inside any of the solids?"""
    points = np.atleast_2d(points)
    hit = np.zeros(len(points), bool)
    for tag in tags:
        box = np.array(gmsh.model.getBoundingBox(3, tag))
        near = np.where(~hit & (points >= box[:3]).all(1) & (points <= box[3:]).all(1))[0]
        for i in near:
            hit[i] = gmsh.model.isInside(3, tag, points[i].tolist()) > 0
    return hit


def hole_faces(design, f):
    """Cylindrical faces of the design that form this fastener's hole."""
    found = []
    for _, face in gmsh.model.getBoundary([(3, design)], oriented=False):
        lo, hi = gmsh.model.getParametrizationBounds(2, face)
        uv = [[lo[0] + a * (hi[0] - lo[0]), lo[1] + b * (hi[1] - lo[1])] for a in (0.1, 0.4, 0.8) for b in (0.2, 0.5, 0.8)]
        if not np.isfinite(uv).all():
            continue
        points = np.array(gmsh.model.getValue(2, face, np.ravel(uv).tolist())).reshape(-1, 3) - f.at
        along = points @ f.into
        radius = np.linalg.norm(points - np.outer(along, f.into), axis=1)
        normal = np.array(gmsh.model.getNormal(face, np.ravel(uv).tolist())).reshape(-1, 3)
        if (abs(radius - f.hole / 2) < HOLE_TOLERANCE).all() and (abs(normal @ f.into) < 0.01).all() and -GAP < along.mean() < 20 * f.nominal:
            found.append(face)
    return found


def hole_extent(faces, f):
    """(centre, axis, length, diameter) of a hole, from its faces."""
    points = np.vstack([np.array(gmsh.model.getBoundingBox(2, t)).reshape(2, 3) for t in faces])
    corners = np.array([[points[:, 0].min(), points[:, 0].max()], [points[:, 1].min(), points[:, 1].max()], [points[:, 2].min(), points[:, 2].max()]])
    grid = np.array(np.meshgrid(*corners)).reshape(3, -1).T
    along = (grid - f.at) @ f.into
    return f.at + (along.min() + along.max()) / 2 * f.into, f.into, along.max() - along.min(), f.hole


def check_hole(design, obstacles, f):
    """(interface problems, installation problems) of one fastener's hole; both empty when it is right."""
    kind = "threaded" if f.threaded else "clearance"
    where = f"{f.name} ({f.size} {kind})"
    if not hole_faces(design, f):
        return [f"{where}: no {f.hole:.3f} mm hole on the fastener axis at the mating point"], []
    wall, core = f.hole / 2 + 0.25, f.hole / 2 - 0.15

    # Asking OpenCASCADE whether a point is inside is slow on a part with many faces: ask the piece around the hole.
    reach = 15 * f.nominal + 25
    around = occ.addCylinder(*(f.at - f.into), *((reach + 1) * f.into), max(f.head / 2, wall) + 0.5)
    pieces, _ = occ.intersect([(3, design)], [(3, around)], removeObject=False)
    occ.synchronize()
    near = [t for d, t in pieces if d == 3]
    try:
        return _check_hole(design, near, obstacles, f, where, wall, core)
    finally:
        occ.remove(pieces, recursive=True)
        occ.synchronize()


def _check_hole(design, near, obstacles, f, where, wall, core):
    # Where each point of the ring leaves the mating part.
    step = 0.5
    free, t = np.zeros(len(ANGLES)), 0.0
    blocked = inside(obstacles, ring(f, wall, 1e-3))
    while blocked.any() and t < 5 * f.nominal:
        t += step
        free[blocked] = t
        blocked &= inside(obstacles, ring(f, wall, t))
    touching = inside(near, np.array([p + (d + GAP) * f.into for p, d in zip(ring(f, wall, 0.0), free)]))
    if touching.mean() < 0.75:
        return [f"{where}: the bracket does not touch the mating surface around the hole"], []

    # The usable hole: material all round it, nothing in it.
    def full(t):
        return inside(near, ring(f, wall, t)).mean() > 0.9 and not inside(near, np.vstack([ring(f, core, t), f.at + t * f.into])).any()

    begin = next((t for t in np.arange(GAP, free.max() + f.nominal, step) if full(t)), None)
    if begin is None:
        return [f"{where}: no open hole with a closed ring of material around it at the mating surface"], []
    end = begin
    while end < begin + 10 * f.nominal + 20 and full(end + step):
        end += step
    low, high = end, end + step
    while high - low > 0.02:
        middle = (low + high) / 2
        low, high = (middle, high) if full(middle) else (low, middle)
    end = low
    begin = 0.0 if begin == GAP else begin

    access = []
    if f.threaded:
        if end - begin < 1.5 * f.nominal - 0.05:
            access.append(f"{where}: {end - begin:.1f} mm of full thread, needs {1.5 * f.nominal:.1f}")
        tool_from, tool_dir = f.at - 0.1 * f.into, -f.into
    else:
        rim = f.head / 2 - 0.05
        on, off = inside(near, ring(f, rim, end - 0.15)), inside(near, ring(f, rim, end + 0.15))
        if on.mean() < 0.9 or off.any():
            access.append(f"{where}: no flat {f.head:.2f} mm seat for the head where the hole ends, {end:.1f} mm in")
        tool_from, tool_dir = f.at + (end + 0.15) * f.into, f.into
    tool = occ.addCylinder(*tool_from, *(tool_dir * FAR), f.head / 2 - 0.05)
    occ.synchronize()
    in_the_way = overlap(design, [tool])
    occ.remove([(3, tool)], recursive=True)
    occ.synchronize()
    if in_the_way > OVERLAP:
        access.append(f"{where}: the bracket blocks the straight path for the fastener and tool")
    return [], access


def wall_thickness(nodes, triangles, samples=4000):
    """Thickness of the part behind points spread evenly over its surface, and those points.

    From each point a ray goes straight into the material, to where it comes out again.
    """
    a, b, c = (nodes[triangles[:, k]] for k in range(3))
    normal = np.cross(b - a, c - a)
    area = np.linalg.norm(normal, axis=1)
    rng = np.random.default_rng(0)
    pick = rng.choice(len(a), samples, p=area / area.sum())
    u, v = rng.random((2, samples, 1))
    flip = u + v > 1
    u, v = np.where(flip, 1 - u, u), np.where(flip, 1 - v, v)
    points = a[pick] + u * (b - a)[pick] + v * (c - a)[pick]
    inward = -(normal / area[:, None])[pick]
    e1, e2 = b - a, c - a
    middle = (a + b + c) / 3
    size = np.sqrt(np.max([((k - middle) ** 2).sum(1) for k in (a, b, c)]))
    tree = cKDTree(middle)

    def leaves(i, near):
        """Where ray i first meets one of these triangles (Moller-Trumbore)."""
        d, near = inward[i], near[near != pick[i]]
        h = np.cross(d, e2[near])
        det = (e1[near] * h).sum(1)
        with np.errstate(divide="ignore", invalid="ignore"):
            s = points[i] - a[near]
            p = (s * h).sum(1) / det
            q = np.cross(s, e1[near])
            r = q @ d / det
            t = (e2[near] * q).sum(1) / det
            hit = (abs(det) > 1e-12) & (p >= 0) & (r >= 0) & (p + r <= 1) & (t > 1e-3)
        return t[hit].min() if hit.any() else np.inf

    # Look close by first: a hit within the searched distance is the nearest one.
    thickness = np.full(samples, np.inf)
    left, reach = np.arange(samples), 2 * MIN_WALL
    everything = np.arange(len(a))
    while len(left):
        last = reach > 30 * MIN_WALL
        near = [everything] * len(left) if last else tree.query_ball_point(points[left], reach + size)
        found = np.array([leaves(i, np.asarray(n, int)) for i, n in zip(left, near)])
        done = found <= (np.inf if last else reach)
        thickness[left[done]] = found[done]
        left, reach = left[~done], 2.5 * reach
    return thickness, points
