# Design

## Context

See `proposal.md` — Why. The window is one Tkinter module (`morningdaw_gui.py`)
that builds its widgets once in `_build()` and refreshes only the values. Font
families are string literals in ten places, and each card value label is created
with `wraplength=210`, a pixel count measured against `Segoe UI` on Windows.

Tk has no notion of a missing font: an unknown family is substituted silently and
`font.actual("family")` reports the substitute, so nothing fails — it just looks
wrong. `font.families()` returns what the display can actually render, which is
the only reliable source.

## Goals / Non-Goals

**Goals**

- One place that decides the interface and monospace families, used by every
  widget, ttk style and text tag.
- Wrapping that follows the card, including after a resize.
- No change to what the window shows, only to how it lays it out.

**Non-Goals**

- Redesigning the palette, card grid or window size.
- Making the window usable on a platform without a display.
- Bundling fonts with the project.

## Decisions

**Resolve families at startup from `font.families()`, not from `sys.platform`.**
A platform table would still be wrong on a minimal install (XFCE without
Cantarell, a container with only DejaVu). Preference order: `Segoe UI`,
`Cantarell`, `Noto Sans`, `Ubuntu`, `DejaVu Sans`, `Liberation Sans`, `Helvetica`
for the interface; `Consolas`, `Cascadia Mono`, `Noto Sans Mono`,
`DejaVu Sans Mono`, `Liberation Mono`, `Courier New` for the log. If none match,
fall back to the family of `TkDefaultFont`, which is always present.

Alternative: keep the literals and let Tk substitute. Rejected — that is the bug.

**Keep the preference lists as module constants and make the chooser a pure
function** (`pick_family(preferences, available) -> str | None`) so it can be
tested without a display.

**Wrap to the card, driven by `<Configure>`.**
Each value label binds `<Configure>` on its card and sets
`wraplength = max(MIN_WRAP, event.width - 2 * CARD_PADX)`. A fixed pixel count
cannot track a font it was not measured against, and cannot track a resize.

Alternative: measure the longest value with `font.measure()` at build time.
Rejected — it is wrong the moment a value changes or the window resizes.

Alternative: drop `wraplength` and let labels clip. Rejected — that trades ragged
wrapping for truncation.

**Keep the uniform card grid.** Rows already grow to the tallest card, so no
clipping exists today and none is introduced; uniform rows keep the cards level.

**Fall back to ASCII punctuation when the toolkit has no Xft.** Without Xft, Tk
maps a point size to whichever core X font encoding the server offers, so the
same em dash rendered at one size is a placeholder box at another — verified on
the test box, where it drew correctly at 14 points and as a box at 11. Detecting
that per glyph is not possible through Tk's API, so the check is the toolkit's
own answer: if `tk::pkgconfig get fontsystem` is not `xft`, the window writes
`-`, `...`, `-` and `->` instead. Windows and Xft desktops keep the typographic
characters.

Alternative: pick a family whose glyphs are known good. Rejected — the encoding
depends on the size the toolkit asks for, not only the family.

Alternative: use ASCII everywhere. Rejected — it changes the Windows window for
a problem Windows does not have.

## Risks / Trade-offs

- [A `<Configure>` handler that sets `wraplength` re-triggers `<Configure>`] →
  Only assign when the value changes, so the handler converges instead of looping.
- [A very narrow window makes cards unusable] → `MIN_WRAP` floors the width and
  the existing `minsize(700, 560)` keeps cards readable.
- [Fonts differ between Windows and Linux, so the window looks different] → That
  is the point; the facts and the layout are identical, the typeface is native.
- [Headless CI cannot build a window] → The pure helpers are tested directly; the
  widget-level checks skip when `tkinter` or a display is missing, as the existing
  GUI tests already do.

## Migration Plan

Single module change, no state or data migration. Verify on Windows (fonts
unchanged) and on the Debian/XFCE box at its default size and at its minimum.

## Open Questions

None.
