#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["pyobjc-framework-Cocoa"]
# ///
"""A spinning 3D torus where SQLite does the linear algebra -- as joins.

The trick that plays to SQLite's strengths:

  * The rotation matrix is PRECOMPUTED (its 9 entries are cos/sin baked in
    Python) and stored as a 9-row table mat(r, c, v). SQLite never calls a
    trig function -- the trig is already a lookup.

  * Rotating every point is a matrix x vector multiply, which is exactly a
    JOIN + GROUP BY SUM:   out[i] = SUM over k of  M[i,k] * p[k].
    One GROUP BY with conditional sums builds x, y, z per point in a single
    streaming pass (a covering index keeps it from sorting). No iteration.

  * To SPIN it, only the 9-row matrix table changes per frame. The thousands
    of points are inserted once; each frame re-runs the same join.

Python generates the point cloud once and splats each frame; PyObjC animates.

  ./torus3d.py                 # spinning window
  ./torus3d.py --save out.png  # one frame to PNG
"""

import sys
import time
import math
import sqlite3

W, H = 640, 480
NU, NV = 130, 60          # torus resolution -> NU*NV points
R0, R1 = 1.0, 0.42        # major / minor radius
PARAMS = {"cx": W / 2, "cy": H / 2, "f": 430.0, "dist": 3.2}

# Precomputed splat stamp (a small filled disc) as flat byte offsets, and a
# depth -> color ramp. Both are lookup tables built once -- no per-pixel math.
RAD = 2
OFFS = [(dy * W + dx) * 4
        for dy in range(-RAD, RAD + 1) for dx in range(-RAD, RAD + 1)
        if dx * dx + dy * dy <= RAD * RAD]
RAMP = [(int(80 * t * t), int(120 + 135 * t), int(160 + 95 * t))
        for t in (i / 255.0 for i in range(256))]   # near -> bright cyan-white

# Rotate by joining points to the matrix; conditional SUM pivots to x,y,z in one
# GROUP BY. Project with perspective; far points first so near ones paint over.
QUERY = """
WITH pt(id, x, y, z) AS (
  SELECT p.id,
    SUM(CASE WHEN m.r = 0 THEN m.v * p.val END),
    SUM(CASE WHEN m.r = 1 THEN m.v * p.val END),
    SUM(CASE WHEN m.r = 2 THEN m.v * p.val END)
  FROM points p JOIN mat m ON m.c = p.axis
  GROUP BY p.id
)
SELECT
  CAST(:cx + :f * x / (z + :dist) AS INT),
  CAST(:cy - :f * y / (z + :dist) AS INT),
  z + :dist
FROM pt
ORDER BY (z + :dist) DESC;
"""


def torus_points():
    """Long-format point cloud: 3 rows per point -> (id, axis, value)."""
    pts = []
    pid = 0
    for iu in range(NU):
        u = 2 * math.pi * iu / NU
        for iv in range(NV):
            v = 2 * math.pi * iv / NV
            x = (R0 + R1 * math.cos(v)) * math.cos(u)
            y = (R0 + R1 * math.cos(v)) * math.sin(u)
            z = R1 * math.sin(v)
            pts.append((pid, 0, x))
            pts.append((pid, 1, y))
            pts.append((pid, 2, z))
            pid += 1
    return pts


def rotation_matrix(ax, ay):
    """Precompute Rx(ax) @ Ry(ay). The cos/sin are baked in here, per frame."""
    cx, sx = math.cos(ax), math.sin(ax)
    cy, sy = math.cos(ay), math.sin(ay)
    Ry = [[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]]
    Rx = [[1, 0, 0], [0, cx, -sx], [0, sx, cx]]
    M = [[sum(Rx[i][k] * Ry[k][j] for k in range(3)) for j in range(3)]
         for i in range(3)]
    return [(i, j, M[i][j]) for i in range(3) for j in range(3)]


def setup_db():
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE points(id INT, axis INT, val REAL)")
    db.execute("CREATE TABLE mat(r INT, c INT, v REAL)")
    db.executemany("INSERT INTO points VALUES (?,?,?)", torus_points())
    # Covering index: lets GROUP BY id stream instead of sort (~2x faster).
    db.execute("CREATE INDEX pi ON points(id, axis, val)")
    return db


def frame_buffer(db, ax, ay):
    """Swap in this frame's rotation matrix, rotate+project in SQL, splat."""
    db.execute("DELETE FROM mat")
    db.executemany("INSERT INTO mat VALUES (?,?,?)", rotation_matrix(ax, ay))
    pts = db.execute(QUERY, PARAMS).fetchall()

    dmin = min(d for _, _, d in pts)
    dmax = max(d for _, _, d in pts)
    inv = 255.0 / (dmax - dmin + 1e-9)

    buf = bytearray(W * H * 4)
    for sx, sy, d in pts:
        if sx < RAD or sx >= W - RAD or sy < RAD or sy >= H - RAD:
            continue
        r, g, b = RAMP[int((d - dmin) * inv)]
        base = (sy * W + sx) * 4
        for o in OFFS:
            k = base + o
            buf[k] = r
            buf[k + 1] = g
            buf[k + 2] = b
            buf[k + 3] = 255
    return buf


def make_rep(buf):
    from Cocoa import NSBitmapImageRep, NSDeviceRGBColorSpace

    rep = NSBitmapImageRep.alloc().initWithBitmapDataPlanes_pixelsWide_pixelsHigh_bitsPerSample_samplesPerPixel_hasAlpha_isPlanar_colorSpaceName_bytesPerRow_bitsPerPixel_(
        None, W, H, 8, 4, True, False, NSDeviceRGBColorSpace, W * 4, 32
    )
    rep.bitmapData()[:] = bytes(buf)
    return rep


def image_from_buf(buf):
    from Cocoa import NSImage
    img = NSImage.alloc().initWithSize_((W, H))
    img.addRepresentation_(make_rep(buf))
    return img


def save_png(buf, path):
    from Cocoa import NSBitmapImageFileTypePNG
    data = make_rep(buf).representationUsingType_properties_(NSBitmapImageFileTypePNG, None)
    data.writeToFile_atomically_(path, True)
    print(f"wrote {path}")


def show_window(db):
    import signal
    from Cocoa import (
        NSApplication, NSApplicationActivationPolicyRegular, NSWindow,
        NSImageView, NSBackingStoreBuffered, NSMakeRect, NSObject, NSMenu,
        NSMenuItem, NSTimer, NSWindowStyleMaskTitled, NSWindowStyleMaskClosable,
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
    win.setTitle_("Spinning Torus (SQLite)")
    view = NSImageView.alloc().initWithFrame_(NSMakeRect(0, 0, W, H))
    view.setImage_(image_from_buf(frame_buffer(db, 0.6, 0.0)))
    win.setContentView_(view)

    # The animation loop: each tick swaps the matrix and redraws.
    class Spinner(NSObject):
        def tick_(self, timer):
            self.frame += 1
            ax = 0.6 + 0.04 * self.frame
            ay = 0.06 * self.frame
            self.view.setImage_(image_from_buf(frame_buffer(self.db, ax, ay)))

    spinner = Spinner.alloc().init()
    spinner.db = db
    spinner.view = view
    spinner.frame = 0
    NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
        1.0 / 30.0, spinner, "tick:", None, True)

    win.center()
    win.makeKeyAndOrderFront_(None)
    app.activateIgnoringOtherApps_(True)
    app.run()


def main():
    db = setup_db()
    if "--save" in sys.argv:
        buf = frame_buffer(db, 0.6, -0.55)
        save_png(buf, sys.argv[sys.argv.index("--save") + 1])
    else:
        show_window(db)


if __name__ == "__main__":
    main()
