"""Иконка в трее. Свой поток pystray, команды в окно идут через очередь App.q."""
from __future__ import annotations

import sys
from pathlib import Path
from typing import TYPE_CHECKING, List, Tuple

import pystray
from PIL import Image, ImageDraw, ImageEnhance
from pystray import Menu, MenuItem as Item

from i18n import t

if TYPE_CHECKING:
    from app import App

Snapshot = List[Tuple[str, str, bool]]   # (id, имя, запущен)

BLUE = (42, 171, 238, 255)


ICON_PATH = Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / "assets" / "icon.png"


def _fallback_icon() -> Image.Image:
    """Голубой круг с бумажным самолётиком — если assets/icon.png не нашёлся."""
    S = 256
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((8, 8, S - 8, S - 8), fill=BLUE)
    d.polygon([(52, 126), (196, 68), (172, 192), (126, 160), (104, 186), (104, 150)], fill="white")
    d.polygon([(104, 150), (196, 68), (126, 160)], fill=(200, 230, 248, 255))
    return img


def make_icon(active: bool, size: int = 64) -> Image.Image:
    """Иконка приложения; когда ни один бот не запущен — обесцвеченная."""
    try:
        img = Image.open(ICON_PATH).convert("RGBA")
    except OSError:
        img = _fallback_icon()
    if not active:
        gray = ImageEnhance.Color(img).enhance(0.15)
        img = ImageEnhance.Brightness(gray).enhance(0.85)
    return img.resize((size, size), Image.LANCZOS)


class Tray:
    def __init__(self, app: "App") -> None:
        self.app = app
        self.snapshot: Snapshot = []
        self._active = None
        self.icon = pystray.Icon("BotManager", make_icon(False), "Bot Manager", menu=Menu(self._items))
        self.icon.run_detached()

    def _call(self, fn, *args):
        # колбэки pystray приходят из его потока — Tk трогаем только из главного
        return lambda icon, item: self.app.q.put(("call", None, (fn, args)))

    def _items(self):
        yield Item(t("tray_open"), self._call(self.app.show_window), default=True)
        yield Menu.SEPARATOR
        if self.snapshot:
            for bot_id, name, running in self.snapshot:
                yield Item(name, self._call(self.app.toggle_bot, bot_id), checked=lambda item, r=running: r)
        else:
            yield Item(t("tray_no_bots"), None, enabled=False)
        yield Menu.SEPARATOR
        yield Item(t("start_all"), self._call(self.app.start_all))
        yield Item(t("stop_all"), self._call(self.app.stop_all))
        yield Menu.SEPARATOR
        yield Item(t("exit"), self._call(self.app.quit_app))

    def update(self, snapshot: Snapshot, force: bool = False) -> None:
        if snapshot == self.snapshot and not force:
            return
        self.snapshot = snapshot
        running = sum(r for _, _, r in snapshot)
        active = running > 0
        if active != self._active:
            self._active = active
            self.icon.icon = make_icon(active)
        self.icon.title = t("tray_title", running=running, n=len(snapshot))
        self.icon.update_menu()

    def relabel(self) -> None:
        """После смены языка: подсказка и меню на новом языке."""
        self.update(self.snapshot, force=True)

    def notify(self, text: str) -> None:
        try:
            self.icon.notify(text, "Bot Manager")
        except Exception:
            pass

    def stop(self) -> None:
        try:
            self.icon.stop()
        except Exception:
            pass
