#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["pyobjc-framework-Cocoa"]
# ///
"""Render the Mandelbrot set in pure Python and show it in a PyObjC window.

We first tried doing the per-pixel math in SQLite (one recursive CTE). It was
~18x slower: SQLite is a bytecode VM that can't hold loop state in registers, so
every iteration of every pixel became a materialized row (~8.5M of them). The
plain loop below keeps x, y, iter in locals and runs in well under a second.
PyObjC's only job is to put the resulting bytes on screen.

  ./render.py                 # open a window
  ./render.py --save out.png  # render to a PNG and exit (no window)
"""

import sys
import time
import math

# --- view into the complex plane ---------------------------------------------
W, H = 640, 480
XMIN, XMAX = -2.5, 1.0
YMIN, YMAX = -1.15, 1.15
MAXITER = 120

def render_pixels():
    """Compute the Mandelbrot set and pack it into an RGBA buffer for Cocoa.

    Rows run top-to-bottom (j) and pixels left-to-right (i), which is the byte
    order NSBitmapImageRep expects. Interior pixels (never escape) stay black.
    """
    dx = (XMAX - XMIN) / (W - 1)
    dy = (YMAX - YMIN) / (H - 1)
    sin = math.sin          # bind to a local once: skips a global lookup per pixel
    buf = bytearray(W * H * 4)

    t0 = time.time()
    k = 0
    for j in range(H):
        cy = YMIN + dy * j
        for i in range(W):
            cx = XMIN + dx * i
            x = 0.0
            y = 0.0
            it = 0
            while x * x + y * y < 4.0 and it < MAXITER:
                x, y = x * x - y * y + cx, 2.0 * x * y + cy
                it += 1
            if it < MAXITER:   # escaped: color by iteration count (else leave black)
                buf[k]     = int(127.5 * (1.0 + sin(0.16 * it)))
                buf[k + 1] = int(127.5 * (1.0 + sin(0.16 * it + 2.094)))
                buf[k + 2] = int(127.5 * (1.0 + sin(0.16 * it + 4.188)))
            buf[k + 3] = 255
            k += 4
    dt = time.time() - t0
    print(f"computed {W * H} pixels in {dt:.2f}s")
    return buf


def make_rep(buf):
    """Wrap the raw RGBA bytes in an NSBitmapImageRep."""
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
    win.setTitle_("Mandelbrot")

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
    buf = render_pixels()
    rep = make_rep(buf)
    if "--save" in sys.argv:
        save_png(rep, sys.argv[sys.argv.index("--save") + 1])
    else:
        show_window(rep)


if __name__ == "__main__":
    main()
