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
- `/` search · **Backspace** edit · **Insert** insert a row

While you type a zone label, `h j k l` are just letters. They don't move you. **`stackable` applies to network interfaces, not zones.**

## Jump to subtopology / topology
- **F3** previous subtopology · **F4** next subtopology
- **F5** previous topology · **F6** next topology

## Finish
- **F9** finalize this stage, go to the next stage. On the last stage, **F9 does nothing.**
- **F10** (every stage) **exit all stages** and **make final JSON output**. (Goes to JSON, then compiler, then exit.)

## Status bar (footer)
- Don't list `h/j/k/l`.
- Show **F10** only in the **last (3rd) stage**.
- Don't show **F9** in the last (3rd) stage.

## Quit
- **ESC** quits right away with **exit code 1**. **No JSON.** 
- (**F10** exits with JSON. **Quit** exits.)
