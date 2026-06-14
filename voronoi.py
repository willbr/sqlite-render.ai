#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["pyobjc-framework-Cocoa"]
# ///
"""A pretty picture built from SQLite's actual strengths: a Voronoi diagram.

No per-pixel iteration. The whole image is one set operation: cross-join every
pixel with a small table of colored seed points, then GROUP BY pixel and keep
the nearest seed. SQLite's MIN()-with-bare-columns rule gives us argmin for
free -- the seed color travels along with the minimum distance. Each cell is
shaded by distance to its seed so it glows from the center.

PyObjC just shows the bytes.

  ./voronoi.py                 # open a window
  ./voronoi.py --save out.png  # render to a PNG and exit
"""

import sys
import time
import math
import colorsys
import sqlite3

W, H = 640, 480
NSEEDS = 28
SCALE = 150.0          # how far a cell's glow reaches before going dark


def make_seeds():
    """A tiny input table: scattered points, each a vivid color off the wheel."""
    import random
    random.seed(7)
    seeds = []
    for k in range(NSEEDS):
        x = random.uniform(0, W - 1)
        y = random.uniform(0, H - 1)
        r, g, b = colorsys.hsv_to_rgb(k / NSEEDS, 0.85, 1.0)
        seeds.append((k, x, y, int(r * 255), int(g * 255), int(b * 255)))
    return seeds


# The picture IS this query. pixels x seeds -> nearest seed per pixel, shaded.
QUERY = """
WITH RECURSIVE
  px(i) AS (SELECT 0 UNION ALL SELECT i+1 FROM px WHERE i < :W - 1),
  py(j) AS (SELECT 0 UNION ALL SELECT j+1 FROM py WHERE j < :H - 1),
  pixels(i, j) AS (SELECT i, j FROM px, py),
  -- every (pixel, seed) pair with its squared distance
  pairs(i, j, r, g, b, d2) AS (
    SELECT i, j, s.r, s.g, s.b, (i - s.x)*(i - s.x) + (j - s.y)*(j - s.y)
    FROM pixels, seeds AS s
  )
-- GROUP BY pixel; MIN(d2) picks the nearest seed and drags its r,g,b along.
-- shade = fade the cell's color out with distance from the seed (a soft glow).
SELECT
  CAST(r * MAX(0.15, 1.0 - sqrt(MIN(d2)) / :scale) AS INT),
  CAST(g * MAX(0.15, 1.0 - sqrt(MIN(d2)) / :scale) AS INT),
  CAST(b * MAX(0.15, 1.0 - sqrt(MIN(d2)) / :scale) AS INT)
FROM pairs
GROUP BY i, j
ORDER BY j, i;
"""


def render_pixels():
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE seeds(id INT, x REAL, y REAL, r INT, g INT, b INT)")
    db.executemany("INSERT INTO seeds VALUES (?,?,?,?,?,?)", make_seeds())

    t0 = time.time()
    rows = db.execute(QUERY, {"W": W, "H": H, "scale": SCALE}).fetchall()
    print(f"SQLite rendered {len(rows)} pixels in {time.time() - t0:.2f}s")

    buf = bytearray(W * H * 4)
    k = 0
    for r, g, b in rows:
        buf[k] = r
        buf[k + 1] = g
        buf[k + 2] = b
        buf[k + 3] = 255
        k += 4
    return buf


def make_rep(buf):
    from Cocoa import NSBitmapImageRep, NSDeviceRGBColorSpace

    rep = NSBitmapImageRep.alloc().initWithBitmapDataPlanes_pixelsWide_pixelsHigh_bitsPerSample_samplesPerPixel_hasAlpha_isPlanar_colorSpaceName_bytesPerRow_bitsPerPixel_(
        None, W, H, 8, 4, True, False, NSDeviceRGBColorSpace, W * 4, 32
    )
    rep.bitmapData()[:] = bytes(buf)
    return rep


def save_png(rep, path):
    from Cocoa import NSBitmapImageFileTypePNG

    data = rep.representationUsingType_properties_(NSBitmapImageFileTypePNG, None)
    data.writeToFile_atomically_(path, True)
    print(f"wrote {path}")


def show_window(rep):
    import signal
    from Cocoa import (
        NSApplication, NSApplicationActivationPolicyRegular, NSWindow, NSImage,
        NSImageView, NSBackingStoreBuffered, NSMakeRect, NSObject, NSMenu,
        NSMenuItem, NSWindowStyleMaskTitled, NSWindowStyleMaskClosable,
        NSWindowStyleMaskMiniaturizable,
    )

    # Ctrl+C: the Cocoa run loop won't hand SIGINT to Python, so let the OS
    # default handler terminate the process directly.
    signal.signal(signal.SIGINT, signal.SIG_DFL)

    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyRegular)

    # Red close button quits the app, not just the window.
    class AppDelegate(NSObject):
        def applicationShouldTerminateAfterLastWindowClosed_(self, sender):
            return True

    delegate = AppDelegate.alloc().init()
    app.setDelegate_(delegate)

    # Minimal menu bar so Cmd+Q works.
    menubar = NSMenu.alloc().init()
    item = NSMenuItem.alloc().init()
    menubar.addItem_(item)
    app.setMainMenu_(menubar)
    appmenu = NSMenu.alloc().init()
    appmenu.addItem_(NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
        "Quit", "terminate:", "q"))
    item.setSubmenu_(appmenu)
    style = (NSWindowStyleMaskTitled | NSWindowStyleMaskClosable
             | NSWindowStyleMaskMiniaturizable)
    win = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
        NSMakeRect(0, 0, W, H), style, NSBackingStoreBuffered, False
    )
    win.setTitle_("Voronoi (SQLite)")
    img = NSImage.alloc().initWithSize_((W, H))
    img.addRepresentation_(rep)
    view = NSImageView.alloc().initWithFrame_(NSMakeRect(0, 0, W, H))
    view.setImage_(img)
    win.setContentView_(view)
    win.center()
    win.makeKeyAndOrderFront_(None)
    app.activateIgnoringOtherApps_(True)
    app.run()


def main():
    rep = make_rep(render_pixels())
    if "--save" in sys.argv:
        save_png(rep, sys.argv[sys.argv.index("--save") + 1])
    else:
        show_window(rep)


if __name__ == "__main__":
    main()
