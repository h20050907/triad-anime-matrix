import os
import sys
import time
import subprocess
import ctypes
import win32api
import win32event
import win32process

AI_PROCESS_NAMES = {"antigravity.exe", "claude.exe", "codex.exe"}
MUTEX_NAME = "TRIAD_MAGI_MONITOR_MUTEX"
LAUNCH_SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "launch_magi.py")
PYTHON_EXE = sys.executable.replace("python.exe", "pythonw.exe")
if not os.path.exists(PYTHON_EXE):
    PYTHON_EXE = sys.executable

# Win32 Power Management Constants
ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
ES_AWAYMODE_REQUIRED = 0x00000040

def set_keep_awake(enable=True):
    """
    Informs Windows Kernel (via SetThreadExecutionState) to never sleep or hibernate
    while AI background tasks are running, even when the laptop lid is closed.
    Away Mode keeps CPU, RAM, disk, and network alive while the screen is off.
    """
    try:
        if enable:
            ctypes.windll.kernel32.SetThreadExecutionState(
                ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_AWAYMODE_REQUIRED
            )
        else:
            ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS)
    except Exception:
        pass

def is_any_ai_running():
    try:
        pids = win32process.EnumProcesses()
        for pid in pids:
            try:
                h = win32api.OpenProcess(0x0400 | 0x0010, False, pid)
                name = win32process.GetModuleFileNameEx(h, 0).lower().split("\\")[-1]
                win32api.CloseHandle(h)
                if name in AI_PROCESS_NAMES:
                    return True
            except Exception:
                pass
    except Exception:
        pass
    return False

def is_monitor_running():
    try:
        m = win32event.OpenMutex(0x00100000, False, MUTEX_NAME)
        if m:
            win32api.CloseHandle(m)
            return True
    except Exception:
        pass
    return False

def start_monitor():
    try:
        subprocess.run([sys.executable, LAUNCH_SCRIPT], capture_output=True, timeout=10)
    except Exception:
        pass

def stop_monitor():
    try:
        cmd = 'Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like "*magi_monitor.py*" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }'
        subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, timeout=5)
    except Exception:
        pass

def main_loop():
    idle_count = 0
    while True:
        try:
            ai_running = is_any_ai_running()
            hud_running = is_monitor_running()

            if ai_running:
                idle_count = 0
                set_keep_awake(True)
                if not hud_running:
                    start_monitor()
            else:
                idle_count += 1
                # If no AI running for 3 consecutive checks (approx 6 seconds)
                if idle_count >= 3:
                    set_keep_awake(False)
                    if hud_running:
                        stop_monitor()

        except Exception:
            pass

        time.sleep(2)

if __name__ == "__main__":
    main_loop()
