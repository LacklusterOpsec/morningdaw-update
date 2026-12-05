# Spec Delta

## ADDED Requirements

### Requirement: The window uses fonts the platform provides

The window SHALL select its interface and monospace font families from the fonts
actually installed on the machine, preferring the Windows families and falling
back to families shipped with Linux desktops, so that its text has native metrics
rather than a substituted face.

#### Scenario: Opening on a desktop without Segoe UI
- **WHEN** the window opens on a Linux desktop that has no `Segoe UI` or `Consolas`
- **THEN** the labels, values and log use installed families, and the window shows
  the same facts it shows on Windows

#### Scenario: Opening on Windows
- **WHEN** the window opens where `Segoe UI` and `Consolas` are installed
- **THEN** those families are used, unchanged from the previous appearance

#### Scenario: No preferred family at all
- **WHEN** the window opens on a machine where none of the preferred families exist
- **THEN** it still opens, using the toolkit's own default families

### Requirement: Card values wrap to the card, not to a fixed width

The window SHALL wrap each card value at the width available inside that card and
SHALL re-wrap when the window is resized, so a value uses the room it has instead
of breaking at a width chosen for a different font.

#### Scenario: A long account address
- **WHEN** the signed-in address is wider than its card
- **THEN** it uses the full card width before breaking, and breaks only where the
  card itself runs out of room

#### Scenario: A long health reason
- **WHEN** the health verdict names a reason long enough to need several lines
- **THEN** it is wrapped to the card width and every line stays inside the card

#### Scenario: The window is resized
- **WHEN** the owner changes the width of the window
- **THEN** the values re-wrap to the new card width without a relaunch

### Requirement: The window's own text is legible in any font

The window SHALL write its own labels, messages and action names with characters
the display can render, using ASCII punctuation where the toolkit cannot supply
the typographic form, so that no character appears as a placeholder box.

#### Scenario: A toolkit without Xft
- **WHEN** the toolkit reports that it is using core X fonts rather than Xft
- **THEN** dashes, ellipses, bullets and arrows in the window's own text are ASCII,
  and every character is legible

#### Scenario: Windows or an Xft desktop
- **WHEN** the toolkit has Xft, or is the Windows toolkit
- **THEN** the typographic characters are used as before

### Requirement: Every action stays reachable

The window SHALL size itself so that its action row fits, and SHALL NOT let the
owner shrink it below the width that row needs, so that no action is pushed out of
the window.

#### Scenario: Shrinking the window
- **WHEN** the owner shrinks the window as far as it will go
- **THEN** every action, including the one on the right, is still visible

#### Scenario: Opening where the fonts are wider
- **WHEN** the platform's fonts make the action row wider than the old fixed width
- **THEN** the window opens wide enough to show the whole row
