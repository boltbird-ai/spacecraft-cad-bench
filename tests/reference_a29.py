"""A plain bracket for case A29, plus ways to break it. Used to prove the checker, not to score well."""

import sys

import gmsh

X_FIXED, X_LOAD, Y = (-40.385, 97.131), (-28.777, 85.523), (-51.724, 34.382)
LOW, HIGH = -25.205, -12.505


def build(path, fault=None):
    started = not gmsh.isInitialized()
    if started:
        gmsh.initialize()
    gmsh.option.setNumber("General.Terminal", 0)
    gmsh.model.add("reference")
    occ = gmsh.model.occ
    flange = 4.0
    solids, cuts = [], []
    for y in Y:
        solids.append(occ.addBox(-47, y - 7, LOW, 151, 14, flange))
        for x in X_LOAD:
            solids.append(occ.addBox(x - 5, y - 5, LOW, 10, 10, HIGH - LOW + (1.0 if fault == "keep_outs" else 0)))
            depth = 2.0 if fault == "thread" else 9.0
            cuts.append(occ.addCylinder(x, y, HIGH + 2, 0, 0, -depth - 2, 3.505 / 2))
        for x in X_FIXED:
            if fault != "hole" or x > 0:
                cuts.append(occ.addCylinder(x, y, LOW - 1, 0, 0, 40, 4.5 / 2))
    if fault != "two_parts":
        for x in X_LOAD:
            solids.append(occ.addBox(x - 5, Y[0], LOW, 10, Y[1] - Y[0], flange))
    if fault == "blocked":
        solids.append(occ.addBox(97.131 - 7, Y[1] - 7, LOW + 8, 14, 14, 2))
        solids.append(occ.addBox(97.131 - 7, Y[1] + 6, LOW, 14, 1, 10))
        cuts.append(occ.addCylinder(97.131, Y[1], LOW - 1, 0, 0, 40, 4.5 / 2))
    if fault == "wall":  # slit the crossbars, leaving 0.6 mm webs
        for x in X_LOAD:
            cuts.append(occ.addBox(x - 6, -30, LOW + 0.6, 12, 30, 5))
    if fault == "weak":
        for y in Y:
            for x in (-36.5, 91.5):
                cuts += [occ.addBox(x, y - 8, LOW + 0.8, 2, 16, 5), occ.addBox(x, y - 8, LOW - 1, 2, 7, 6), occ.addBox(x, y + 1, LOW - 1, 2, 7, 6)]
    occ.cut([(3, s) for s in occ_fuse(occ, solids)], [(3, c) for c in cuts])
    occ.synchronize()
    gmsh.write(str(path))
    gmsh.model.remove()
    if started:
        gmsh.finalize()


def occ_fuse(occ, solids):
    out, _ = occ.fuse([(3, solids[0])], [(3, s) for s in solids[1:]])
    return [t for d, t in out if d == 3]


if __name__ == "__main__":
    build(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
