#!/bin/sh
# Pictures of every design in results/designs that has none yet, into results/renders.
#   BLENDER_PYTHON=<python 3.13 with bpy> sh render/all.sh
set -e
cd "$(dirname "$0")/.."
mkdir -p results/renders
work=$(mktemp -d)
for step in results/designs/*.step; do
  name=$(basename "$step" .step)
  [ -f "results/renders/$name.webp" ] && continue
  case=$(echo "${name%%-*}" | tr a-z A-Z)
  # A design the checker could not analyse has no stress to show.
  python render/prepare.py "$step" "dataset/cases/$case/problem.json" "$work/$name.npz" || { echo "skipped $name"; continue; }
  "$BLENDER_PYTHON" render/render.py "$work/$name.npz" "$PWD/results/renders/$name.webp" --size 1200x780 --stress
done
