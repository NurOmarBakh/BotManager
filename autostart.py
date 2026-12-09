"""Start with Windows: a value in HKCU\\...\\Run, no admin rights needed.

The registry itself is the setting: Windows lets the user turn the entry off in Task Manager
(Startup apps), so we read it from there instead of keeping a copy in settings.json.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional

try:
    import winreg
except ImportError:  # не Windows
    winreg = None

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
# сюда Диспетчер задач пишет «Отключено» для записи из Run, саму запись он не удаляет
APPROVED_KEY = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"
VALUE = "BotManager"
TRAY_ARG = "--tray"  # при автозапуске окно не показывается, только иконка в трее


def command() -> str:
    """Command line Windows runs at sign-in: the exe, or pythonw + app.py when running from source."""
    if getattr(sys, "frozen", False):
        return f'"{Path(sys.executable).resolve()}" {TRAY_ARG}'
    exe = Path(sys.executable).resolve()
    pythonw = exe.with_name("pythonw.exe")
    if pythonw.is_file():
        exe = pythonw
    script = Path(__file__).resolve().with_name("app.py")
    return f'"{exe}" "{script}" {TRAY_ARG}'


def current() -> Optional[str]:
    """The command now registered, or None if autostart is off."""
    if winreg is None:
        return None
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            value, _ = winreg.QueryValueEx(k, VALUE)
            return str(value)
    except OSError:
        return None


def disabled_in_task_manager() -> bool:
    """Task Manager marks a disabled entry with an odd first byte (0x03); 0x02 or no value means enabled."""
    if winreg is None:
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, APPROVED_KEY) as k:
            value, _ = winreg.QueryValueEx(k, VALUE)
            return bool(value) and value[0] % 2 == 1
    except (OSError, TypeError, IndexError):
        return False


def is_enabled() -> bool:
    return current() is not None and not disabled_in_task_manager()


def _clear_approved() -> None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, APPROVED_KEY, 0, winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, VALUE)
    except OSError:
        pass


def set_enabled(on: bool) -> None:
    if winreg is None:
        raise OSError("autostart is only available on Windows")
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, VALUE, 0, winreg.REG_SZ, command())
        else:
            try:
                winreg.DeleteValue(k, VALUE)
            except FileNotFoundError:
                pass
    _clear_approved()  # включили — снимаем «Отключено» из Диспетчера задач; выключили — убираем хвост


def refresh() -> None:
    """If the exe was moved, point the entry at the new path. Only the exe does this,
    so running from source never takes over the entry the exe registered."""
    if getattr(sys, "frozen", False) and is_enabled() and current() != command():
        try:
            set_enabled(True)
        except OSError:
            pass
