"""Probability of every coordinate, for standing buildings of each exact height.

Writes probabilities_by_height.json, which make_3d.py puts into the page.
"""

import argparse
import json
import os
import random

from main import block_probabilities

SMALLEST = 0.001  # probabilities below this are left out of the file


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--blocks", type=int, default=20, help="number of blocks")
    parser.add_argument("--trials", type=int, default=5_000_000,
                        help="buildings counted for each height")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--workers", type=int, default=os.cpu_count())
    args = parser.parse_args()

    rng = random.Random(args.seed)
    heights = {}
    for height in range(1, args.blocks + 1):
        estimate = block_probabilities(args.blocks, args.trials, rng, height,
                                       args.workers)
        cells = [[*position, round(p, 5)]
                 for position, p in sorted(estimate.probabilities.items())
                 if p >= SMALLEST]
        heights[height] = {"share_of_all_buildings": estimate.share,
                           "share_that_stand": estimate.stable,
                           "coordinates": cells}
        print(f"{height:>2} high: {estimate.share:.3g} of all buildings, "
              f"{estimate.stable:.1%} of them stand, "
              f"{len(cells)} coordinates", flush=True)

    standing = 0
    for entry in heights.values():
        entry["share"] = (entry["share_of_all_buildings"]
                          * entry["share_that_stand"])
        standing += entry["share"]
    for entry in heights.values():
        entry["share"] /= standing  # share of the buildings that stand

    data = {"unit": "cm", "blocks_per_building": args.blocks,
            "buildings_per_height": args.trials, "heights": heights}
    with open("probabilities_by_height.json", "w") as file:
        json.dump(data, file, separators=(",", ":"))
    print(f"Saved probabilities_by_height.json ({standing:.2%} of all "
          f"buildings stand)")


if __name__ == "__main__":
    main()
