# Proposal

## Why

The window was built and checked on Windows only, with `Segoe UI` and `Consolas`
hardcoded and card text wrapped at a fixed 210 pixels. On the first run on a real
Linux desktop (Debian + XFCE) both assumptions failed: neither font exists, so Tk
substitutes one with different metrics, and the fixed wrap no longer matches the
card. The account address breaks after `someone.with.a.long.address@exam`, and the health
reason takes four ragged lines where the card had room for three. Nothing is
clipped — the cards grow — but the text reads as if it were truncated, and the
substituted face is visibly not the one the window was designed around.

## What Changes

- Choose the interface and monospace font families from what the platform
  actually has, preferring the current Windows fonts and falling back to fonts
  shipped with GNOME, KDE, XFCE and plain X11.
- Wrap card values to the width of the card they sit in instead of a fixed
  pixel count, so a long email or health reason wraps at spaces and the card
  grows to show all of it.
- Keep the window's minimum size usable with the widest of the fallback fonts.
- Correct the module docstring, which still describes the window as read-only.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `gui-frontend`: the window must fit the fonts of the platform it runs on and
  must wrap values to the card that holds them, rather than only doing so
  correctly on Windows.

## Impact

- `morningdaw_gui.py`: font selection, card layout, docstring.
- `tests/test_offline.py`: layout assertions that run headless.
- No engine, CLI, state, credential or install behaviour changes.
