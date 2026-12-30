# triad-anime-matrix

[繁體中文](#繁體中文) | [English](#english)

## 繁體中文

專為本機／遠端 AI 程式開發代理（Antigravity、Codex、Claude）打造的 Windows 桌面懸浮狀態列（HUD）與 ASUS ROG Zephyrus G14（GA401）AniMe Matrix 燈效監控工具。

筆電上蓋開啟時，會在螢幕右上角顯示精簡的懸浮狀態列，並將 AniMe Matrix 控制權保留給 G-Helper / Armoury Crate；上蓋闔上時，會自動接管 HID `0x0B05:0x193B`，以 10 FPS 上下顛倒渲染目前執行中的代理狀態，並在接上電源（AC）時保持 Windows 喚醒不進入休眠。

### 檔案說明

- `magi_monitor.py`：Tkinter 桌面懸浮狀態列、系統匣圖示與代理狀態輪詢。
- `anime_matrix.py`：GA401 AniMe Matrix（33×55 平面矩陣，共 1,245 顆 LED）的原生 HID 驅動、上蓋／螢幕狀態監聽器（`WM_POWERBROADCAST` 搭配 G-Helper 日誌備援），以及 180 度旋轉渲染器。
- `triad_daemon.pyw`：背景常駐守護程式，偵測到目標 AI 代理程序（`antigravity.exe`、`codex.exe`、`claude.exe`）執行時自動啟動／停止 `magi_monitor.py`，並呼叫 `SetThreadExecutionState` 防止系統休眠。
- `launch_magi.py`：結束既有的程式實例，並在 `WinSta0\Default` 上啟動單一 `magi_monitor.py` 實例。
- `start_magi.bat`：快速啟動腳本。

### 代理狀態偵測原理

- **Antigravity**：即時追蹤最新的 `~/.gemini/antigravity/brain/<conv>/.../transcript.jsonl`，並將最後一個步驟類型（`USER_INPUT`、`tool_calls`、`TOOL_RESPONSE`）對應為 `THINKING` / `ACTIVE` / `STANDBY`。
- **Codex**（依優先順序）：
  1. 讀取 `~/.codex/node_repl/active_execs/*.json`，偵測執行中的 Code Mode 或遠端 `exec-server` 工具呼叫。
  2. 讀取 `~/.codex/logs_2.sqlite`（`turn/started`、`turn/completed`、`op.dispatch.turn_input`、`codex_core::tools::parallel`）。
  3. 透過 `~/.codex/.sandbox/sandbox.YYYY-MM-DD.log` 的修改時間（mtime）判斷工具呼叫之間的遠端雲端回合狀態。
  4. 舊版備援來源：`thread_history_1.sqlite` 與 `sessions/**/rollout-*.jsonl`。
- **Claude／手動覆寫**：讀取儲存庫根目錄下的 `ai_status.json`。

### 硬體備註（GA401QM / HID `0B05:193B`）

- Usage `0x80`、feature report `0x5E`、640 位元組封包、分為 3 頁（每頁 `410` 位元組）並以 `[0xC0, 0x03]` 送出套用。
- 初始化順序相當關鍵：必須**先**送出 `[0xC3, 0x01, 0x00]`（開啟顯示）與 `[0xC0, 0x04, 0x03]`（設定亮度），**再**送出 `[0xC4, 0x01, 0x80]`（停用內建動畫）與 `[0xC5, 0x00]`，否則控制器在喚醒時會重新啟用內建動畫。
- 上蓋開啟時，`release_device()` 會還原 `[0xC4, 0x01, 0x00]` + `[0xC5, 0x0F]` 並關閉裝置控制代碼。
- 請透過 G-Helper 或 `services.msc` 停用會衝突的 ASUS 服務（`LightingService`、`ArmouryCrateService`、`ASUSOptimization`）。上蓋闔上時 `LightingService` 會搶奪 HID 控制權，而 `ASUSOptimization` 在接上電源約 2 分鐘後可能會觸發休眠。

### 系統需求

Windows 10 / 11、Python 3.10 以上版本。

```bash
pip install -r requirements.txt
```

### 執行方式

```powershell
# 僅啟動桌面懸浮狀態列（HUD）
pythonw magi_monitor.py

# 或搭配自動啟動／停止的背景守護程式
pythonw triad_daemon.pyw
```

若想指定某個 Antigravity 對話作為主要專案執行緒，可設定環境變數 `TRIAD_CONV_ID`。
供 Claude 或手動測試使用的 `ai_status.json` 選用格式如下：

```json
{
  "claude": { "status": "ACTIVE", "task": "Running tests" }
}
```

### 授權條款

MIT

---

## English

Windows desktop overlay + ASUS ROG Zephyrus G14 (GA401) AniMe Matrix status monitor for local/remote AI coding agents (Antigravity, Codex, Claude).

When the lid is open, it floats a compact status HUD in the top-right corner and leaves the AniMe Matrix to G-Helper / Armoury Crate.
When the lid is closed, it claims HID `0x0B05:0x193B`, renders the active agent status upside-down at 10 FPS, and keeps Windows awake on AC power.

### Files

- `magi_monitor.py` - Tkinter HUD overlay, system tray, agent polling.
- `anime_matrix.py` - Raw HID driver for GA401 AniMe Matrix (33x55 planar, 1245 LEDs), lid/display state listener (`WM_POWERBROADCAST` + G-Helper log fallback), 180-degree rotated renderer.
- `triad_daemon.pyw` - Background watchdog that starts/stops `magi_monitor.py` when any target AI process (`antigravity.exe`, `codex.exe`, `claude.exe`) is running, and calls `SetThreadExecutionState` to avoid sleep.
- `launch_magi.py` - Kills existing instances and spawns a single `magi_monitor.py` on `WinSta0\Default`.
- `start_magi.bat` - Quick launcher.

### How agent detection works

- **Antigravity**: Tails the latest `~/.gemini/antigravity/brain/<conv>/.../transcript.jsonl` and maps the last step type (`USER_INPUT`, `tool_calls`, `TOOL_RESPONSE`) to `THINKING` / `ACTIVE` / `STANDBY`.
- **Codex** (in priority order):
  1. `~/.codex/node_repl/active_execs/*.json` for active Code Mode / remote `exec-server` tool runs.
  2. `~/.codex/logs_2.sqlite` (`turn/started`, `turn/completed`, `op.dispatch.turn_input`, `codex_core::tools::parallel`).
  3. `~/.codex/.sandbox/sandbox.YYYY-MM-DD.log` mtime for remote cloud turns between tool calls.
  4. Legacy fallbacks: `thread_history_1.sqlite` and `sessions/**/rollout-*.jsonl`.
- **Claude / manual override**: Reads `ai_status.json` in the repo directory.

### Hardware notes (GA401QM / HID `0B05:193B`)

- Usage `0x80`, feature report `0x5E`, 640-byte packets, 3 pages (`410` bytes/page) + commit `[0xC0, 0x03]`.
- Init order matters: send `[0xC3, 0x01, 0x00]` (display on) and `[0xC0, 0x04, 0x03]` (brightness) **before** `[0xC4, 0x01, 0x80]` (disable built-in anim) and `[0xC5, 0x00]`. Otherwise the controller re-enables its built-in animation on wake.
- On lid open, `release_device()` restores `[0xC4, 0x01, 0x00]` + `[0xC5, 0x0F]` and closes the handle.
- Stop conflicting ASUS services (`LightingService`, `ArmouryCrateService`, `ASUSOptimization`) via G-Helper or `services.msc`. `LightingService` fights over the HID handle when the lid closes, and `ASUSOptimization` can trigger sleep on AC after ~2 minutes.

### Requirements

Windows 10/11, Python 3.10+.

```bash
pip install -r requirements.txt
```

### Run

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

### License

MIT
