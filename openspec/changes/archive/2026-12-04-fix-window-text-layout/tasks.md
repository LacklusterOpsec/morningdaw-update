# Tasks

## 1. Font families from the platform

- [x] 1.1 Add `UI_FAMILIES` and `MONO_FAMILIES` preference constants and a pure `pick_family(preferences, available)` that returns the first available name or `None`; verify with tests for first match, a skip to the second preference, and no match at all
- [x] 1.2 Resolve the two families once when the window is built, falling back to `TkDefaultFont`'s family, and route every label, ttk style and text tag through them; verify `rg "Segoe UI|Consolas" morningdaw_gui.py` finds only the preference constants, and that the offline suite still passes

## 2. Wrap to the card

- [x] 2.1 Replace `wraplength=210` with a `wrap_width(card_width)` helper floored at `MIN_WRAP`, applied when the card is configured; verify with tests that a wide card wraps at its inner width and a narrow one stops at the floor
- [x] 2.2 Bind each value label's card so a resize re-wraps it, assigning only when the value changes; verify a test resizes the window and sees `wraplength` follow, with no runaway `<Configure>` loop
- [x] 2.3 Confirm a long address and a long health reason use the full card width; verify by building the window with `someone.with.a.long.address@example.com` and the four-line refusal reason and asserting each label's requested height fits its card
- [x] 2.4 Fall back to ASCII punctuation when the toolkit reports no Xft, so no character is drawn as a placeholder box; verify with a fake root reporting `x11` and by screenshot on the X11 test box
- [x] 2.5 Derive the minimum window width from the action row instead of a fixed 700, so no button is pushed out of the window at minimum size; verify a test asserts the minimum covers the row and a screenshot at that size shows every button

## 3. Documentation and live verification

- [x] 3.1 Correct the module docstring, which still calls the window read-only and says mutation belongs to a follow-up; verify it describes what the module does now
- [x] 3.2 Run the window on the Debian/XFCE box at its default size and at its minimum, screenshot both, and confirm the families are native and the address and health reason wrap at the card edge; record what was verified live versus only unit-tested
- [x] 3.3 Run the window on Windows and confirm the appearance is unchanged from the `Segoe UI` build, apart from the window opening wide enough for its action row

## Workflow follow-up

- Verify with `openspec verify`, then archive so the new `gui-frontend`
  requirements reach the main spec.
