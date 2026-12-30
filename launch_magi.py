import win32process
import os
import sys
import subprocess

try:
    subprocess.run(
        ["powershell", "-NoProfile", "-Command", "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*magi_monitor.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"],
        capture_output=True,
        timeout=5
    )
except Exception:
    pass

si = win32process.STARTUPINFO()
si.lpDesktop = r"WinSta0\Default"

script_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "magi_monitor.py")
python_exe = sys.executable.replace("python.exe", "pythonw.exe")
if not os.path.exists(python_exe):
    python_exe = sys.executable

cmd = f'"{python_exe}" "{script_path}"'
hProcess, hThread, dwProcessId, dwThreadId = win32process.CreateProcess(
    None,
    cmd,
    None,
    None,
    False,
    0,
    None,
    None,
    si
)
print(f"Launched clean single TRIAD Monitor on desktop! PID: {dwProcessId}")
