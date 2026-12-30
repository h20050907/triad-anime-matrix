import os
import math
import struct
import time
import queue
import threading
import ctypes
from ctypes import wintypes
import hid
from PIL import Image, ImageDraw, ImageFont
import win32gui
import win32con

LOG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "anime_matrix.log")

def log(msg):
    try:
        t = time.strftime("%Y-%m-%d %H:%M:%S")
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(f"[{t}] {msg}\n")
    except Exception:
        pass

# Ensure current process and thread never get suspended during display off / Away Mode
ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
ES_AWAYMODE_REQUIRED = 0x00000040
try:
    ctypes.windll.kernel32.SetThreadExecutionState(
        ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_AWAYMODE_REQUIRED
    )
    log("SetThreadExecutionState initialized successfully.")
except Exception as e:
    log(f"SetThreadExecutionState error: {e}")

class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", wintypes.BYTE * 8)
    ]

# BA3E0F4D-B817-4094-A2D1-D56379E640F3 (Lid Switch)
GUID_LIDSWITCH = GUID(
    0xBA3E0F4D, 0xB817, 0x4094,
    (wintypes.BYTE * 8)(0xA2, 0xD1, 0xD5, 0x63, 0x79, 0xE6, 0x40, 0xF3)
)

# 6FE69556-704A-47A0-8F24-C2184F600479 (Display State: 0=Off, 1=On)
GUID_DISPLAY = GUID(
    0x6FE69556, 0x704A, 0x47A0,
    (wintypes.BYTE * 8)(0x8F, 0x24, 0xC2, 0x18, 0x4F, 0x60, 0x04, 0x79)
)

class POWERBROADCAST_SETTING(ctypes.Structure):
    _fields_ = [
        ("PowerSetting", GUID),
        ("DataLength", wintypes.DWORD),
        ("Data", wintypes.BYTE)
    ]

class LidAndDisplayListener:
    """Listens for hardware lid closure and display off events from Windows Kernel & G-Helper."""
    def __init__(self):
        self.is_lid_closed = False
        self.is_display_off = False
        self._thread = threading.Thread(target=self._run_message_pump, daemon=True)
        self._thread.start()

    def _run_message_pump(self):
        try:
            def wndproc(hwnd, msg, wparam, lparam):
                if msg == win32con.WM_POWERBROADCAST:
                    if wparam == 0x8013: # PBT_POWERSETTINGCHANGE
                        setting = POWERBROADCAST_SETTING.from_address(lparam)
                        g = setting.PowerSetting
                        if g.Data1 == 0xBA3E0F4D: # LIDSWITCH
                            self.is_lid_closed = (setting.Data == 0)
                            log(f"Kernel event GUID_LIDSWITCH changed: {self.is_lid_closed}")
                        elif g.Data1 == 0x6FE69556: # DISPLAY STATE
                            self.is_display_off = (setting.Data == 0)
                            log(f"Kernel event GUID_DISPLAY changed: {self.is_display_off}")
                return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)

            wc = win32gui.WNDCLASS()
            wc.lpfnWndProc = wndproc
            wc.lpszClassName = "TriadPowerListenerStatic"
            atom = win32gui.RegisterClass(wc)
            hwnd = win32gui.CreateWindow(
                atom, "TriadPowerListener", 0, 0, 0, 0, 0,
                win32con.HWND_MESSAGE, 0, 0, None
            )

            reg_func = ctypes.windll.user32.RegisterPowerSettingNotification
            reg_func.restype = wintypes.HANDLE
            reg_func.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]

            reg_func(hwnd, ctypes.byref(GUID_LIDSWITCH), 0)
            reg_func(hwnd, ctypes.byref(GUID_DISPLAY), 0)
            log(f"PowerSettingNotification registered on HWND_MESSAGE {hwnd}")

            while True:
                win32gui.PumpWaitingMessages()
                time.sleep(0.05)
        except Exception as e:
            log(f"Error in power message pump: {e}")

    @property
    def is_screen_closed(self):
        # 1. Direct Kernel Windows event
        if self.is_lid_closed or self.is_display_off:
            return True

        # 2. Real-time G-Helper ACPI log tail check
        try:
            p = os.path.expandvars(r"%APPDATA%\GHelper\log.txt")
            if os.path.exists(p):
                with open(p, "rb") as f:
                    try:
                        f.seek(-4096, os.SEEK_END)
                    except OSError:
                        pass
                    content = f.read().decode("utf-8", errors="ignore")
                for l in reversed([x.strip() for x in content.split("\n") if x.strip()]):
                    if "Lid Closed" in l:
                        return True
                    elif "Lid Open" in l:
                        return False
        except Exception:
            pass
        return False

# Global Power Listener
power_listener = LidAndDisplayListener()

# -----------------------------------------------------------------
# Custom Pixel-Perfect Glyph Library (Standard 6x6 Matrix)
# -----------------------------------------------------------------
G_GLYPH_PAT = [
    ".####.",
    "##..##",
    "##....",
    "##.###",
    "##..##",
    ".####."
]
G_GLYPH_IMG = Image.new("L", (6, 6), 0)
for _gy, _grow in enumerate(G_GLYPH_PAT):
    for _gx, _gch in enumerate(_grow):
        if _gch == '#':
            G_GLYPH_IMG.putpixel((_gx, _gy), 255)

class AniMeMatrixController:
    """
    AniMe Matrix Controller for ASUS ROG Zephyrus G14 (GA401):
    - Lid OPEN: Hardware completely released for Armoury Crate / G-Helper user animations.
    - Lid CLOSED: Seizes hardware control, renders 180° inverted AI status:
        * Unified HUD layout: Dynamic Radar & Sonar Waves directly above GEMINI (Y=20..33).
        * Subtle Breathing Glow: Smooth text luminescence during AI thinking.
        * Custom Pixel-Perfect G: Symmetrical 2px stroke, clean rounded corners.
        * Uniform 1px Spacing: Flawless kerning across all letters (I-K, I-N, H-I).
        * 100% Zero Clipping: Entire stem of T is fully rendered within physical LEDs!
        * Anti-sleep heartbeat: Keeps Windows awake on AC power while lid is closed.
    """
    def __init__(self):
        self.max_cols = 33
        self.max_rows = 55
        self.led_count = 1245
        self.page_len = 410
        self.full_rows = 5
        self.led_start = 1
        
        self.text_delta_x = 10
        self.text_delta_y = 47
        
        self.row_start = [0] * self.max_rows
        self.row_first = [0] * self.max_rows
        self.row_width = [0] * self.max_rows
        
        for y in range(self.max_rows):
            self.row_start[y] = self._row_to_linear_address(y)
            self.row_first[y] = self._first_x(y)
            self.row_width[y] = 33
            
        self.buffer = bytearray(self.led_count)
        self.dev = None
        self._connected = False
        
        self.current_agent = "GEMINI"
        self.current_status = "STANDBY"
        self.current_subtext = ""
        self.current_inverted = True
        
        # Load base font for glyph extraction
        try:
            self._font = ImageFont.truetype("calibrib.ttf", 10)
        except Exception:
            try:
                self._font = ImageFont.truetype("arialbd.ttf", 10)
            except Exception:
                self._font = ImageFont.load_default()

        # Cache of extracted glyph bitmaps
        self._glyph_cache = {}
        self._init_glyph_cache()

        self.frame_count = 0
        self._running = True
        self._worker_thread = threading.Thread(target=self._worker_loop, daemon=True)
        self._worker_thread.start()
        log("AniMe Matrix Controller initialized.")

    def _first_x(self, y):
        if y < 5 and y % 2 == 0:
            return 1
        return math.ceil(max(0, y - self.full_rows) / 2.0)

    def _pitch(self, y):
        if y in (0, 2, 4):
            return 33
        elif y in (1, 3):
            return 35
        else:
            return 36 - y // 2

    def _row_to_linear_address(self, y):
        ret = self.led_start
        for i in range(y):
            ret += self._pitch(i)
        return ret

    def _init_glyph_cache(self):
        """Pre-extracts clean tight glyph bitmaps for uniform letter spacing."""
        chars = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789: "
        for c in chars:
            if c == 'G':
                self._glyph_cache['G'] = (G_GLYPH_IMG, 6)
                continue
            if c == ' ':
                sp_img = Image.new("L", (3, 6), 0)
                self._glyph_cache[' '] = (sp_img, 3)
                continue
            img = Image.new("L", (20, 15), 0)
            d = ImageDraw.Draw(img)
            d.text((2, 2), c, font=self._font, fill=255)
            min_x, max_x = 20, -1
            min_y, max_y = 15, -1
            for y in range(15):
                for x in range(20):
                    if img.getpixel((x, y)) > 50:
                        min_x = min(min_x, x)
                        max_x = max(max_x, x)
                        min_y = min(min_y, y)
                        max_y = max(max_y, y)
            if max_x >= min_x and max_y >= min_y:
                w = max_x - min_x + 1
                cropped = img.crop((min_x, min_y, max_x + 1, max_y + 1))
                self._glyph_cache[c] = (cropped, w)
            else:
                self._glyph_cache[c] = (Image.new("L", (4, 6), 0), 4)

    def _render_word_bitmap(self, word, gap=1):
        """Assembles a string into a clean bitmap with strictly uniform 1px spacing."""
        glyphs = [self._glyph_cache.get(c, self._glyph_cache.get(' ', (Image.new("L", (3, 6), 0), 3))) for c in word]
        total_w = sum(w for _, w in glyphs) + gap * (len(glyphs) - 1)
        res = Image.new("L", (total_w, 6), 0)
        cur_x = 0
        for cropped, w in glyphs:
            res.paste(cropped, (cur_x, 0))
            cur_x += w + gap
        return res

    def connect(self):
        if self._connected and self.dev:
            return True
        try:
            devices = hid.enumerate(0x0B05, 0x193B)
            for d in devices:
                if d['usage'] == 0x80:
                    self.dev = hid.device()
                    self.dev.open_path(d['path'])
                    self._connected = True
                    self._init_device()
                    log("HID 0x0B05:0x193B opened and initialized successfully.")
                    return True
        except Exception as e:
            log(f"HID open failed: {e}")
            self.dev = None
            self._connected = False
        return False

    def release_device(self):
        """Releases the HID handle cleanly and restores built-in animation when lid opens."""
        if self.dev:
            try:
                # Restore factory built-in animation when lid opens
                self._send_packet(b"ASUS Tech.Inc.")
                self._send_packet([0xC3, 0x01, 0x00])  # Display On
                self._send_packet([0xC0, 0x04, 0x03])  # Brightness
                self._send_packet([0xC4, 0x01, 0x00])  # Enable Built-in anim
                self._send_packet([0xC5, 0x0F])        # Select standard ROG animation
                self.dev.close()
                log("HID device released and built-in animation restored.")
            except Exception as e:
                log(f"Error releasing HID: {e}")
            self.dev = None
            self._connected = False

    def _send_packet(self, cmd_bytes):
        if not self.dev:
            return -1
        buf = bytearray(640)
        buf[0] = 0x5E
        for i, b in enumerate(cmd_bytes):
            buf[1 + i] = b
        try:
            return self.dev.send_feature_report(list(buf))
        except Exception as e:
            log(f"send_feature_report error: {e}")
            self._connected = False
            self.dev = None
            return -1

    def _init_device(self):
        """Initializes device ONCE upon connection: Display On FIRST, then disable built-in animation."""
        self._send_packet(b"ASUS Tech.Inc.")
        self._send_packet([0xC3, 0x01, 0x00])  # 1. Display On FIRST (wakes controller state machine)
        self._send_packet([0xC0, 0x04, 0x03])  # 2. Max Brightness
        self._send_packet([0xC4, 0x01, 0x80])  # 3. Disable Built-in anim AFTER Display On!
        self._send_packet([0xC5, 0x00])        # 4. Clear Built-in animation select register

    def clear(self):
        for i in range(self.led_count):
            self.buffer[i] = 0

    def _set_led_linear(self, address, value):
        if 0 <= address < self.led_count:
            self.buffer[address] = max(0, min(255, int(value)))

    def _set_led_planar(self, x, y, value):
        if 0 <= y < self.max_rows:
            if self.row_first[y] <= x < self.row_width[y]:
                addr = self.row_start[y] - self.row_first[y] + x
                self._set_led_linear(addr, value)

    def _planar(self, x, y, delta_x, delta_y):
        dx = x + delta_x
        dy = y - delta_y
        pl_x = (dx - dy) // 2
        pl_y = dx + dy
        if dx - dy == -1:
            pl_x = -1
        return pl_x, pl_y

    def _present(self):
        page = 0
        while page * self.page_len < self.led_count:
            start = page * self.page_len
            end = min(self.led_count, (page + 1) * self.page_len)
            chunk = self.buffer[start:end]

            header = bytearray([0xC0, 0x02])
            header += struct.pack('<HH', start + 1, end - start)
            self._send_packet(header + chunk)
            page += 1

        self._send_packet([0xC0, 0x03])

    def _render_frame(self, agent, status, subtext="", inverted=True, frame_idx=0):
        self.clear()

        # Clean string labels
        agent_clean = agent.upper().replace("ANTI", "GEMINI").replace("ANTIGRAVITY", "GEMINI").strip()
        status_clean = status.upper().strip()

        # -------------------------------------------------------------
        # 1. UNIFIED QUANTUM RADAR ANIMATION (Directly above GEMINI: Y=20..33)
        # Multi-layer ripple waves + sweeping radar beam + pulsating core
        # -------------------------------------------------------------
        img_anim = Image.new("L", (50, 50), 0)
        draw_a = ImageDraw.Draw(img_anim)
        cx, cy = 26.0, 26.0

        if status_clean in ["THINKING", "THINK"]:
            # Concentric expanding sonar ripple waves
            for wave in range(3):
                r = ((frame_idx * 0.7 + wave * 3.5) % 10.5) + 1.5
                alpha = max(60, int(255 * (1.0 - (r / 11.5))))
                num_pts = max(8, int(r * 4.5))
                for p_idx in range(num_pts):
                    ang = p_idx * (2 * math.pi / num_pts)
                    px = int(round(cx + r * math.cos(ang)))
                    py = int(round(cy + r * math.sin(ang)))
                    if 20 <= py <= 33:
                        draw_a.point((px, py), fill=alpha)

            # Sweeping 360-degree radar beam with trailing sweep sector
            beam_ang = frame_idx * 0.35
            for beam_d in range(2, 9):
                for trail_step in range(3):
                    t_ang = beam_ang - trail_step * 0.15
                    px = int(round(cx + beam_d * math.cos(t_ang)))
                    py = int(round(cy + beam_d * math.sin(t_ang)))
                    if 20 <= py <= 33:
                        b_val = max(60, int((255 - trail_step * 70) * (beam_d / 9.0)))
                        draw_a.point((px, py), fill=b_val)

            # Pulsating central quantum diamond core
            p = int(220 + 35 * math.sin(frame_idx * 0.5))
            for dx, dy in [(0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)]:
                draw_a.point((int(cx + dx), int(cy + dy)), fill=p)

        elif status_clean in ["ACTIVE", "WORKING", "BUSY"]:
            # Full-scale high-speed dual-beam cyber radar + expanding shockwaves + pulsating core
            for wave in range(3):
                r = ((frame_idx * 0.85 + wave * 3.5) % 10.5) + 1.5
                alpha = max(70, int(255 * (1.0 - (r / 11.5))))
                num_pts = max(8, int(r * 4.5))
                for p_idx in range(num_pts):
                    ang = p_idx * (2 * math.pi / num_pts)
                    px = int(round(cx + r * math.cos(ang)))
                    py = int(round(cy + r * math.sin(ang)))
                    if 20 <= py <= 33:
                        draw_a.point((px, py), fill=alpha)

            # Dual 180-degree opposing sweeping radar beams with trailing sectors
            for beam_offset in (0.0, math.pi):
                beam_ang = frame_idx * 0.45 + beam_offset
                for beam_d in range(2, 10):
                    for trail_step in range(3):
                        t_ang = beam_ang - trail_step * 0.16
                        px = int(round(cx + beam_d * math.cos(t_ang)))
                        py = int(round(cy + beam_d * math.sin(t_ang)))
                        if 20 <= py <= 33:
                            b_val = max(75, int((255 - trail_step * 65) * (beam_d / 9.5)))
                            draw_a.point((px, py), fill=b_val)

            # Pulsating central quantum diamond core
            p = int(225 + 30 * math.sin(frame_idx * 0.6))
            for dx, dy in [(0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)]:
                draw_a.point((int(cx + dx), int(cy + dy)), fill=p)

        else:
            # Standby calm breathing halo
            b = int(160 + 80 * math.sin(frame_idx * 0.2))
            for r in [3.0, 5.0]:
                for a_deg in range(0, 360, 60):
                    rad = math.radians(a_deg)
                    px = int(round(cx + r * math.cos(rad)))
                    py = int(round(cy + r * math.sin(rad)))
                    if 20 <= py <= 33:
                        draw_a.point((px, py), fill=b)
            draw_a.point((int(cx), int(cy)), fill=220)

        # Plot animation (Fixed inversion: sx=48, sy=52)
        pixels_a = [
            (48 - x, 52 - y, img_anim.getpixel((x, y)))
            for y in range(20, 34) for x in range(50)
            if img_anim.getpixel((x, y)) > 30
        ]
        for x, y, v in pixels_a:
            pl_x, pl_y = self._planar(x, y, self.text_delta_x, self.text_delta_y)
            self._set_led_planar(pl_x, pl_y, v)

        # -------------------------------------------------------------
        # 2. PIXEL-PERFECT TEXT BLOCK (Uniform 1px spacing, subtle breathing glow)
        # Line 1: GEMINI at Y=35 (x=10, w=34)
        # Line 2: THINKING / STATUS at Y=42 (x=4..5, w<=45)
        # -------------------------------------------------------------
        bmp_agent = self._render_word_bitmap(agent_clean, gap=1)
        bmp_status = self._render_word_bitmap(status_clean, gap=1)

        # Subtle breathing glow on status while thinking or active
        if status_clean in ["THINKING", "THINK", "ACTIVE", "WORKING", "BUSY"]:
            glow_factor = (225 + 30 * math.sin(frame_idx * 0.3)) / 255.0
        else:
            glow_factor = 1.0

        img_text = Image.new("L", (60, 60), 0)

        # Center agent (Line 1 at y=35)
        agent_x = max(6, 26 - bmp_agent.width // 2)
        img_text.paste(bmp_agent, (agent_x, 35))

        # Position status (Line 2 at y=42)
        # Shifted right to x >= 4 so bottom stem of T is 100% within physical bounds!
        status_x = max(4, 26 - bmp_status.width // 2)
        if glow_factor < 0.99:
            bmp_status_glow = Image.eval(bmp_status, lambda v: int(v * glow_factor))
            img_text.paste(bmp_status_glow, (status_x, 42))
        else:
            img_text.paste(bmp_status, (status_x, 42))

        # Plot text (Fixed inversion: sx=49, sy=84)
        pixels_t = [
            (49 - x, 84 - y, img_text.getpixel((x, y)))
            for y in range(35, 49) for x in range(60)
            if img_text.getpixel((x, y)) > 30
        ]
        for x, y, v in pixels_t:
            pl_x, pl_y = self._planar(x, y, self.text_delta_x, self.text_delta_y)
            self._set_led_planar(pl_x, pl_y, v)

    def _worker_loop(self):
        """Active closed-lid driving loop running at smooth 10 FPS."""
        last_is_closed = None
        last_wake_tick = time.time()
        closed_session_frames = 0

        while self._running:
            try:
                is_closed = power_listener.is_screen_closed
                if is_closed != last_is_closed:
                    log(f"Lid state changed: is_closed={is_closed}")
                    last_is_closed = is_closed
                    closed_session_frames = 0
                    if is_closed:
                        # Wait 0.6s for G-Helper / Windows to completely finish lid-closed Matrix Off
                        time.sleep(0.6)

                if not is_closed:
                    # LID IS OPEN:
                    # Release device immediately and restore built-in animation!
                    if self._connected:
                        log("Lid is OPEN: releasing device and restoring built-in animation.")
                        self.release_device()
                    time.sleep(0.3)
                    continue

                # LID IS CLOSED:
                # Seize device and stream inverted AI status with smooth animation
                if not self.connect():
                    time.sleep(0.5)
                    continue

                # Non-blanking safeguard at 1.0s after lid close to ensure built-in anim stays off
                if closed_session_frames == 10:
                    self._send_packet([0xC4, 0x01, 0x80])
                    self._send_packet([0xC5, 0x00])
                closed_session_frames += 1

                # Anti-sleep heartbeat (resets Windows idle timer without touching USB)
                now = time.time()
                if now - last_wake_tick > 15.0:
                    last_wake_tick = now
                    try:
                        ctypes.windll.kernel32.SetThreadExecutionState(
                            ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_AWAYMODE_REQUIRED
                        )
                        ctypes.windll.user32.mouse_event(1, 0, 0, 0, 0)
                    except Exception:
                        pass

                # Render frame at current animation tick
                self._render_frame(
                    self.current_agent,
                    self.current_status,
                    self.current_subtext,
                    self.current_inverted,
                    self.frame_count
                )
                self._present()
                self.frame_count += 1

                # 10 FPS smooth animation rate (0.1s delay)
                time.sleep(0.1)

            except Exception as e:
                log(f"Error in AniMe Matrix worker loop: {e}")
                time.sleep(0.3)

    def update_display(self, agent, status, subtext="", inverted=True, force=False):
        """Non-blocking update of target status and agent."""
        self.current_agent = agent
        self.current_status = status
        self.current_subtext = subtext
        self.current_inverted = inverted

    def close(self):
        self._running = False
        self.release_device()

# Global Singleton
matrix_controller = AniMeMatrixController()
