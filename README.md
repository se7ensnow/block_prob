# Random block buildings

Which cells around the first block is a random building of twenty 1 cm cubes
likely to fill? This project grows such buildings, keeps the ones that stand
without tipping over, and shows the result as a 3D matchstick model.

**Live model: https://se7ensnow.github.io/block_prob/**

## How a building is made

1. The first block stands on the ground at (0, 0, 0).
2. Each next block is joined to a free side picked at random, never underground.
3. The blocks are glued, so the building stands only if its center of mass is
   strictly inside the area its ground blocks cover. Buildings that would tip
   over are left out.

Turned and mirrored copies of a building are equally likely, so their counts
are averaged. Tall buildings are too rare to wait for: they are grown straight
to the chosen height and weighted by how likely ordinary growth was to make
them.

## Files

| File | What it does |
|---|---|
| `main.py` | Builds one building, checks that it stands, and estimates probabilities |
| `matchsticks.py` | Outlines the cells at or above a threshold with matchsticks |
| `heights.py` | Probabilities for every exact height, 1 to 20 cm |
| `make_3d.py` | Puts the data into `docs/index.html`, the published page |

The `probabilities*.json` and `matchsticks.*` files are saved results.

## Run it

Python 3 with the standard library only.

```bash
python3 main.py --seed 90
```

This prints one building and overwrites `probabilities.json` with a quick,
rougher estimate. Use `--trials 0` to skip the estimate.

## Rebuild the page

```bash
python3 main.py --seed 1 --trials 10000000
python3 matchsticks.py
python3 heights.py
python3 make_3d.py
```

`heights.py` takes several minutes and uses every processor core. The page is
served by GitHub Pages from the `docs` folder of the `main` branch.
