"""Build a random building from 1 cm cubes and check whether it stands up.

Blocks sit on a 1 cm grid and join face to face. Joined blocks are treated as
glued, so the building is one rigid body standing on the ground (z = 0).
Only buildings that stand, without tipping over, are built and counted.

It also estimates, for every coordinate, the probability that a random building
has a block there, by generating many buildings and counting. With --height,
the answer is for buildings of exactly that height. Tall ones are far too rare
to wait for, so they are grown straight to that height and each one is weighted
by how likely ordinary growth was to build it.

Turning or mirroring a building about the vertical line through its first block
gives an equally likely building, so each cell's count is averaged with those of
its turned and mirrored cells.
"""

import argparse
import json
import math
import os
import random
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from fractions import Fraction
from typing import NamedTuple

BLOCK_SIZE = 1  # cm
CHUNK = 100_000  # buildings per batch of counting work
PATIENCE = 20_000  # tries at a height before building straight to it
CANDIDATES = 20_000  # weighted buildings a rare-height building is drawn from

# Side name -> direction the side faces.
DIRECTIONS = {
    "left": (-1, 0, 0),
    "right": (1, 0, 0),
    "front": (0, -1, 0),
    "back": (0, 1, 0),
    "bottom": (0, 0, -1),
    "top": (0, 0, 1),
}
OPPOSITE = {
    "left": "right", "right": "left",
    "front": "back", "back": "front",
    "bottom": "top", "top": "bottom",
}


class Side:
    """One of the six faces of a block."""

    def __init__(self, block, name):
        self.block = block
        self.name = name
        self.direction = DIRECTIONS[name]
        self.neighbor = None  # the Block joined to this side, if any

    @property
    def is_free(self):
        return self.neighbor is None

    @property
    def adjacent_position(self):
        """Position a block would have if it were joined to this side."""
        return tuple(p + d * BLOCK_SIZE
                     for p, d in zip(self.block.position, self.direction))

    def __repr__(self):
        return f"Side({self.name} of block {self.block.id})"


class Block:
    """A cube. (x, y, z) is its left-front-bottom corner, in cm."""

    def __init__(self, id, x, y, z):
        self.id = id
        self.x, self.y, self.z = x, y, z
        self.sides = {name: Side(self, name) for name in DIRECTIONS}

    @property
    def position(self):
        return self.x, self.y, self.z

    @property
    def center(self):
        half = Fraction(BLOCK_SIZE, 2)
        return self.x + half, self.y + half, self.z + half

    @property
    def footprint(self):
        """The four (x, y) corners of the block seen from above."""
        s = BLOCK_SIZE
        return [(self.x, self.y), (self.x + s, self.y),
                (self.x + s, self.y + s), (self.x, self.y + s)]

    def __repr__(self):
        return f"Block({self.id}, x={self.x}, y={self.y}, z={self.z})"


class Building:
    def __init__(self):
        self.blocks = {}  # position -> Block

    @classmethod
    def generate(cls, count=20, rng=random, height=None):
        """Random building that stands, optionally exactly `height` blocks high."""
        check_size(count, height)
        for _ in range(PATIENCE):
            positions = random_positions(count, rng)
            if height is None or height_of(positions) == height:
                building = cls.from_positions(positions)
                if building.is_stable():
                    return building
        return cls.from_positions(rare_positions(count, height, rng))

    @classmethod
    def from_positions(cls, positions):
        """Building with blocks at these positions, added in this order."""
        building = cls()
        for position in positions:
            building.add_block(*position)
        return building

    @property
    def height(self):
        """Height in blocks, which is also the height in cm."""
        return height_of(self.blocks)

    def add_block(self, x, y, z):
        """Add a block and join it to every block it touches."""
        if z < 0:
            raise ValueError("a block cannot be below the ground")
        if (x, y, z) in self.blocks:
            raise ValueError(f"there is already a block at {(x, y, z)}")

        block = Block(len(self.blocks) + 1, x, y, z)
        neighbors = {name: self.blocks[side.adjacent_position]
                     for name, side in block.sides.items()
                     if side.adjacent_position in self.blocks}
        if self.blocks and not neighbors:
            raise ValueError(f"a block at {(x, y, z)} would not touch the building")

        for name, neighbor in neighbors.items():
            block.sides[name].neighbor = neighbor
            neighbor.sides[OPPOSITE[name]].neighbor = block
        self.blocks[block.position] = block
        return block

    def free_sides(self):
        """Sides where another block fits: not covered and not underground."""
        return [side for block in self.blocks.values()
                for side in block.sides.values()
                if side.is_free and side.adjacent_position[2] >= 0]

    # --- stability ---------------------------------------------------------

    def center_of_mass(self):
        """All blocks weigh the same, so this is the average block center."""
        centers = [block.center for block in self.blocks.values()]
        return tuple(sum(axis) / len(centers) for axis in zip(*centers))

    def support_polygon(self):
        """Outline (counter-clockwise) of the area the building stands on."""
        return convex_hull(corner for block in self.blocks.values()
                           if block.z == 0 for corner in block.footprint)

    def stability_margin(self):
        """Distance in cm from the center of mass to the nearest tipping edge.

        Positive: inside the support polygon, the building stands.
        Zero: balanced exactly on an edge, the slightest push tips it.
        Negative: past an edge, the building falls over.
        """
        polygon = self.support_polygon()
        if not polygon:
            raise ValueError("no block is standing on the ground")
        x, y, _ = self.center_of_mass()
        return min(
            float(cross(a, b, (x, y))) / math.dist(a, b)
            for a, b in zip(polygon, polygon[1:] + polygon[:1])
        )

    def is_stable(self):
        return self.stability_margin() > 0

    # --- output ------------------------------------------------------------

    def save(self, path):
        """Write the coordinates of every block, and the verdict, to JSON."""
        data = {
            "unit": "cm",
            "block_size": BLOCK_SIZE,
            "stable": self.is_stable(),
            "stability_margin": self.stability_margin(),
            "center_of_mass": [float(c) for c in self.center_of_mass()],
            "blocks": [{"id": b.id, "x": b.x, "y": b.y, "z": b.z}
                       for b in self.blocks.values()],
        }
        with open(path, "w") as file:
            json.dump(data, file, indent=2)

    def layers(self):
        """Text floor plans, ground first. Left to right is x, upwards is y."""
        xs, ys, zs = (sorted(set(axis)) for axis in zip(*self.blocks))
        floors = []
        for z in zs:
            rows = [" ".join("#" if (x, y, z) in self.blocks else "."
                             for x in xs) for y in reversed(ys)]
            floors.append(f"z = {z}\n" + "\n".join(rows))
        return "\n\n".join(floors)


def cross(a, b, p):
    """Positive if p is to the left of the line a -> b, zero if on it."""
    return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])


def convex_hull(points):
    """Smallest convex polygon around the points (Andrew's monotone chain)."""
    points = sorted(set(points))

    def half(points):
        chain = []
        for p in points:
            while len(chain) >= 2 and cross(chain[-2], chain[-1], p) <= 0:
                chain.pop()
            chain.append(p)
        return chain[:-1]

    return half(points) + half(points[::-1])


def random_positions(count, rng=random):
    """Block positions of a random building, in the order they were added.

    Starts with one block on the ground, then joins each new block to a random
    free side. Picking any side and retrying when it is covered or underground
    gives every free side the same chance.
    """
    positions = [(0, 0, 0)]
    taken = set(positions)
    directions = list(DIRECTIONS.values())
    while len(positions) < count:
        x, y, z = rng.choice(positions)
        dx, dy, dz = rng.choice(directions)
        new = (x + dx * BLOCK_SIZE, y + dy * BLOCK_SIZE, z + dz * BLOCK_SIZE)
        if new[2] >= 0 and new not in taken:
            positions.append(new)
            taken.add(new)
    return positions


def height_of(positions):
    return max(z for _, _, z in positions) // BLOCK_SIZE + 1


def check_size(count, height=None):
    if count < 1:
        raise ValueError("a building needs at least one block")
    if height is not None and not 1 <= height <= count:
        raise ValueError(f"{count} blocks can be 1 to {count} high, not {height}")


class Estimate(NamedTuple):
    probabilities: dict  # (x, y, z) -> probability of being inside a block
    trials: int          # buildings grown
    share: float         # share of all random buildings with the wanted height
    stable: float        # share of those that stand; only they are counted


def row_length(count):
    """Cells are packed into one integer, x + row * y + layer * z, with
    layer = row * row. This row is wide enough that the sum of a building's
    cells still unpacks into the sum of their x and the sum of their y."""
    return 2 * count * count + 1


def stands(cells, row):
    """Building.is_stable() for packed cells, in whole numbers only: is the
    center of mass strictly inside the area the ground blocks cover?"""
    n = len(cells)
    layer = row * row
    half = layer // 2  # cells up to here are on the ground
    offset = row // 2
    sum_y, sum_x = divmod((sum(cells) + half) % layer, row)
    px = 2 * (sum_x - offset) + n  # 2n times the center of mass
    py = 2 * (sum_y - offset) + n
    x, inside_x = divmod(px, 2 * n)
    y, inside_y = divmod(py, 2 * n)
    if inside_x and inside_y and x + row * y in cells:
        return True  # strictly above one block on the ground
    corners = []
    for cell in cells:
        if cell <= half:
            y, x = divmod(cell + half, row)
            left, front = 2 * n * (x - offset), 2 * n * (y - offset)
            right, back = left + 2 * n, front + 2 * n
            corners += ((left, front), (right, front),
                        (right, back), (left, back))
    hull = convex_hull(corners)
    return all(cross(a, b, (px, py)) > 0
               for a, b in zip(hull, hull[1:] + hull[:1]))


def count_cells(seed, count, trials):
    """Grow `trials` random buildings and count how often each cell is filled
    in those that stand. Returns (hits by packed cell, buildings that stand).

    Same growth rule as random_positions, but with packed cells, which is about
    twice as fast.
    """
    rand = random.Random(seed).random
    row = row_length(count)
    layer = row * row
    ground = -(layer // 2)  # every packed cell below this is underground
    steps = (-1, 1, -row, row, -layer, layer)
    hits = Counter()
    standing = 0
    for _ in range(trials):
        cells = [0]
        taken = {0}
        size = 1
        while size < count:
            block, side = divmod(int(rand() * 6 * size), 6)
            new = cells[block] + steps[side]
            if new >= ground and new not in taken:
                cells.append(new)
                taken.add(new)
                size += 1
        if stands(cells, row):
            standing += 1
            hits.update(cells)
    return hits, standing


def height_plan(count, height):
    """Table that steers grow_to_height: entry [n][r] rates the chance of going
    up r more times, starting when the building has n blocks."""
    plan = [[0.0] * height for _ in range(count + 1)]
    plan[count][0] = 1.0
    for n in range(count - 1, 0, -1):
        plan[n][0] = 1.0
        for r in range(1, height):
            plan[n][r] = plan[n + 1][r] + plan[n + 1][r - 1] / (n + 3)
    return plan


def grow_to_height(count, height, plan, rand):
    """Grow one building exactly `height` high. Returns (packed cells, weight).

    Each step first decides whether to go up a floor, steered by `plan`, and
    then picks a free side that does that. The weight is the chance that
    ordinary growth takes the same step, divided by the chance it was taken
    here. So weighted counts match ordinary growth, and the average weight is
    the share of ordinary buildings that are `height` high.
    """
    row = row_length(count)
    layer = row * row
    ground = -(layer // 2)
    steps = (-1, 1, -row, row, -layer, layer)
    cells = [0]
    taken = {0}
    top = [0]  # cells of the highest floor: their tops are the only way up
    level = 0
    free = 5   # free sides of the whole building
    rises = height - 1  # floors still to add
    weight = 1.0
    for n in range(1, count):
        up = 0.0
        if rises:
            stay = plan[n + 1][rises]
            rise = len(top) / (free - len(top)) * plan[n + 1][rises - 1]
            up = rise / (rise + stay) if stay else 1.0
        if up and rand() < up:
            new = top[int(rand() * len(top))] + layer
            weight *= len(top) / free / up
            top = [new]
            level += 1
            rises -= 1
        else:
            weight *= (free - len(top)) / free / (1 - up)
            limit = ground + (level + 1) * layer  # first cell above the top
            while True:
                block, side = divmod(int(rand() * 6 * n), 6)
                new = cells[block] + steps[side]
                if ground <= new < limit and new not in taken:
                    break
            if new >= limit - layer:
                top.append(new)
        touching = sum(new + step in taken for step in steps)
        free += 6 - 2 * touching - (new < ground + layer)
        cells.append(new)
        taken.add(new)
    return cells, weight


def rare_positions(count, height, rng=random):
    """Block positions of a random standing building of a height too rare to
    wait for.

    Draws one of the CANDIDATES weighted buildings that stand, each in
    proportion to its weight. This comes very close to waiting for ordinary
    growth to build one.
    """
    row = row_length(count)
    plan = height_plan(count, height)
    grown = [grow_to_height(count, height, plan, rng.random)
             for _ in range(CANDIDATES)]
    cells, = rng.choices([cells for cells, _ in grown],
                         [weight if stands(cells, row) else 0
                          for cells, weight in grown])
    return [unpack(cell, count) for cell in cells]


def count_weighted(seed, count, height, trials):
    """Weighted hits by packed cell in the standing ones of `trials` buildings
    exactly `height` high, the total weight of all of them, and the total weight
    of those that stand."""
    rand = random.Random(seed).random
    row = row_length(count)
    plan = height_plan(count, height)
    hits = defaultdict(float)
    total = standing = 0.0
    for _ in range(trials):
        cells, weight = grow_to_height(count, height, plan, rand)
        total += weight
        if stands(cells, row):
            standing += weight
            for cell in cells:
                hits[cell] += weight
    return hits, total, standing


def unpack(cell, count):
    """(x, y, z) of a packed cell."""
    row = row_length(count)
    z, rest = divmod(cell + row * row // 2, row * row)
    y, x = divmod(rest, row)
    offset = row // 2
    return tuple(n * BLOCK_SIZE for n in (x - offset, y - offset, z))


def mirror_images(x, y, z):
    """The 8 places a cell lands when turned or mirrored about the first block."""
    return [(sx * a, sy * b, z) for a, b in ((x, y), (y, x))
            for sx in (1, -1) for sy in (1, -1)]


def symmetrized(hits, total):
    """Probability of every cell, averaged over its turned and mirrored cells."""
    probabilities = {}
    for position in hits:
        if position not in probabilities:
            images = mirror_images(*position)
            share = sum(hits.get(image, 0) for image in images) / (8 * total)
            probabilities.update(dict.fromkeys(images, min(share, 1.0)))
    return probabilities


def block_probabilities(count=20, trials=10_000, rng=random, height=None,
                        workers=1):
    """Estimate the probability that each coordinate is inside a block.

    Grows `trials` random buildings and counts the ones that stand, so the
    result answers "given that the building stands, how likely is a block
    here?". With `height`, all of them are exactly that high and weighted,
    which works for any height.

    (x, y, z) names the 1 cm cell with its left-front-bottom corner there, the
    same way blocks are positioned. Coordinates that no standing building
    reached, even turned or mirrored, are left out: their estimate is 0. Every
    building starts at (0, 0, 0), so that one is always 1.

    `workers` processes share the work. The result depends only on the state of
    `rng`, not on how many there are.
    """
    check_size(count, height)
    if trials < 1:
        raise ValueError("at least one trial is needed")
    jobs = []
    for done in range(0, trials, CHUNK):
        size = min(CHUNK, trials - done)
        seed = rng.getrandbits(64)
        jobs.append((seed, count, size) if height is None
                    else (seed, count, height, size))
    work = count_cells if height is None else count_weighted
    pool = None
    if workers > 1 and len(jobs) > 1:
        pool = ProcessPoolExecutor(workers)
    hits = defaultdict(float)
    total = standing = 0
    try:
        for result in (pool.map if pool else map)(work, *zip(*jobs)):
            if height is None:
                found, kept = result  # every building weighs 1
            else:
                found, weight, kept = result
                total += weight
            standing += kept
            for cell, n in found.items():
                hits[cell] += n
    finally:
        if pool:
            pool.shutdown()
    if height is None:
        total = trials
    if not standing:
        raise ValueError("none of the buildings stood: use more trials")
    positions = {unpack(cell, count): n for cell, n in hits.items()}
    return Estimate(symmetrized(positions, standing), trials, total / trials,
                    standing / total)


def probability_maps(probabilities, smallest=0.01):
    """Text floor plans of the probabilities, in percent, ground first.

    Only rows, columns and floors that reach `smallest` somewhere are shown.
    """
    shown = [pos for pos, p in probabilities.items() if p >= smallest]
    xs, ys, zs = (range(min(axis), max(axis) + 1) for axis in zip(*shown))
    floors = []
    for z in zs:
        rows = [f"z = {z}", "   y\\x" + "".join(f"{x:>5}" for x in xs)]
        for y in reversed(ys):
            cells = (probabilities.get((x, y, z), 0) for x in xs)
            rows.append(f"{y:>6}" + "".join(
                f"{100 * p:>5.0f}" if p >= smallest else "    ." for p in cells))
        floors.append("\n".join(rows))
    return "\n\n".join(floors)


def save_probabilities(estimate, path, count, height=None):
    """Write the probability of every coordinate to JSON, most likely first."""
    ranked = sorted(estimate.probabilities.items(),
                    key=lambda item: (-item[1], item[0]))
    data = {
        "unit": "cm",
        "blocks_per_building": count,
        "height": height,  # null means any height
        "only_standing": True,
        "buildings_grown": estimate.trials,
        "share_of_all_buildings": estimate.share,
        "share_that_stand": estimate.stable,
        "coordinates": [{"x": x, "y": y, "z": z, "probability": p}
                        for (x, y, z), p in ranked],
    }
    with open(path, "w") as file:
        json.dump(data, file, indent=2)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--blocks", type=int, default=20, help="number of blocks")
    parser.add_argument("--seed", type=int, help="repeat the same random building")
    parser.add_argument("--out", default="building.json", help="coordinates file")
    parser.add_argument("--height", type=int,
                        help="only use buildings exactly this many blocks high")
    parser.add_argument("--trials", type=int, default=10_000,
                        help="buildings used to estimate probabilities (0 to skip)")
    parser.add_argument("--prob-out", default="probabilities.json",
                        help="probabilities file")
    parser.add_argument("--workers", type=int, default=os.cpu_count(),
                        help="processes used for counting")
    args = parser.parse_args()
    if args.trials < 0:
        parser.error("--trials cannot be negative")

    rng = random.Random(args.seed)
    try:
        building = Building.generate(args.blocks, rng, args.height)
    except ValueError as error:
        parser.error(str(error))

    print("Block coordinates (cm):")
    for block in building.blocks.values():
        print(f"  {block.id:>3}: x={block.x:>3}  y={block.y:>3}  z={block.z:>3}")
    print(f"\nFloor plans:\n\n{building.layers()}\n")

    x, y, z = (float(c) for c in building.center_of_mass())
    margin = building.stability_margin()
    print(f"Height: {building.height} cm")
    print(f"Center of mass: ({x:.2f}, {y:.2f}, {z:.2f})")
    if margin > 0:
        print(f"STABLE: {margin:.2f} cm inside the support area")
    elif margin == 0:
        print("UNSTABLE: balanced exactly on an edge")
    else:
        print(f"UNSTABLE: falls over, {-margin:.2f} cm past a tipping edge")

    building.save(args.out)
    print(f"Saved to {args.out}")

    if args.trials:
        try:
            estimate = block_probabilities(args.blocks, args.trials, rng,
                                           args.height, args.workers)
        except ValueError as error:
            parser.error(str(error))
        kind = "random buildings"
        if args.height:
            kind += f" exactly {args.height} high"
            print(f"\n{100 * estimate.share:.3g}% of random buildings are "
                  f"{args.height} high")
        print(f"\n{100 * estimate.stable:.3g}% of the buildings grown stand; "
              f"the rest are left out")
        print(f"\nProbability (%) that a coordinate is inside a block, "
              f"from {estimate.trials} {kind} ('.' is under 1%):\n")
        print(probability_maps(estimate.probabilities))
        save_probabilities(estimate, args.prob_out, args.blocks, args.height)
        print(f"\nSaved all {len(estimate.probabilities)} coordinates "
              f"to {args.prob_out}")


if __name__ == "__main__":
    main()
