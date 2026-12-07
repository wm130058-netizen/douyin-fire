from __future__ import annotations

import os
import subprocess
from pathlib import Path

from app.logger import get_logger

logger = get_logger("douyin_fire.autostart")

BASE_DIR = Path(__file__).resolve().parent.parent
SHORTCUT_NAME = "抖音自动续火花.lnk"


def get_startup_shortcut_path() -> Path:
    appdata = os.environ.get("APPDATA")
    if appdata:
        startup_dir = Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
    else:
        startup_dir = Path.home() / "AppData" / "Roaming" / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
    return startup_dir / SHORTCUT_NAME


def is_autostart_enabled() -> bool:
    return get_startup_shortcut_path().exists()


def enable_autostart() -> tuple[bool, str]:
    shortcut_path = get_startup_shortcut_path()
    pythonw = BASE_DIR / ".venv" / "Scripts" / "pythonw.exe"
    if not pythonw.exists():
        pythonw = BASE_DIR / ".venv" / "Scripts" / "python.exe"
    if not pythonw.exists():
        return False, "未找到 .venv Python 可执行文件"

    shortcut_path.parent.mkdir(parents=True, exist_ok=True)
    ps_script = (
        "$shell = New-Object -ComObject WScript.Shell; "
        f"$s = $shell.CreateShortcut('{_ps_escape(str(shortcut_path))}'); "
        f"$s.TargetPath = '{_ps_escape(str(pythonw))}'; "
        "$s.Arguments = 'main.py'; "
        f"$s.WorkingDirectory = '{_ps_escape(str(BASE_DIR))}'; "
        "$s.IconLocation = '%SystemRoot%\\System32\\shell32.dll,13'; "
        "$s.Description = '抖音自动续火花后台服务'; "
        "$s.Save()"
    )
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_script],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if res.returncode != 0:
            err = (res.stderr or res.stdout or "").strip()
            return False, f"创建开机自启快捷方式失败: {err}"
        logger.info("已开启 Windows 开机自启（静默后台模式）: %s", shortcut_path)
        return True, "已开启 Windows 开机自启（登录系统后静默启动服务）"
    except Exception as exc:
        return False, f"创建开机自启快捷方式异常: {exc}"


def disable_autostart() -> tuple[bool, str]:
    shortcut_path = get_startup_shortcut_path()
    try:
        if shortcut_path.exists():
            shortcut_path.unlink()
        logger.info("已关闭 Windows 开机自启")
        return True, "已关闭 Windows 开机自启"
    except Exception as exc:
        return False, f"移除开机自启失败: {exc}"


def _ps_escape(value: str) -> str:
    return value.replace("'", "''")
