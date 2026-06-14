# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Three standalone macOS renderers that draw into a PyObjC (Cocoa) window. The
project's theme is comparing where SQLite helps with image generation and where
plain Python wins — see `README.md` for the full arc and benchmarks.

- `render.py` — Mandelbrot, **pure Python** loop (a SQLite recursive CTE was ~18× slower; kept as the cautionary tale).
- `voronoi.py` — Voronoi diagram via SQLite `CROSS JOIN` + `GROUP BY` argmin (the `MIN()`-with-bare-columns trick).
- `torus3d.py` — spinning 3D torus where rotation is a matrix×vector multiply done in SQL as `JOIN` + `GROUP BY SUM` against a precomputed 9-row matrix table.

## Running

Each script is self-contained with inline PEP 723 metadata; `uv` installs
PyObjC automatically. There is no build step, linter, or test suite.

```sh
./render.py                  # open the window (shebang is `uv run --script`)
uv run --script render.py    # equivalent
./render.py --save out.png   # render one frame to PNG, no window (use this to verify changes headlessly)
```

A window started with `app.run()` blocks. To smoke-test the GUI path without a
human, launch in the background and kill after a few seconds:
`uv run --script torus3d.py & sleep 6; pkill -INT -f torus3d.py`.
Quit a real window with `Ctrl+C`, the red close button, or `Cmd+Q`.

## Shared structure (all three scripts follow this shape)

1. A pixel producer returns a flat `bytearray` of `W*H*4` RGBA bytes, rows
   top-to-bottom — `render_pixels()` (static) or `frame_buffer(...)` (torus, per frame).
2. `make_rep(buf)` wraps those bytes in an `NSBitmapImageRep` via
   `rep.bitmapData()[:] = bytes(buf)`. **The byte layout the producer emits must
   stay exactly what this expects** — that contract is why the renderer can be
   swapped (SQL ↔ Python) without touching the Cocoa code.
3. `save_png()` / `show_window()` are the two output paths; `main()` picks via `--save`.

The `show_window()` block is duplicated across files on purpose (each script is
independently runnable). It sets activation policy, an `AppDelegate` that quits
on last window close, a minimal menu for `Cmd+Q`, and
`signal.signal(signal.SIGINT, signal.SIG_DFL)` so `Ctrl+C` works (the Cocoa run
loop won't otherwise deliver SIGINT to Python). Edits to quit behavior must be
applied to all three.

## SQLite usage notes (the project's actual point)

SQLite is slow at per-element iterative math and fast at finding/joining/
aggregating rows. When using it for rendering:

- Express math as set operations: matrix×vector is `JOIN` + `GROUP BY SUM`;
  nearest-neighbor is `GROUP BY` + `MIN()` carrying bare columns (argmin).
- Precompute and store (rotation matrices, color ramps) as tables and **look up
  instead of compute** — that's what makes the torus fast.
- Watch the intermediate size: a `CROSS JOIN` before `GROUP BY` materializes
  `rows × rows` (voronoi's ~8.6M pairs, the slow part).
- A covering index (e.g. `points(id, axis, val)` in `torus3d.py`) lets a
  `GROUP BY` stream instead of sort — measurably ~2× here.
- In the animated torus, only the 9-row `mat` table is rewritten per frame; the
  point cloud is inserted once.

## Conventions

- macOS / PyObjC only. Default git branch is `master`.
- When changing a renderer's math, verify with `--save out.png` and inspect the
  image; the conversation history shows the workflow is measure-then-change.
