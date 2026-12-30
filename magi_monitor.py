import json
import os
import sys
import time
import glob
import re
import threading
import ctypes
import sqlite3
import tkinter as tk
from PIL import Image, ImageDraw
import pystray
import win32api
import win32con
import win32process
import win32event
import win32gui

try:
    from anime_matrix import matrix_controller
except Exception:
    matrix_controller = None

MUTEX_NAME = "TRIAD_MAGI_MONITOR_MUTEX"

# Enable Per-Monitor High-DPI Awareness
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

# Win32 Power Management: Away Mode to prevent suspension when lid is closed
ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
ES_AWAYMODE_REQUIRED = 0x00000040
try:
    ctypes.windll.kernel32.SetThreadExecutionState(
        ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_AWAYMODE_REQUIRED
    )
except Exception:
    pass

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
HOME_DIR = os.path.expanduser("~")
STATUS_FILE = os.path.join(BASE_DIR, "ai_status.json")
PID_FILE = os.path.join(BASE_DIR, "magi.pid")
BRAIN_DIR = os.path.join(HOME_DIR, ".gemini", "antigravity", "brain")
CONV_DB = os.path.join(HOME_DIR, ".gemini", "antigravity", "conversation_summaries.db")
CODEX_DIR = os.path.join(HOME_DIR, ".codex")
CODEX_SESSIONS_DIR = os.path.join(CODEX_DIR, "sessions")
CODEX_DB = os.path.join(CODEX_DIR, "thread_history_1.sqlite")
CODEX_LOGS_DB = os.path.join(CODEX_DIR, "logs_2.sqlite")
AI_PROCESS_NAMES = {"antigravity.exe", "claude.exe", "codex.exe"}
TRIAD_CONV_ID = os.environ.get("TRIAD_CONV_ID", "")

# Color Palette - Sleek Precision HUD
BG_COLOR = "#0A0B0E"          # Deep Pitch Black
CARD_BG = "#131620"           # Console Carbon
BORDER_OUTER = "#2F384C"      # Outer Frame
BORDER_INNER = "#1B2230"      # Inner divider
AMBER_DIM = "#734400"         # Idle Border
AMBER_BRIGHT = "#FF9900"      # Triad Amber
GREEN_DIM = "#004722"         # Standby Dim
GREEN_BRIGHT = "#00FF66"      # Normal / Ready
RED_BRIGHT = "#FF2200"        # Active Alert
ORANGE_THINKING = "#FF8800"   # Thinking Gold
CYAN_BRIGHT = "#00E5FF"       # Telemetry Cyan
TEXT_WHITE = "#FFFFFF"        # Pure Crisp White
TEXT_MUTED = "#94A3B8"        # Soft Silver Gray

class TriadNode:
    def __init__(self, canvas, center_x, center_y, width, height, ai_name):
        self.canvas = canvas
        self.cx = center_x
        self.cy = center_y
        self.w = width
        self.h = height
        self.ai_name = ai_name
        self.status = "STANDBY"
        self.is_active = False

        self.x1 = center_x - width // 2
        self.y1 = center_y - height // 2
        self.x2 = center_x + width // 2
        self.y2 = center_y + height // 2

        self.draw()

    def draw(self):
        d = 8
        coords = [
            self.x1 + d, self.y1,
            self.x2 - d, self.y1,
            self.x2, self.y1 + d,
            self.x2, self.y2 - d,
            self.x2 - d, self.y2,
            self.x1 + d, self.y2,
            self.x1, self.y2 - d,
            self.x1, self.y1 + d
        ]
        self.poly = self.canvas.create_polygon(coords, fill=CARD_BG, outline=BORDER_OUTER, width=1)
        
        # AI Name
        self.t_name = self.canvas.create_text(
            self.cx, self.y1 + 16,
            text=self.ai_name,
            fill=TEXT_WHITE,
            font=("Consolas", 9, "bold")
        )

        # Status Badge Pill
        self.status_box = self.canvas.create_rectangle(
            self.x1 + 12, self.y2 - 18, self.x2 - 12, self.y2 - 5,
            fill="#08140E", outline=GREEN_DIM, width=1
        )
        self.t_status = self.canvas.create_text(
            self.cx, self.y2 - 11,
            text="STANDBY",
            fill=GREEN_BRIGHT,
            font=("Consolas", 8, "bold")
        )

    def update_state(self, status):
        status_clean = str(status).upper().strip()
        self.is_active = status_clean in ["ACTIVE", "RUNNING", "PROCESSING", "RESOLVE", "THINKING"]
        self.status = status_clean

        if status_clean == "THINKING":
            self.canvas.itemconfig(self.poly, outline=ORANGE_THINKING, fill="#2A1700", width=2)
            self.canvas.itemconfig(self.t_name, fill="#FFFFFF")
            self.canvas.itemconfig(self.status_box, fill="#4D2800", outline=ORANGE_THINKING)
            self.canvas.itemconfig(self.t_status, fill="#FFCC00", text="THINKING")
        elif self.is_active:
            self.canvas.itemconfig(self.poly, outline=RED_BRIGHT, fill="#330A0A", width=2)
            self.canvas.itemconfig(self.t_name, fill="#FFFFFF")
            self.canvas.itemconfig(self.status_box, fill="#660000", outline=RED_BRIGHT)
            display_text = status_clean if len(status_clean) <= 9 else "ACTIVE"
            self.canvas.itemconfig(self.t_status, fill="#FF4433", text=display_text)
        else:
            self.canvas.itemconfig(self.poly, outline=BORDER_OUTER, fill=CARD_BG, width=1)
            self.canvas.itemconfig(self.t_name, fill=TEXT_WHITE)
            self.canvas.itemconfig(self.status_box, fill="#08140E", outline=GREEN_DIM)
            self.canvas.itemconfig(self.t_status, fill=GREEN_BRIGHT, text="STANDBY")


class TriadMonitorApp:
    def __init__(self):
        try:
            self.app_mutex = win32event.CreateMutex(None, False, MUTEX_NAME)
        except Exception:
            self.app_mutex = None

        try:
            with open(PID_FILE, "w") as f:
                f.write(str(os.getpid()))
        except Exception:
            pass

        self.root = tk.Tk()
        self.root.title("TRIAD")
        
        self.width = 460
        self.standby_height = 208
        self.height = self.standby_height
        
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.configure(bg=BORDER_OUTER)

        # 0px margin flush dock to screen top-right corner
        try:
            screen_w = win32api.GetSystemMetrics(0)
            self.pos_x = screen_w - self.width
            self.pos_y = 0
        except Exception:
            self.pos_x = 2560 - self.width
            self.pos_y = 0

        self.root.geometry(f"{self.width}x{self.height}+{self.pos_x}+{self.pos_y}")

        self.is_manual_hidden = False
        self.is_task_visible = False
        self.no_ai_counter = 0

        # Smooth alpha transparency & click-through state
        self.current_alpha = 1.0
        self.is_transparent_mode = False
        self.is_withdrawn = False

        self.setup_drag()
        self.create_widgets()
        self.setup_tray()

        self.root.update_idletasks()
        self.apply_toolwindow_style()

        self.root.after(300, self.poll_status)
        self.root.after(30, self.check_mouse_hover)
        self.root.after(3000, self.check_ai_lifecycle)

    def setup_drag(self):
        self._drag_x = 0
        self._drag_y = 0

    def start_drag(self, event):
        self._drag_x = event.x
        self._drag_y = event.y

    def do_drag(self, event):
        self.pos_x = self.root.winfo_x() + (event.x - self._drag_x)
        self.pos_y = self.root.winfo_y() + (event.y - self._drag_y)
        self.root.geometry(f"+{self.pos_x}+{self.pos_y}")

    def create_widgets(self):
        self.main_container = tk.Frame(self.root, bg=BG_COLOR)
        self.main_container.pack(fill=tk.BOTH, expand=True, padx=1, pady=1)

        # 1. Top Header Bar
        self.header_bar = tk.Frame(self.main_container, bg="#11141C", height=26)
        self.header_bar.pack(fill=tk.X, side=tk.TOP)
        self.header_bar.bind("<Button-1>", self.start_drag)
        self.header_bar.bind("<B1-Motion>", self.do_drag)

        lbl_logo = tk.Label(
            self.header_bar,
            text="▲ TRIAD // AI MONITOR",
            fg=AMBER_BRIGHT,
            bg="#11141C",
            font=("Consolas", 9, "bold")
        )
        lbl_logo.pack(side=tk.LEFT, padx=10, pady=3)
        lbl_logo.bind("<Button-1>", self.start_drag)
        lbl_logo.bind("<B1-Motion>", self.do_drag)

        btn_close = tk.Label(
            self.header_bar,
            text="✕",
            fg="#FF4D4D",
            bg="#11141C",
            font=("Consolas", 10, "bold"),
            cursor="hand2"
        )
        btn_close.pack(side=tk.RIGHT, padx=(2, 10), pady=3)
        btn_close.bind("<Button-1>", lambda e: self.quit_app())

        btn_min = tk.Label(
            self.header_bar,
            text="—",
            fg=CYAN_BRIGHT,
            bg="#11141C",
            font=("Consolas", 10, "bold"),
            cursor="hand2"
        )
        btn_min.pack(side=tk.RIGHT, padx=6, pady=3)
        btn_min.bind("<Button-1>", lambda e: self.hide_to_tray())

        # 2. Canvas for Nodes (Permanent fixed height 175px)
        self.canvas = tk.Canvas(
            self.main_container,
            width=self.width - 2,
            height=175,
            bg=BG_COLOR,
            highlightthickness=0
        )
        self.canvas.pack(fill=tk.X, side=tk.TOP)
        self.canvas.pack_propagate(False)
        self.canvas.bind("<Button-1>", self.start_drag)
        self.canvas.bind("<B1-Motion>", self.do_drag)

        # Connection lines
        self.line_left = self.canvas.create_line(230, 36, 95, 126, fill="#1B2232", width=2, dash=(3, 2))
        self.line_right = self.canvas.create_line(230, 36, 365, 126, fill="#1B2232", width=2, dash=(3, 2))
        self.line_bottom = self.canvas.create_line(95, 126, 365, 126, fill="#1B2232", width=2, dash=(3, 2))

        # Center Sync Core
        self.center_core = self.canvas.create_oval(221, 79, 239, 97, fill="#101520", outline=BORDER_INNER)
        self.canvas.create_text(230, 88, text="SYNC", fill="#455A7E", font=("Consolas", 6, "bold"))

        # 3 Nodes
        self.node_anti = TriadNode(self.canvas, 230, 36, 150, 46, "ANTIGRAVITY")
        self.node_codex = TriadNode(self.canvas, 95, 126, 124, 46, "CODEX")
        self.node_claude = TriadNode(self.canvas, 365, 126, 124, 46, "CLAUDE")

        # 3. Task Frame (Folds and completely hides when all units are STANDBY!)
        self.task_frame = tk.Frame(self.main_container, bg="#0E1118", highlightthickness=1, highlightbackground=BORDER_INNER)
        self.task_frame.bind("<Button-1>", self.start_drag)
        self.task_frame.bind("<B1-Motion>", self.do_drag)

        # Line 1: Main Project Goal (White bold text, no blue title label)
        self.lbl_main_goal = tk.Label(
            self.task_frame,
            text="",
            fg=TEXT_WHITE,
            bg="#0E1118",
            font=("Consolas", 9, "bold"),
            wraplength=430,
            justify=tk.LEFT,
            anchor="w"
        )
        self.lbl_main_goal.pack(fill=tk.X, padx=10, pady=(6, 2))
        self.lbl_main_goal.bind("<Button-1>", self.start_drag)
        self.lbl_main_goal.bind("<B1-Motion>", self.do_drag)

        # Line 2: AI detailed real-time action (multiline supported)
        self.lbl_subtask_content = tk.Label(
            self.task_frame,
            text="",
            fg=TEXT_MUTED,
            bg="#0E1118",
            font=("Consolas", 8),
            wraplength=430,
            justify=tk.LEFT,
            anchor="w"
        )
        self.lbl_subtask_content.pack(fill=tk.X, padx=10, pady=(1, 8))
        self.lbl_subtask_content.bind("<Button-1>", self.start_drag)
        self.lbl_subtask_content.bind("<B1-Motion>", self.do_drag)

    def setup_tray(self):
        icon_img = Image.new("RGBA", (64, 64), color=(13, 14, 18, 255))
        draw = ImageDraw.Draw(icon_img)
        draw.polygon([(32, 6), (8, 54), (56, 54)], fill=(255, 153, 0, 255), outline=(255, 255, 255, 255))
        draw.ellipse([(25, 27), (39, 41)], fill=(13, 14, 18, 255))

        menu = pystray.Menu(
            pystray.MenuItem("Show TRIAD", self.show_from_tray, default=True),
            pystray.MenuItem("Minimize to Tray", self.hide_to_tray),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Exit", self.quit_app)
        )
        self.tray_icon = pystray.Icon("TRIAD_MONITOR", icon_img, "TRIAD AI Monitor", menu)
        threading.Thread(target=self.tray_icon.run, daemon=True).start()

    def hide_to_tray(self):
        self.is_manual_hidden = True
        self.root.withdraw()

    def show_from_tray(self, icon=None, item=None):
        self.is_manual_hidden = False
        self.root.after(0, self._restore_window)

    def _restore_window(self):
        self.root.deiconify()
        self.root.lift()
        self.root.attributes("-topmost", True)
        self.root.focus_force()

    def quit_app(self, icon=None, item=None):
        try:
            if self.app_mutex:
                win32api.CloseHandle(self.app_mutex)
                self.app_mutex = None
        except Exception:
            pass
        try:
            if os.path.exists(PID_FILE):
                os.remove(PID_FILE)
        except Exception:
            pass
        try:
            self.tray_icon.stop()
        except Exception:
            pass
        try:
            if matrix_controller:
                matrix_controller.close()
        except Exception:
            pass
        self.root.after(0, self.root.destroy)

    def get_top_hwnd(self):
        try:
            frame = self.root.wm_frame()
            if frame:
                return int(frame, 16)
        except Exception:
            pass
        try:
            inner = self.root.winfo_id()
            parent = ctypes.windll.user32.GetParent(inner)
            return parent if parent else inner
        except Exception:
            return None

    def apply_toolwindow_style(self):
        """Ensures the window NEVER creates a button on the Windows Taskbar."""
        try:
            top_hwnd = self.get_top_hwnd()
            if top_hwnd:
                style = win32gui.GetWindowLong(top_hwnd, win32con.GWL_EXSTYLE)
                new_style = (style | win32con.WS_EX_TOOLWINDOW | win32con.WS_EX_LAYERED) & ~win32con.WS_EX_APPWINDOW
                win32gui.SetWindowLong(top_hwnd, win32con.GWL_EXSTYLE, new_style)
        except Exception:
            pass

    def check_mouse_hover(self):
        """Silky smooth proximity fade + 100% reliable click-through without taskbar button."""
        if not self.is_manual_hidden:
            try:
                cur_x, cur_y = win32api.GetCursorPos()
                ctrl_down = (win32api.GetAsyncKeyState(win32con.VK_CONTROL) & 0x8000) != 0

                is_inside = (self.pos_x <= cur_x <= self.pos_x + self.width and
                             self.pos_y <= cur_y <= self.pos_y + self.height)

                if ctrl_down:
                    target_alpha = 1.0
                    should_click_through = False
                elif is_inside:
                    # Inside the window: completely transparent and 100% click-through!
                    target_alpha = 0.0
                    should_click_through = True
                else:
                    # Outside: calculate distance to window bounding box
                    dx = max(self.pos_x - cur_x, 0, cur_x - (self.pos_x + self.width))
                    dy = max(self.pos_y - cur_y, 0, cur_y - (self.pos_y + self.height))
                    dist = (dx * dx + dy * dy) ** 0.5

                    FADE_RADIUS = 160.0
                    if dist >= FADE_RADIUS:
                        target_alpha = 1.0
                        should_click_through = False
                    else:
                        ratio = dist / FADE_RADIUS
                        target_alpha = ratio ** 1.35
                        should_click_through = (target_alpha < 0.2)

                # Smooth lerp interpolation (~33 FPS)
                if abs(self.current_alpha - target_alpha) > 0.005:
                    self.current_alpha += (target_alpha - self.current_alpha) * 0.28
                    self.current_alpha = max(0.0, min(1.0, self.current_alpha))
                    self.root.attributes("-alpha", self.current_alpha)

                # Toggle WS_EX_TRANSPARENT on the TOP-LEVEL HWND while always enforcing TOOLWINDOW
                if should_click_through != self.is_transparent_mode:
                    try:
                        top_hwnd = self.get_top_hwnd()
                        if top_hwnd:
                            style = win32gui.GetWindowLong(top_hwnd, win32con.GWL_EXSTYLE)
                            base_style = (style | win32con.WS_EX_TOOLWINDOW | win32con.WS_EX_LAYERED) & ~win32con.WS_EX_APPWINDOW
                            if should_click_through:
                                win32gui.SetWindowLong(top_hwnd, win32con.GWL_EXSTYLE, base_style | win32con.WS_EX_TRANSPARENT)
                            else:
                                win32gui.SetWindowLong(top_hwnd, win32con.GWL_EXSTYLE, base_style & ~win32con.WS_EX_TRANSPARENT)
                            self.is_transparent_mode = should_click_through
                    except Exception:
                        pass

            except Exception:
                pass

        self.root.after(30, self.check_mouse_hover)

    def check_ai_lifecycle(self):
        """Auto-close if NO AI processes are running anywhere on the system."""
        try:
            pids = win32process.EnumProcesses()
            ai_running = False
            for pid in pids:
                try:
                    h = win32api.OpenProcess(0x0400 | 0x0010, False, pid)
                    name = win32process.GetModuleFileNameEx(h, 0).lower().split("\\")[-1]
                    win32api.CloseHandle(h)
                    if name in AI_PROCESS_NAMES:
                        ai_running = True
                        break
                except Exception:
                    pass

            if ai_running:
                self.no_ai_counter = 0
            else:
                self.no_ai_counter += 1
                if self.no_ai_counter >= 3:
                    self.quit_app()
                    return
        except Exception:
            pass

        self.root.after(3000, self.check_ai_lifecycle)

    def get_most_recent_conversation(self):
        """Finds whichever conversation the user interacted with most recently from summaries DB."""
        try:
            if os.path.exists(CONV_DB):
                conn = sqlite3.connect(f"file:{CONV_DB}?mode=ro", uri=True)
                cur = conn.cursor()
                cur.execute("SELECT conversation_id, title FROM conversation_summaries ORDER BY (status = 'CASCADE_RUN_STATUS_RUNNING') DESC, last_modified_time DESC LIMIT 1")
                row = cur.fetchone()
                conn.close()
                if row and row[0]:
                    return row[0], row[1].strip()
        except Exception:
            pass
        return None, None

    def get_live_antigravity_status(self):
        """Finds the most recently active Antigravity conversation dynamically."""
        try:
            # 1. Identify active conversation from summaries DB
            active_cid, official_title = self.get_most_recent_conversation()

            # 2. Check transcript
            latest_transcript = None
            if active_cid:
                expected_tp = os.path.join(BRAIN_DIR, active_cid, ".system_generated", "logs", "transcript.jsonl")
                if os.path.exists(expected_tp):
                    latest_transcript = expected_tp

            if not latest_transcript:
                pattern = os.path.join(BRAIN_DIR, "*", ".system_generated", "logs", "transcript.jsonl")
                transcripts = glob.glob(pattern)
                if not transcripts:
                    return "STANDBY", "Ready", "TRIAD Multi-AI Collaboration Engine", TRIAD_CONV_ID
                latest_transcript = max(transcripts, key=os.path.getmtime)
                active_cid = os.path.basename(os.path.dirname(os.path.dirname(os.path.dirname(latest_transcript))))
                if not official_title:
                    official_title = f"Task: {active_cid[:8]}..."

            mtime = os.path.getmtime(latest_transcript)
            age = time.time() - mtime

            # Determine title
            if active_cid == TRIAD_CONV_ID:
                active_title = "TRIAD 多 AI 聯動監控系統 (MAGI HUD)"
            else:
                active_title = official_title if official_title else f"Task: {active_cid[:8]}..."

            with open(latest_transcript, "rb") as f:
                try:
                    f.seek(-8192, os.SEEK_END)
                except OSError:
                    pass
                content = f.read().decode("utf-8", errors="ignore")

            lines = [l.strip() for l in content.split("\n") if l.strip()]
            last = None
            for l in reversed(lines):
                try:
                    last = json.loads(l)
                    break
                except Exception:
                    continue

            if not last:
                return "STANDBY", "Ready", active_title, active_cid

            step_type = last.get("type")
            has_tools = bool(last.get("tool_calls"))

            if step_type == "USER_INPUT":
                if age < 60.0:
                    return "THINKING", "Deep thinking & analyzing instruction...", active_title, active_cid
                return "STANDBY", "Ready", active_title, active_cid
            elif has_tools:
                tool_items = last.get("tool_calls", [])
                details = []
                for t in tool_items:
                    name = t.get("name", "")
                    args = t.get("args", {})
                    if "CommandLine" in args:
                        summary = args.get("toolSummary", "")
                        cmd = args.get("CommandLine", "").strip()
                        details.append(f"{summary or name}: {cmd[:40]}..." if len(cmd) > 40 else f"{summary or name}: {cmd}")
                    elif "Path" in args:
                        details.append(f"{name}: {os.path.basename(args.get('Path', ''))}")
                    else:
                        details.append(name)
                detail_str = " | ".join(details)
                if age < 90.0:
                    return "ACTIVE", f"Executing: {detail_str}", active_title, active_cid
                return "STANDBY", "Ready", active_title, active_cid
            elif step_type in ("GENERIC", "TOOL_RESPONSE"):
                if age < 60.0:
                    return "THINKING", "Synthesizing tool output & reasoning...", active_title, active_cid
                return "STANDBY", "Ready", active_title, active_cid
            else:
                if age < 3.5:
                    return "ACTIVE", "Streaming response to user...", active_title, active_cid
                return "STANDBY", "Ready", active_title, active_cid
        except Exception:
            return "STANDBY", "Ready", "TRIAD Multi-AI Collaboration Engine", TRIAD_CONV_ID

    def get_live_codex_status(self):
        """Detects standalone Codex execution in real time (local app-server + remote exec-server/node_repl)."""
        now = time.time()

        # 0A. Check active Node REPL / Code Mode executions (used by Codex Desktop & Cloud exec-server)
        try:
            active_exec_dir = os.path.join(CODEX_DIR, "node_repl", "active_execs")
            if os.path.isdir(active_exec_dir):
                exec_files = [f for f in os.listdir(active_exec_dir) if f.endswith(".json")]
                if exec_files:
                    newest = max(
                        (os.path.join(active_exec_dir, f) for f in exec_files),
                        key=os.path.getmtime
                    )
                    if now - os.path.getmtime(newest) < 180.0:
                        self._last_codex_remote_ts = now
                        return "ACTIVE", "Codex executing in Node REPL..."
        except Exception:
            pass

        # 0B. Check logs_2.sqlite (Codex Desktop 26.1111+ app-server live logs)
        try:
            if os.path.exists(CODEX_LOGS_DB):
                conn = sqlite3.connect(f"file:{CODEX_LOGS_DB}?mode=ro", uri=True)
                cur = conn.cursor()
                since_ts = int(now) - 300
                cur.execute(
                    """
                    SELECT ts, target, feedback_log_body
                    FROM logs
                    WHERE id > (SELECT COALESCE(MAX(id), 0) - 500 FROM logs)
                      AND ts >= ?
                      AND (
                           feedback_log_body LIKE '%turn/started%'
                        OR feedback_log_body LIKE '%turn/completed%'
                        OR feedback_log_body LIKE '%item/started%'
                        OR feedback_log_body LIKE '%op.dispatch.turn_input%'
                        OR target = 'codex_core::tools::parallel'
                      )
                    ORDER BY id ASC
                    """,
                    (since_ts,)
                )
                rows = cur.fetchall()
                conn.close()

                if rows:
                    open_turns = 0
                    last_active_ts = 0
                    last_tool_ts = 0
                    last_tool_name = ""
                    for ts, target, body in rows:
                        if "turn/started" in body:
                            open_turns += 1
                            last_active_ts = ts
                        elif "turn/completed" in body:
                            open_turns = max(0, open_turns - 1)
                        elif "op.dispatch.turn_input" in body or "item/started" in body or target == "codex_core::tools::parallel":
                            last_active_ts = ts
                            if target == "codex_core::tools::parallel":
                                last_tool_ts = ts
                                m = re.search(r"tool_name=([A-Za-z0-9_.-]+)", body)
                                if m:
                                    last_tool_name = m.group(1)

                    if open_turns > 0 and (now - last_active_ts) < 180.0:
                        if (now - last_tool_ts) < 12.0 and last_tool_name:
                            return "ACTIVE", f"Executing tool: {last_tool_name}"
                        elif (now - last_active_ts) < 8.0:
                            return "ACTIVE", "Codex is actively processing..."
                        return "THINKING", "Codex is reasoning & analyzing..."
        except Exception:
            pass

        # 0C. Check recent remote exec-server / Windows sandbox activity (for Cloud/Remote Codex turns)
        try:
            today_sandbox_log = os.path.join(CODEX_DIR, ".sandbox", f"sandbox.{time.strftime('%Y-%m-%d')}.log")
            if os.path.exists(today_sandbox_log):
                sb_age = now - os.path.getmtime(today_sandbox_log)
                if sb_age < 45.0:
                    return "THINKING", "Codex is reasoning & analyzing..."
        except Exception:
            pass

        last_remote = getattr(self, "_last_codex_remote_ts", 0.0)
        if now - last_remote < 45.0:
            return "THINKING", "Codex thinking on tool output..."

        # 1. Check sqlite thread history DB (legacy)
        try:
            if os.path.exists(CODEX_DB):
                conn = sqlite3.connect(f"file:{CODEX_DB}?mode=ro", uri=True)
                cur = conn.cursor()
                cur.execute("SELECT status, started_at, completed_at FROM thread_turns ORDER BY rowid DESC LIMIT 1")
                row = cur.fetchone()
                if row:
                    status, started_at, completed_at = row
                    cur_epoch = time.time()
                    if status != "completed" or completed_at is None:
                        if cur_epoch - started_at < 120.0:
                            cur.execute("SELECT item_type, item_json FROM thread_items ORDER BY rowid DESC LIMIT 1")
                            item_row = cur.fetchone()
                            detail = "Codex is reasoning & analyzing..."
                            c_state = "THINKING"
                            if item_row:
                                itype, ijson = item_row
                                try:
                                    idata = json.loads(ijson)
                                    if itype == "commandExecution":
                                        cmd = idata.get("command", "")
                                        detail = f"Executing: {cmd[:42]}..."
                                        c_state = "ACTIVE"
                                    elif itype == "fileChange":
                                        changes = idata.get("changes", [])
                                        if changes:
                                            p = os.path.basename(changes[0].get("path", ""))
                                            detail = f"Modifying: {p}"
                                        c_state = "ACTIVE"
                                    elif itype == "agentMessage":
                                        detail = "Codex generating response..."
                                        c_state = "THINKING"
                                except Exception:
                                    pass
                            conn.close()
                            return c_state, detail
                conn.close()
        except Exception:
            pass

        # 2. Check rollout session files
        try:
            pattern = os.path.join(CODEX_SESSIONS_DIR, "**", "rollout-*.jsonl")
            rollouts = glob.glob(pattern, recursive=True)
            if rollouts:
                latest = max(rollouts, key=os.path.getmtime)
                age = time.time() - os.path.getmtime(latest)
                if age <= 60.0:
                    with open(latest, "rb") as f:
                        try: f.seek(-8192, os.SEEK_END)
                        except OSError: pass
                        content = f.read().decode("utf-8", errors="ignore")

                    lines = [l.strip() for l in content.split("\n") if l.strip()]
                    for l in reversed(lines):
                        try:
                            item = json.loads(l)
                            itype_top = item.get("type", "")
                            payload = item.get("payload", {})
                            ptype = payload.get("type") if isinstance(payload, dict) else ""
                            if ptype in ("task_complete", "turn_complete", "turn_aborted"):
                                return "STANDBY", "Ready"
                            elif ptype in ("exec_command_started", "custom_tool_call"):
                                cmd = str(payload.get("command") or payload.get("name") or "").strip()
                                if age <= 15.0:
                                    return "ACTIVE", f"Executing: {cmd[:42]}..."
                                return "THINKING", "Codex reasoning on tool output..."
                            elif ptype in ("patch_apply_started", "item_completed"):
                                if age <= 8.0:
                                    return "ACTIVE", "Applying code changes..."
                                return "THINKING", "Codex analyzing next step..."
                            elif ptype in ("custom_tool_call_output", "token_count") or itype_top == "token_usage_record":
                                return "THINKING", "Codex thinking & synthesizing..."
                            elif ptype == "message" and payload.get("role") == "assistant":
                                if age <= 4.0:
                                    return "ACTIVE", "Codex streaming response..."
                                return "STANDBY", "Ready"
                        except Exception:
                            continue
                    if age <= 25.0:
                        return "THINKING", "Codex thinking..."
        except Exception:
            pass

        return "STANDBY", "Ready"

    def poll_status(self):
        try:
            # 1. Antigravity status & dynamic conversation title
            anti_status, anti_task, active_convo_title, active_cid = self.get_live_antigravity_status()

            # 2. Codex status
            codex_status, codex_task = self.get_live_codex_status()

            # 3. Dynamic Title:
            # If the active conversation is NOT the TRIAD conversation, it MUST show THAT conversation's title!
            if active_cid != TRIAD_CONV_ID:
                main_goal = active_convo_title
            else:
                main_goal = "TRIAD 多 AI 聯動監控系統 (MAGI HUD)"

            claude_status, claude_task = "STANDBY", "Ready"

            # Check shared status file for Claude or explicit dispatches
            if os.path.exists(STATUS_FILE):
                try:
                    with open(STATUS_FILE, "r", encoding="utf-8") as f:
                        data = json.load(f)

                    # Only if in the TRIAD project conversation can status file override main_goal
                    if active_cid == TRIAD_CONV_ID and data.get("main_goal"):
                        main_goal = data["main_goal"]

                    if anti_status == "STANDBY":
                        ag_info = data.get("antigravity", {})
                        if ag_info.get("status") in ["ACTIVE", "THINKING"]:
                            anti_status = ag_info.get("status")
                            anti_task = ag_info.get("task", anti_task)

                    if codex_status == "STANDBY":
                        c_info = data.get("codex", {})
                        if c_info.get("status") == "ACTIVE":
                            codex_status = "ACTIVE"
                            codex_task = c_info.get("task", "Ready")

                    cl_info = data.get("claude", {})
                    claude_status = cl_info.get("status", "STANDBY")
                    claude_task = cl_info.get("task", "Ready")
                except Exception:
                    pass

            # If Codex is the primary active agent standalone
            if self.node_codex.is_active and not self.node_anti.is_active:
                main_goal = "[Codex Standalone Task]"

            self.node_anti.update_state(anti_status)
            self.node_codex.update_state(codex_status)
            self.node_claude.update_state(claude_status)

            is_anyone_active = (self.node_anti.is_active or self.node_codex.is_active or self.node_claude.is_active)

            if is_anyone_active:
                if not self.is_task_visible:
                    self.task_frame.pack(fill=tk.X, side=tk.TOP, padx=8, pady=(4, 8))
                    self.is_task_visible = True

                self.lbl_main_goal.config(text=main_goal)

                active_items = []
                if self.node_anti.is_active:
                    active_items.append(f"[ANTIGRAVITY] {anti_task}")
                if self.node_codex.is_active:
                    active_items.append(f"[CODEX] {codex_task}")
                if self.node_claude.is_active:
                    active_items.append(f"[CLAUDE] {claude_task}")

                self.lbl_subtask_content.config(text="\n".join(active_items) if active_items else "Processing...")

                # Dynamic line highlights for multi-AI simultaneous cooperation
                left_col = "#FF2200" if codex_status in ["ACTIVE", "RUNNING"] else ("#FF9900" if (codex_status == "THINKING" or anti_status == "THINKING") else "#1B2232")
                right_col = "#FF2200" if claude_status in ["ACTIVE", "RUNNING"] else ("#FF9900" if (claude_status == "THINKING" or anti_status == "THINKING") else "#1B2232")
                bottom_col = "#00E5FF" if (self.node_codex.is_active and self.node_claude.is_active) else "#1B2232"

                self.canvas.itemconfig(self.line_left, fill=left_col)
                self.canvas.itemconfig(self.line_right, fill=right_col)
                self.canvas.itemconfig(self.line_bottom, fill=bottom_col)

                # Dynamic downward height expansion
                self.root.update_idletasks()
                h_header = self.header_bar.winfo_reqheight()
                h_task = self.task_frame.winfo_reqheight()
                new_h = h_header + 175 + h_task + 16
                if new_h != self.height:
                    self.height = new_h
                    self.root.geometry(f"{self.width}x{self.height}+{self.pos_x}+{self.pos_y}")

            else:
                if self.is_task_visible:
                    self.task_frame.pack_forget()
                    self.is_task_visible = False

                self.canvas.itemconfig(self.line_left, fill="#1B2232")
                self.canvas.itemconfig(self.line_right, fill="#1B2232")
                self.canvas.itemconfig(self.line_bottom, fill="#1B2232")

                if self.height != self.standby_height:
                    self.height = self.standby_height
                    self.root.geometry(f"{self.width}x{self.height}+{self.pos_x}+{self.pos_y}")

            # Update AniMe Matrix LED panel (180° inverted for closed-lid display)
            if matrix_controller:
                try:
                    if is_anyone_active:
                        if anti_status in ["ACTIVE", "THINKING"]:
                            agent = "GEMINI"
                            status = anti_status
                        elif codex_status in ["ACTIVE", "THINKING"]:
                            agent = "CODEX"
                            status = codex_status
                        elif claude_status in ["ACTIVE", "THINKING"]:
                            agent = "CLAUDE"
                            status = claude_status
                        else:
                            agent = "TRIAD"
                            status = "ACTIVE"

                        matrix_controller.update_display(agent, status, inverted=True)
                    else:
                        matrix_controller.update_display("TRIAD", "STANDBY", inverted=True)
                except Exception:
                    pass

        except Exception:
            pass

        self.root.after(300, self.poll_status)

    def run(self):
        self.root.lift()
        self.root.focus_force()
        self.root.mainloop()

if __name__ == "__main__":
    app = TriadMonitorApp()
    app.run()
