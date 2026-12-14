"""Matchstick wireframe of the surface where block probability drops below a limit.

Cells with probability >= the threshold are "inside". Every side shared by an
inside cell and a cell below the threshold (including empty coordinates and the
ground) is outlined with four 1 cm matchsticks. Sticks shared by two sides are
placed once.
"""

import argparse
import json
import math

from main import BLOCK_SIZE, Block


class Matchstick:
    """A 1 cm stick between two corner points of the grid."""

    def __init__(self, a, b):
        self.start, self.end = sorted((a, b))

    def __eq__(self, other):
        return (self.start, self.end) == (other.start, other.end)

    def __hash__(self):
        return hash((self.start, self.end))


def side_corners(side):
    """The four corners of a side, in order around the square."""
    axis = next(i for i, d in enumerate(side.direction) if d)
    u, v = (i for i in range(3) if i != axis)
    base = list(side.block.position)
    if side.direction[axis] > 0:
        base[axis] += BLOCK_SIZE
    corners = []
    for du, dv in ((0, 0), (1, 0), (1, 1), (0, 1)):
        corner = base.copy()
        corner[u] += du * BLOCK_SIZE
        corner[v] += dv * BLOCK_SIZE
        corners.append(tuple(corner))
    return corners


def boundary_sides(probabilities, threshold):
    """Sides between a cell at or above the threshold and a cell below it."""
    inside = {pos for pos, p in probabilities.items() if p >= threshold}
    blocks = [Block(i, *pos) for i, pos in enumerate(sorted(inside), 1)]
    return inside, [side for block in blocks for side in block.sides.values()
                    if side.adjacent_position not in inside]


def matchsticks(sides):
    sticks = set()
    for side in sides:
        c = side_corners(side)
        sticks.update(Matchstick(a, b) for a, b in zip(c, c[1:] + c[:1]))
    return sorted(sticks, key=lambda s: (s.start, s.end))


TURN, TILT = math.radians(25), math.radians(24)  # camera angles


def project(point):
    """Screen x, screen y (downwards) and nearness, seen from front-right-above.

    The angles are deliberately not isometric, which would draw near and far
    sticks exactly on top of each other.
    """
    x, y, z = point
    away = x * math.sin(TURN) - y * math.cos(TURN)
    return (x * math.cos(TURN) + y * math.sin(TURN),
            away * math.sin(TILT) - z * math.cos(TILT),
            away * math.cos(TILT) + z * math.sin(TILT))


def save_svg(sticks, path, title, scale=150):
    ends = {p: project(p) for s in sticks for p in (s.start, s.end)}
    xs, ys, depths = zip(*ends.values())
    pad = 50
    width = (max(xs) - min(xs)) * scale + 2 * pad
    height = (max(ys) - min(ys)) * scale + 2 * pad + 30
    size = max(width, height)

    def screen(point):
        x, y, _ = ends[point]
        return ((x - min(xs)) * scale + (size - width) / 2 + pad,
                (y - min(ys)) * scale + (size - height) / 2 + pad + 30)

    def nearness(stick):  # 0 is the back of the structure, 1 the front
        depth = (ends[stick.start][2] + ends[stick.end][2]) / 2
        return (depth - min(depths)) / (max(depths) - min(depths))

    lines = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{size:.0f}" '
             f'height="{size:.0f}">',
             '<rect width="100%" height="100%" fill="white"/>',
             f'<text x="30" y="34" font-family="sans-serif" '
             f'font-size="20">{title}</text>']
    for stick in sorted(sticks, key=nearness):  # far sticks first
        (x1, y1), (x2, y2) = screen(stick.start), screen(stick.end)
        near = nearness(stick)
        # wooden shaft, then a red match head at one end
        hx, hy = x1 + (x2 - x1) * .86, y1 + (y2 - y1) * .86
        lines.append(
            f'<g opacity="{.3 + .7 * near:.2f}" stroke-linecap="round">'
            f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
            f'stroke="#c8964f" stroke-width="{4 + 3 * near:.1f}"/>'
            f'<line x1="{hx:.1f}" y1="{hy:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
            f'stroke="#b3261e" stroke-width="{6 + 4 * near:.1f}"/></g>')
    lines.append("</svg>")
    with open(path, "w") as file:
        file.write("\n".join(lines))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("probabilities", nargs="?",
                        default="probabilities.json")
    parser.add_argument("--threshold", type=float, default=5, help="percent")
    parser.add_argument("--out", default="matchsticks.json")
    parser.add_argument("--svg", default="matchsticks.svg")
    args = parser.parse_args()

    with open(args.probabilities) as file:
        data = json.load(file)
    probabilities = {(c["x"], c["y"], c["z"]): c["probability"]
                     for c in data["coordinates"]}
    inside, sides = boundary_sides(probabilities, args.threshold / 100)
    if not inside:
        parser.error(f"no coordinate reaches {args.threshold}%")
    sticks = matchsticks(sides)
    corners = {p for s in sticks for p in (s.start, s.end)}

    for z in sorted({z for _, _, z in inside}):
        print(f"z = {z}")
        xs = range(min(p[0] for p in inside), max(p[0] for p in inside) + 1)
        ys = range(max(p[1] for p in inside), min(p[1] for p in inside) - 1, -1)
        for y in ys:
            print("  " + " ".join("#" if (x, y, z) in inside else "." for x in xs))
    print(f"\n{len(inside)} cells at {args.threshold:g}% or more, "
          f"{len(sides)} boundary sides, {len(sticks)} matchsticks, "
          f"{len(corners)} corners")

    with open(args.out, "w") as file:
        json.dump({"source": args.probabilities,
                   "threshold_percent": args.threshold,
                   "sides": [{"block": list(s.block.position), "side": s.name}
                             for s in sides],
                   "matchsticks": [[list(s.start), list(s.end)] for s in sticks]},
                  file, indent=1)
    save_svg(sticks, args.svg,
             f"{len(sticks)} matchsticks: {args.threshold:g}% probability boundary")
    print(f"Saved {args.out} and {args.svg}")


if __name__ == "__main__":
    main()
