# sqlite-render

A PyObjC window, an image rendered with SQLite doing the math... and then
discovering what SQLite is actually good at.

It started as a joke premise — *"Python is slow for math, so let's do the image
math in SQLite"* — and turned into a tour of where a database engine helps and
where it very much does not. Three renderers, each one a lesson.

Every script is self-contained: run with [`uv`](https://docs.astral.sh/uv/),
which reads the inline dependency metadata and pulls in PyObjC automatically.

```sh
./render.py                  # window
./render.py --save out.png   # render to PNG, no window
```

Quit any window with `Ctrl+C`, the red close button, or `Cmd+Q`.

---

## 1. Mandelbrot — the cautionary tale (`render.py`)

![Mandelbrot](out.png)

The original sin: compute the Mandelbrot set in SQLite with a recursive CTE.
It works, and it's **slow** — ~13s — because SQLite is a bytecode VM that can't
hold loop state in registers. Every iteration of every pixel becomes a
materialized row (~8.5M of them).

The punchline: the plain Python loop that replaced it runs the same math in
**0.74s — ~18× faster**. "Python is slow for math" was never the problem;
doing iterative math in a database was. `render.py` is now that fast pure-Python
loop. SQLite was the slow path the whole time.

## 2. Voronoi — set operations (`voronoi.py`)

![Voronoi](voronoi.png)

Forget per-pixel iteration. A Voronoi diagram is the shape SQLite *likes*: a
small table of colored seed points, cross-joined with every pixel, then
`GROUP BY pixel` keeping the nearest seed. SQLite's `MIN()`-with-bare-columns
rule gives **argmin for free** — the seed color rides along with the minimum
distance. Each cell is shaded by distance to its seed so it glows.

It's a genuine join + aggregation... but brute-force (~8.6M pixel×seed pairs),
so it's ~10s. Right tool, oversized intermediate.

## 3. Spinning torus — linear algebra as joins (`torus3d.py`)

![Torus](torus.png)

This is SQLite at its best. A rotation matrix is **precomputed** (cos/sin baked
in) and stored as a 9-row table. Rotating every point is a matrix×vector
multiply — which is exactly a `JOIN` + `GROUP BY SUM`. A covering index lets the
group-by *stream* instead of sort.

To make it **spin**, only the 9-row matrix table changes per frame; the
thousands of points are inserted once. The picture stops being *computed* and
starts being *looked up and joined* — and it flies (~0.2s for a static frame,
a smooth animated spin in the window).

---

## The lesson

| Render | What SQLite did | Time | Verdict |
|---|---|---|---|
| Mandelbrot | iterate z=z²+c (8.5M rows) | ~13s | wrong tool — iteration |
| Voronoi | cross-join + huge GROUP BY | ~10s | right shape, brute-force size |
| Torus | join precomputed matrix + SUM | ~0.2s | right tool — lookup + aggregate |

SQLite is slow at **arithmetic per element** and fast at **finding, joining,
and aggregating rows**. Use it as a database, not a compute kernel. The moment
the picture is *looked up and joined* instead of *iterated into existence*, it's
the right tool.
