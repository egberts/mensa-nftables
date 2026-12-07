# Key map (keyboard shortcuts)

The TUI uses **menuconfig** keys, like Linux Kconfig. **TUI only.**

## Three circular areas
You move in circles through three areas:
1. **Topology** (column 1)
2. **Subtopology** (column 2; third stage)
3. **Zone / Device data-entry** (last column)

## Data-entry group
A data-entry group has **two radio buttons** + **a zone/device column**.
Inside that group, menuconfig keys work:
- **h / j / k / l** = left / down / up / right
- **ENTER** saves the cell, then moves to the next field
- **TAB** skips the cell (leaves it unchanged), then moves to the next field
- **SHIFT-TAB** moves back to the previous field
- **Space** toggles a radio button
- `/` search · **Backspace** edit · **Insert** insert a row · **DEL** delete the row at the cursor

**DEL** removes the row and its saved radio/data values. The last row of a topology (stage 2) or subtopology (stage 3) cannot be removed: **DEL** clears its radio buttons and data-entry values instead.

While you type a zone label, `h j k l` are just letters. They don't move you. **`stackable` applies to network interfaces, not zones.**

## Jump to topology / subtopology
- **F3** previous topology · **F4** next topology; displayed in status bar of only the stage 2 and stage 3.
- **F5** previous subtopology · **F6** next subtopology; displayed only in stage 3 status bar.

## Finish
- **F7* go to previous page, on the first stage, **F7 does nothing.**
- **F8** got to next page; on the last stage, **F8 does nothing.**
- **F10** (every stage) **exit all stages** and **make final JSON output**, print direct-graph tree. (Goes to JSON, then compiler, then exit.)

## Quit
- **ESC** quits right away with **exit code 0**. **No JSON.** 
- (**F10** exits with JSON and direct-graph. )


See doc/opencode/DESIGN-UX-layout.md for placements of keys in the status bar.
