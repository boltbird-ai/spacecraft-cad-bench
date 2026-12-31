"""Linear statics and first mode of the bracket, following the challenge's analysis conventions.

Quadratic tetrahedra, fixed hole faces, and each component as a point mass on a
load-distributing (RBE3) connection that adds no stiffness.
"""

import gmsh
import numpy as np
import scipy.sparse as sp
from pypardiso import PyPardisoSolver
from scipy.sparse.linalg import LinearOperator, eigsh

G = 9.80665
MAX_NODES = 300_000
# Long thin rods can need more than that at any mesh size: then the coarsest mesh may have this many.
MOST_NODES = 600_000

# Reference quadratic tetrahedron in gmsh's node order: 4 corners, then edges.
EDGES = [(0, 1), (1, 2), (2, 0), (3, 0), (2, 3), (1, 3)]
DL = np.array([[-1, -1, -1], [1, 0, 0], [0, 1, 0], [0, 0, 1]], float)  # d(barycentric)/d(xi)


def _grad(L):
    """Shape function gradients in the reference element at barycentric point L: (10, 3)."""
    corners = [(4 * L[i] - 1) * DL[i] for i in range(4)]
    return np.array(corners + [4 * (L[i] * DL[j] + L[j] * DL[i]) for i, j in EDGES])


def _reference_mass():
    # Integrals of barycentric monomials: a!b!c!d! 3!/(a+b+c+d+3)! times the volume.
    from itertools import product
    from math import factorial

    shape = [{(i, i): 2.0, (i,): -1.0} for i in range(4)] + [{(i, j): 4.0} for i, j in EDGES]

    def integral(idx):
        n = [idx.count(i) for i in range(4)]
        return 6 * np.prod([factorial(k) for k in n]) / factorial(sum(n) + 3)

    return np.array([[sum(p * q * integral(a + b) for (a, p), (b, q) in product(s.items(), t.items())) for t in shape] for s in shape])


def mesh(design, fixed_holes, load_holes, scale=1.0, limit=MAX_NODES):
    """Mesh the solid; holes are (centre, axis, length, diameter). Returns None when it would be too large."""
    volume, area = gmsh.model.occ.getMass(3, design), sum(
        gmsh.model.occ.getMass(2, t) for _, t in gmsh.model.getBoundary([(3, design)], oriented=False)
    )
    box = np.array(gmsh.model.getBoundingBox(3, design))
    diagonal = np.linalg.norm(box[3:] - box[:3])
    thickness = 2 * volume / area
    size = scale * min(3.0 * thickness, diagonal / 20)
    field = gmsh.model.mesh.field
    fields = []
    # Fine elements in a sleeve around each hole, growing outwards. 0.13 keeps the
    # largest element edge near the 0.15 D limit of the rules.
    for holes, factor in ((fixed_holes, 0.13), (load_holes, 0.2)):
        for centre, axis, length, diameter in holes:
            fine = min(factor * diameter, size)
            near, far = 0.8 * diameter, 0.8 * diameter + 3 * size
            for kind in ("Cylinder", "Frustum"):
                f = field.add(kind)
                half = axis * (length / 2 + 0.3 * diameter)
                if kind == "Cylinder":
                    values = dict(Radius=near, VIn=fine, VOut=size)
                    for k, name in enumerate("XYZ"):
                        values[name + "Center"], values[name + "Axis"] = centre[k], half[k]
                else:
                    values = {}
                    for end, sign in ((1, -1), (2, 1)):
                        values |= {f"InnerR{end}": near, f"OuterR{end}": far, f"InnerV{end}": fine, f"OuterV{end}": size}
                        for k, name in enumerate("XYZ"):
                            values[f"{name}{end}"] = centre[k] + sign * half[k]
                for name, value in values.items():
                    field.setNumber(f, name, value)
                fields.append(f)
    smallest = field.add("Min")
    field.setNumbers(smallest, "FieldsList", fields)
    field.setAsBackgroundMesh(smallest)
    option = gmsh.option.setNumber
    option("Mesh.MeshSizeExtendFromBoundary", 0)
    option("Mesh.MeshSizeFromPoints", 0)
    option("Mesh.MeshSizeFromCurvature", 14)
    option("Mesh.MeshSizeMin", size / 12)
    option("Mesh.MeshSizeMax", size)
    option("Mesh.Algorithm", 6)
    option("Mesh.Algorithm3D", 1)
    option("Mesh.SecondOrderLinear", 1)
    gmsh.model.mesh.clear()
    gmsh.model.mesh.generate(2)
    # Going quadratic multiplies the nodes by 6 or more: stop early when that is too many.
    if 3 * len(gmsh.model.mesh.getNodes()[0]) > 1.2 * limit:
        return None
    gmsh.model.mesh.generate(3)
    if 6 * len(gmsh.model.mesh.getNodes()[0]) > 1.2 * limit:
        return None
    gmsh.model.mesh.optimize("")
    gmsh.model.mesh.setOrder(2)
    tags, xyz, _ = gmsh.model.mesh.getNodes()
    types, _, conn = gmsh.model.mesh.getElements(3, design)
    if list(types) != [11]:
        raise RuntimeError("the solid could not be meshed")
    order = np.zeros(int(tags.max()) + 1, int)
    order[tags.astype(int)] = np.arange(len(tags))
    elements = order[conn[0].astype(int)].reshape(-1, 10)
    used, elements = np.unique(elements, return_inverse=True)
    elements = elements.reshape(-1, 10)
    renumber = np.full(len(tags), -1)
    renumber[used] = np.arange(len(used))

    def face_nodes(faces):
        """Nodes of the faces and the area each one carries."""
        weight = np.zeros(len(used))
        for face in faces:
            _, _, tri = gmsh.model.mesh.getElements(2, face)
            tri = renumber[order[tri[0].astype(int)].reshape(-1, 6)]
            p = nodes[tri[:, :3]]
            areas = np.linalg.norm(np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]), axis=1) / 2
            np.add.at(weight, tri[:, :3], (areas / 12)[:, None])
            np.add.at(weight, tri[:, 3:], (areas / 4)[:, None])
        index = np.flatnonzero(weight)
        return index, weight[index]

    nodes = xyz.reshape(-1, 3)[used]
    return nodes, elements, face_nodes


def surface(elements):
    """Triangles on the outside of the mesh, corners only, facing outwards."""
    corners = elements[:, [[0, 2, 1], [0, 1, 3], [1, 2, 3], [0, 3, 2]]].reshape(-1, 3)
    _, first, count = np.unique(np.sort(corners, 1), axis=0, return_index=True, return_counts=True)
    return corners[first[count == 1]]


class Model:
    def __init__(self, nodes, elements, problem):
        self.nodes, self.elements, self.problem = nodes, elements, problem
        E, nu = problem.young, problem.poisson
        lam, mu = E * nu / ((1 + nu) * (1 - 2 * nu)), E / (2 * (1 + nu))
        self.lam, self.mu = lam, mu
        p = nodes[elements[:, :4]]
        jac = np.stack([p[:, 1] - p[:, 0], p[:, 2] - p[:, 0], p[:, 3] - p[:, 0]], 1)
        self.det = np.linalg.det(jac)
        if (self.det <= 0).any():
            raise RuntimeError("the mesh has inverted elements")
        self.inv = np.linalg.inv(jac)
        n, ne = len(nodes), len(elements)
        rows, cols = np.repeat(elements, 10, 1).ravel(), np.tile(elements, (1, 10)).ravel()

        def scalar(values):
            return sp.coo_matrix((values.ravel(), (rows, cols)), (n, n)).tocsr()

        # Stiffness blocks: integrals of dNi/da dNj/db with the 4-point rule (exact here).
        a, b = 0.5854101966249685, 0.1381966011250105
        points = [np.roll([a, b, b, b], k) for k in range(4)]
        grads = [np.einsum("ejk,ik->eij", self.inv, _grad(L)) for L in points]
        weight = self.det / 24
        self.grads, self.weight, self.scalar = grads, weight, scalar
        block = {}
        for i in range(3):
            for j in range(i, 3):
                block[i, j] = scalar(sum(np.einsum("e,ei,ej->eij", weight, g[:, :, i], g[:, :, j]) for g in grads))
                block[j, i] = block[i, j].T.tocsr()
        laplace = block[0, 0] + block[1, 1] + block[2, 2]
        K = [[lam * block[i, j] + mu * block[j, i] + (mu * laplace if i == j else 0) for j in range(3)] for i in range(3)]
        self.K = sp.bmat(K, format="csr")  # dofs: all x, all y, all z
        # Tonnes, mm, N, MPa, s.
        self.rho = problem.density * 1e-12
        m = scalar(np.einsum("e,ij->eij", self.rho * self.det / 6, _reference_mass()))
        self.M = sp.block_diag([m, m, m], format="csr")
        self.n = n

    def fix(self, index):
        fixed = np.zeros(3 * self.n, bool)
        for a in range(3):
            fixed[index + a * self.n] = True
        self.free = np.flatnonzero(~fixed)
        self.Kff = sp.triu(self.K[self.free][:, self.free], format="csr")
        self.Mff = self.M[self.free][:, self.free]
        self.solver = PyPardisoSolver(mtype=2)
        self.solver.factorize(self.Kff)

    def solve(self, f):
        # Not solver.solve(): that compares the whole matrix with the factorized one on every call.
        self.solver.set_phase(33)
        return self.solver._call_pardiso(self.Kff, np.array(f, float, order="F"))

    def attach(self, index, weight, point):
        """Rows giving the motion of a point carried by an RBE3 on these nodes: (3, dofs)."""
        w = weight / weight.sum()
        centre = w @ self.nodes[index]
        r = self.nodes[index] - centre
        J = (w * (r**2).sum(1)).sum() * np.eye(3) - (w[:, None] * r).T @ r
        arm = point - centre
        cross = lambda v: np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
        spin = np.linalg.inv(J)
        B = np.zeros((3, 3 * self.n))
        for k, i in enumerate(index):
            block = w[k] * (np.eye(3) - cross(arm) @ spin @ cross(r[k]))
            B[:, [i, i + self.n, i + 2 * self.n]] += block
        return B

    def stress(self, u):
        """Von Mises at the corner nodes, averaged over the elements that share them."""
        u = u.reshape(3, -1).T[self.elements]
        total, count = np.zeros((self.n, 6)), np.zeros(self.n)
        for c in range(4):
            g = np.einsum("ejk,ik->eij", self.inv, _grad(np.eye(4)[c]))
            H = np.einsum("eia,eib->eab", u, g)
            e = (H + H.transpose(0, 2, 1)) / 2
            s = self.lam * np.trace(e, axis1=1, axis2=2)[:, None, None] * np.eye(3) + 2 * self.mu * e
            np.add.at(total, self.elements[:, c], s[:, [0, 1, 2, 0, 1, 2], [0, 1, 2, 1, 2, 0]])
            np.add.at(count, self.elements[:, c], 1)
        corner = count > 0
        s = np.zeros_like(total)
        s[corner] = total[corner] / count[corner, None]
        x, y, z, xy, yz, zx = s.T
        return np.sqrt(((x - y) ** 2 + (y - z) ** 2 + (z - x) ** 2) / 2 + 3 * (xy**2 + yz**2 + zx**2))


    def buckling(self, u):
        """How many times the load that gives u can grow, in either direction, before the part buckles."""
        moved = u.reshape(3, -1).T[self.elements]
        geometric = 0
        for g in self.grads:
            H = np.einsum("eia,eib->eab", moved, g)
            e = (H + H.transpose(0, 2, 1)) / 2
            s = self.lam * np.trace(e, axis1=1, axis2=2)[:, None, None] * np.eye(3) + 2 * self.mu * e
            geometric = geometric + np.einsum("eia,ejb,eab->eij", g, g, s * self.weight[:, None, None], optimize=True)
        geometric = self.scalar(geometric)
        geometric = sp.block_diag([geometric] * 3, format="csr")[self.free][:, self.free]
        size = len(self.free)
        solve = LinearOperator((size, size), matvec=lambda v: self.solve(v.ravel()), dtype=float)
        start = np.random.default_rng(0).standard_normal(size)
        full = self.K[self.free][:, self.free]
        value = eigsh(geometric, k=1, M=full, Minv=solve, which="LM", v0=start, return_eigenvectors=False, tol=1e-3)
        return float(1 / abs(value[0]))


def analyse(problem, nodes, elements, fixed, loads, excluded, buckling=True):
    """fixed: node index. loads: [(mass kg, point, index, weight)]. excluded: node mask for the stress rule."""
    model = Model(nodes, elements, problem)
    model.fix(fixed)
    B = [(mass * 1e-3, model.attach(index, weight, point)) for mass, point, index, weight in loads]

    result = {"max_von_mises_mpa": {}, "peak_at_mm": {}, "buckling_factor": {}}
    for axis, name in enumerate("xyz"):
        factor = problem.factors[axis]
        if factor == 0:
            continue
        a = np.zeros(3 * model.n)
        a[axis * model.n : (axis + 1) * model.n] = factor * G * 1e3
        force = model.M @ a
        for mass, rows in B:
            force += mass * factor * G * 1e3 * rows[axis]
        u = np.zeros(3 * model.n)
        u[model.free] = model.solve(force[model.free])
        if buckling:
            result["buckling_factor"][name] = model.buckling(u)
        s = np.where(excluded, 0, model.stress(u))
        result["max_von_mises_mpa"][name] = float(s.max())
        result["peak_at_mm"][name] = [round(float(c), 2) for c in nodes[s.argmax()]]

    # First mode of K u = w2 (M + sum m B'B) u.
    free = model.free
    heavy = np.vstack([np.sqrt(mass) * rows[:, free] for mass, rows in B])
    size = len(free)
    mass = LinearOperator((size, size), matvec=lambda v: model.Mff @ v + heavy.T @ (heavy @ v), dtype=float)
    solve = LinearOperator((size, size), matvec=lambda v: model.solve(v.ravel()), dtype=float)
    stiffness = LinearOperator((size, size), matvec=lambda v: v, dtype=float)  # unused by shift-invert
    start = np.random.default_rng(0).standard_normal(size)
    values = eigsh(stiffness, k=3, M=mass, sigma=0, OPinv=solve, which="LM", v0=start, return_eigenvectors=False, tol=1e-6)
    result["frequencies_hz"] = [float(f) for f in np.sort(np.sqrt(values) / (2 * np.pi))]
    model.solver.free_memory(everything=True)
    result["nodes"] = model.n
    return result
