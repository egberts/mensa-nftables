# First stage (stage 1)

**TUI only. `dialog` preferred. menuconfig keys.** `src/tui/first_stage.py`. Changes nothing. Makes JSON. See `doc/DESIGN-key-map.md`.

## Before you start
Find network interfaces (`ip link list`, `src/discovery.py`, `/sys/class/net`).
Keep a separate **list of found devices** for removing used ones (`discovered`, `remaining`, `eliminated`).
Show, in parentheses, each device's `name (status, foreign, type, upper, lower, stackable, non-stackable, topology, traversal)`. No `key=`. Comma list. 
**`stackable` means a network interface can sit under another — not zones.**

## Screen — `Mensa Nftables`, 3 columns
Header bar + footer bar. Columns: `Zone` · `Device` · `(blank)`.
First line, then more lines with the same layout.

- **Column 1:** radio `Zone`
- **Column 2:** radio `Device` (with column 1; either-or, **or none**; per row; not other rows)
- **Column 3:** textbox (Zone) or pull-down (Device)

## What you can do
**Zone:** type a label. No spaces. **Max 14 letters.** Backspace. Echo. `h j k l` are letters here. **Empty + ENTER = nothing.** Valid + ENTER = next line. 
**Device:** pull-down of unused, eligible interfaces. ENTER picks it, removes it, next line. Empty is OK. 
**DEL:** delete the row at the cursor (clear its radio/data). If the current row is empty, delete the last committed row; the last row is cleared, not removed. 

## Output
JSON first-stage topology (`first_stage_topology`, `zones`, `devices`, `remaining`, `eliminated`, `discovered`, …). Goes to stage 2.
