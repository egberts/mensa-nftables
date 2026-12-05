# Screen layouts (3 stages)

Every stage has:
- **Title** — one line at top, centered
- **Body** — main area
- **Status Bar** — TWO-line at bottom (footer)

Keyboard: `doc/DESIGN-key-map.md`.

## Stage 1 — `Mensa Nftables`
**3 columns.** Headers: `Zone` · `Device` · `(blank)`. 
Radio `Zone`/`Device` + a textbox or pull-down in column 3.

## Stage 2 — `Mensa Nftables (2nd-layer Topology)`
**4 columns.** Headers: `Topology` · `Zone` · `Device` · `(blank)`. 
Column 1 shows stage-1. Column 4 is data-entry. Widths 30 / 7 / 7 / rest.

## Stage 3 — `Mensa Nftables (3rd-stage Topology Assignment)`
**5 columns.** Headers: `Topology` · `Subtopology` · `Zone` · `Device` · `Assignment`. 
Column 1 = stage-1. Column 2 = stage-2 (4th column). Widths 30 / 30 / 7 / 7 / rest.

## Radios
`( )` / `(o)`. Either-or, **or none**. One per row. Choosing one doesn't change other rows.

## Blank separator rows
A blank line splits groups. Wrapped text stays in its own column.

Stage 1 → Stage 2. Stage 1 + Stage 2 → Stage 3. Then **save the directed graph.**

## Status Bar

Status bar shall contain basic key maps (not all key maps), using MY layout of status bar.

Stage 1:

                                                              [Del] Delete row
                                            [F8] Next stage   [F10] Save-Exit

Stage 2:

 [F3] Prev Topology                         [F7] Prev stage   [Del] Delete row
 [F4] Next Topology                         [F8] Next stage   [F10] Save-Exit

Stage 3:

 [F3] Prev Topology  [F5] Prev Subtopology  [F7] Prev stage   [Del] Delete row  
 [F4] Next Topology  [F6] Next Subtopology                    [F10] Save-Exit


Do not use your own status bar, do not reorder my status bar,  like your following example:

 [F3]/[F4] Topology  [Tab] Next cell  [Shift-Tab] Prev. cell  [hjkl] Direction
 [Del] Delete row    [Space] Radio    [Enter] Save/next       [F9] Next stage  [Esc] Quit  menuconfig   [group 1/3 row 4 remaining=9]

Do not show any of the following in the status bar:

  - No [Space]
  - No [Enter]
  - No [hjkl]
  - No [Tab]
  - No [Shift-Tab]
  - No [ESC]

Do not display the [group 1/3 row 4 remaining=9] in the status bar. (We are saving that for future expansion into a 2-line title bar but not now).

Primary focus of my status bar layout is HUMAN INTUITION.

In the help popup box, you may include all those keys documented in DESIGN-key-map.md and on this doc into a help popup and use the unlisted '?' key map for bringing up such pop-up dialog.  Use any key to close this help pop-up box.
