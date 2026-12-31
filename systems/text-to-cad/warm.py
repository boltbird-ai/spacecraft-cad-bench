import build123d as bd
from cad import model


@model
def warm():
    return bd.Box(20, 20, 5) - bd.Cylinder(3, 5)


if __name__ == "__main__":
    warm().export("warm.step")
