"""Read a problem.json into plain objects."""

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

# size: (nominal, normal-fit clearance hole, socket head) diameters in mm.
# Inch holes: ASME B18.2.8 normal fit; heads: ASME B18.3. Metric: ISO 273 medium, ISO 4762.
FASTENERS = {
    "#0": (1.524, 1.930, 2.44),
    "#2": (2.184, 2.591, 3.56),
    "#4": (2.845, 3.251, 4.65),
    "#5": (3.175, 3.581, 5.21),
    "#6": (3.505, 3.912, 5.74),
    "#8": (4.166, 4.572, 6.86),
    "#10": (4.826, 5.232, 7.92),
    "#12": (5.486, 5.893, 8.23),
    "1/4": (6.350, 7.137, 9.53),
    "3/8": (9.525, 10.312, 14.27),
    "M4": (4.0, 4.5, 7.0),
    "M8": (8.0, 9.0, 13.0),
}


@dataclass
class Fastener:
    name: str
    at: np.ndarray  # mating point, mm
    into: np.ndarray  # unit vector from the mating point into the bracket
    threaded: bool
    size: str

    @property
    def nominal(self):
        return FASTENERS[self.size][0]

    @property
    def hole(self):
        """Hole diameter the bracket must have."""
        return FASTENERS[self.size][0 if self.threaded else 1]

    @property
    def head(self):
        return FASTENERS[self.size][2]


@dataclass
class Load:
    name: str
    mass: float  # kg
    at: np.ndarray
    fasteners: list


@dataclass
class Problem:
    id: str
    fixed: list
    loads: list
    obstacles: list  # STEP paths
    young: float  # MPa
    poisson: float
    density: float  # kg/m3
    yield_strength: float  # MPa
    factors: np.ndarray  # g
    safety_factor: float
    min_frequency: float | None
    max_mass: float | None
    objective: str

    @property
    def fasteners(self):
        return self.fixed + [f for load in self.loads for f in load.fasteners]


def _vec(d):
    return np.array([d["x"], d["y"], d["z"]], float)


def _fastener(d):
    install = _vec(d["install_vector"])
    install /= np.linalg.norm(install)
    threaded = d["mount_type"] == "threaded"
    # Threaded: the bracket is on the threaded side. Clearance: on the head side.
    return Fastener(d["name"], _vec(d["location (mm)"]), install if threaded else -install, threaded, d["bolt_spec"]["size"])


def load_problem(path):
    path = Path(path)
    p = json.loads(path.read_text())
    geo, mat, lim, g = p["geometry"], p["material"], p["design_constraints"], p["load_factors (g)"]
    return Problem(
        id=p["bracket_id"],
        fixed=[_fastener(f) for f in geo["fixed_fasteners"]],
        loads=[
            Load(l["load_name"], l["load_mass (kg)"], _vec(l["load_location (mm)"]), [_fastener(f) for f in l["load_fasteners"]])
            for l in geo["loading_interfaces"]
        ],
        obstacles=[path.parent / o["file"] for o in geo.get("obstacles", [])],
        young=mat["modulus_of_elasticity (MPa)"],
        poisson=mat["poisson_ratio"],
        density=mat["density (kg/m^3)"],
        yield_strength=mat["yield_strength (MPa)"],
        factors=np.array([g["x"], g["y"], g["z"]], float),
        safety_factor=lim["safety_factor"],
        min_frequency=lim.get("min_natural_frequency (Hz)"),
        max_mass=lim.get("max_mass (kg)"),
        objective=p["optimization_criteria"],
    )
