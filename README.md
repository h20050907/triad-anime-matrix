# triad-anime-matrix

Windows desktop overlay + ASUS ROG Zephyrus G14 (GA401) AniMe Matrix status monitor for local/remote AI coding agents (Antigravity, Codex, Claude).

When the lid is open, it floats a compact status HUD in the top-right corner and leaves the AniMe Matrix to G-Helper / Armoury Crate.
When the lid is closed, it claims HID `0x0B05:0x193B`, renders the active agent status upside-down at 10 FPS, and keeps Windows awake on AC power.

## Files

- `magi_monitor.py` - Tkinter HUD overlay, system tray, agent polling.
- `anime_matrix.py` - Raw HID driver for GA401 AniMe Matrix (33x55 planar, 1245 LEDs), lid/display state listener (`WM_POWERBROADCAST` + G-Helper log fallback), 180-degree rotated renderer.
- `triad_daemon.pyw` - Background watchdog that starts/stops `magi_monitor.py` when any target AI process (`antigravity.exe`, `codex.exe`, `claude.exe`) is running, and calls `SetThreadExecutionState` to avoid sleep.
- `launch_magi.py` - Kills existing instances and spawns a single `magi_monitor.py` on `WinSta0\Default`.
- `start_magi.bat` - Quick launcher.

## How agent detection works

- **Antigravity**: Tails the latest `~/.gemini/antigravity/brain/<conv>/.../transcript.jsonl` and maps the last step type (`USER_INPUT`, `tool_calls`, `TOOL_RESPONSE`) to `THINKING` / `ACTIVE` / `STANDBY`.
- **Codex** (in priority order):
  1. `~/.codex/node_repl/active_execs/*.json` for active Code Mode / remote `exec-server` tool runs.
  2. `~/.codex/logs_2.sqlite` (`turn/started`, `turn/completed`, `op.dispatch.turn_input`, `codex_core::tools::parallel`).
  3. `~/.codex/.sandbox/sandbox.YYYY-MM-DD.log` mtime for remote cloud turns between tool calls.
  4. Legacy fallbacks: `thread_history_1.sqlite` and `sessions/**/rollout-*.jsonl`.
- **Claude / manual override**: Reads `ai_status.json` in the repo directory.

## Hardware notes (GA401QM / HID `0B05:193B`)

- Usage `0x80`, feature report `0x5E`, 640-byte packets, 3 pages (`410` bytes/page) + commit `[0xC0, 0x03]`.
- Init order matters: send `[0xC3, 0x01, 0x00]` (display on) and `[0xC0, 0x04, 0x03]` (brightness) **before** `[0xC4, 0x01, 0x80]` (disable built-in anim) and `[0xC5, 0x00]`. Otherwise the controller re-enables its built-in animation on wake.
- On lid open, `release_device()` restores `[0xC4, 0x01, 0x00]` + `[0xC5, 0x0F]` and closes the handle.
- Stop conflicting ASUS services (`LightingService`, `ArmouryCrateService`, `ASUSOptimization`) via G-Helper or `services.msc`. `LightingService` fights over the HID handle when the lid closes, and `ASUSOptimization` can trigger sleep on AC after ~2 minutes.

## Requirements

Windows 10/11, Python 3.10+.

```bash
pip install -r requirements.txt
```

## Run

```powershell
# HUD only
pythonw magi_monitor.py

# Or with auto start/stop watchdog
pythonw triad_daemon.pyw
```

Set `TRIAD_CONV_ID` env var if you want a specific Antigravity conversation treated as the main project thread.
Optional `ai_status.json` format for Claude or manual testing:

```json
{
  "claude": { "status": "ACTIVE", "task": "Running tests" }
}
```

## License

MIT
