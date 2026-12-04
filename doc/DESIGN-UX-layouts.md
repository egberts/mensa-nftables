# Screen layouts (3 stages)

Every stage has:
- **Title** — one line at top, centered
- **Body** — main area
- **Status Line** — one line at bottom (footer)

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
