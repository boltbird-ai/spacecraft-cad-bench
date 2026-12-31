"""The solver against beam theory and against CalculiX."""

import shutil
import subprocess
from types import SimpleNamespace

import gmsh
import numpy as np
import pytest

from bracketcheck import fea

L, B, H = 100.0, 10.0, 5.0
MASS = 0.5  # kg at the tip
AL = SimpleNamespace(young=68900.0, poisson=0.33, density=2700.0, factors=np.array([0, 0, 10.0]))


@pytest.fixture(scope="module")
def beam():
    gmsh.initialize()
    gmsh.option.setNumber("General.Terminal", 0)
    tag = gmsh.model.occ.addBox(0, 0, 0, L, B, H)
    gmsh.model.occ.synchronize()
    face = {round(gmsh.model.occ.getCenterOfMass(2, t)[0], 3): t for _, t in gmsh.model.getEntities(2)}
    nodes, elements, face_nodes = fea.mesh(tag, [(np.array([x, B / 2, H / 2]), np.array([1.0, 0, 0]), 2.0, 8.0) for x in (0.0,)], [])
    yield nodes, elements, face_nodes([face[0.0]])[0], *face_nodes([face[L]])
    gmsh.finalize()


def run(beam, point):
    nodes, elements, fixed, index, weight = beam
    near = nodes[:, 0] < 10  # keep clear of the clamped edge
    return fea.analyse(AL, nodes, elements, fixed, [(MASS, np.array(point), index, weight)], near)


def test_tip_mass_matches_beam_theory(beam):
    r = run(beam, [L, B / 2, H / 2])
    inertia = B * H**3 / 12
    own = AL.density * 1e-12 * B * H * L
    stiffness = 3 * AL.young * inertia / L**3
    frequency = np.sqrt(stiffness / (MASS * 1e-3 + 0.2427 * own)) / (2 * np.pi)
    assert r["frequencies_hz"][0] == pytest.approx(frequency, rel=0.01)
    g = 10 * fea.G * 1e3
    moment = MASS * 1e-3 * g * 90 + own / L * g * 90**2 / 2
    assert r["max_von_mises_mpa"]["z"] == pytest.approx(moment * H / 2 / inertia, rel=0.03)


def test_offset_mass_adds_its_moment(beam):
    """A mass held 100 mm beyond the tip loads the tip with a moment too."""
    r = run(beam, [2 * L, B / 2, H / 2])
    inertia = B * H**3 / 12
    # Deflection at the mass per unit force there, for a massless rigid arm past the tip.
    E = AL.young
    flex = (L**3 / 3 + L**2 * L + L * L**2) / (E * inertia)
    assert r["frequencies_hz"][0] == pytest.approx(np.sqrt(1 / flex / (MASS * 1e-3)) / (2 * np.pi), rel=0.02)


def test_buckling_matches_euler(beam):
    nodes, elements, fixed, index, weight = beam
    push = SimpleNamespace(**{**vars(AL), "factors": np.array([10.0, 0, 0])})
    r = fea.analyse(push, nodes, elements, fixed, [(MASS, np.array([L, B / 2, H / 2]), index, weight)], nodes[:, 0] < 10)
    own = AL.density * 1e-12 * B * H * L
    force = (MASS * 1e-3 + 0.3 * own) * 10 * fea.G * 1e3  # a column's own weight counts for about 0.3 of it
    euler = np.pi**2 * AL.young * (B * H**3 / 12) / (4 * L**2)
    assert r["buckling_factor"]["x"] == pytest.approx(euler / force, rel=0.02)


@pytest.mark.skipif(not shutil.which("ccx"), reason="CalculiX is not installed")
def test_matches_calculix(beam, tmp_path):
    """Same mesh, own mass only: first three modes and the static stress field's input agree."""
    nodes, elements, fixed, index, weight = beam
    r = fea.analyse(AL, nodes, elements, fixed, [(1e-9, np.array([L, 5, 2.5]), index, weight)], nodes[:, 0] < 10)
    order = [0, 1, 2, 3, 4, 5, 6, 7, 9, 8]  # gmsh to CalculiX
    deck = ["*NODE,NSET=ALL"] + [f"{i + 1},{x:.9g},{y:.9g},{z:.9g}" for i, (x, y, z) in enumerate(nodes)]
    deck += ["*ELEMENT,TYPE=C3D10,ELSET=E"] + [f"{i + 1}," + ",".join(str(v + 1) for v in e[order]) for i, e in enumerate(elements)]
    deck += ["*BOUNDARY"] + [f"{i + 1},1,3" for i in fixed]
    deck += ["*MATERIAL,NAME=M", "*ELASTIC", "68900,0.33", "*DENSITY", "2.7e-9", "*SOLID SECTION,ELSET=E,MATERIAL=M"]
    deck += ["*STEP", "*FREQUENCY", "3", "*NODE FILE", "U", "*END STEP"]
    (tmp_path / "beam.inp").write_text("\n".join(deck) + "\n")
    subprocess.run(["ccx", "beam"], cwd=tmp_path, check=True, capture_output=True)
    rows = [l.split() for l in (tmp_path / "beam.dat").read_text().splitlines()]
    theirs = [float(x[3]) for x in rows if len(x) == 5 and x[0].isdigit()][:3]
    assert r["frequencies_hz"] == pytest.approx(theirs, rel=1e-3)
