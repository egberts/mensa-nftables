# Python main()

Extensible. 

## Components
**3 major:** **Configuration** · **Discovery** (`src/discovery.py`) · **Compilation Content**.
**2 minor:** **TUI UX** (dialog-style; multi-layered topology; `doc/DESIGN-UX.md`) · **nftables output generator**.

## Extra modules
`src/tui/first_stage.py`, `src/tui/second_stage.py`, `src/tui/third-stage.py`, `src/tui/interfaces.py`, `src/tui/identify.py`, `src/tui/foreign_nftables.py`. `doc/DESIGN-master.md`. **Read-only; nothing modified.**

## Sketch
```python
interfaces = discover_interfaces()          # src/discovery.py
configuration = assign_interfaces(interfaces)  # TUI stage-1 (+2/3)
if configuration is None:
    return 1
network_config.set_interfaces(configuration["interfaces"])
# ... directed_graph saved as JSON
```
