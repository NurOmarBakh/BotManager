"""Bot Manager — окно со списком Telegram-ботов: статус, запуск/остановка в один клик, логи."""
from __future__ import annotations

import os
import queue
import re
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Dict, List, Optional

import autostart
import core
import i18n
from core import Bot, Manager
from i18n import t

TG_RECHECK = 300  # как часто перепроверять токены, сек
COLORS = {"running": "#1a7f37", "stopped": "#6b6b6b", "crashed": "#c62828"}
# строка запуска в логе — на любом языке, включая логи старых версий
START_RE = re.compile(r"\[(?:manager|менеджер)\] (?:start|запуск)")


def fmt_uptime(sec: Optional[float]) -> str:
    if sec is None:
        return ""
    sec = int(sec)
    d, sec = divmod(sec, 86400)
    h, sec = divmod(sec, 3600)
    m, s = divmod(sec, 60)
    if d:
        return t("up_d", d=d, h=h)
    if h:
        return t("up_h", h=h, m=m)
    if m:
        return t("up_m", m=m, s=s)
    return t("up_s", s=s)


class App(tk.Tk):
    def __init__(self, start_in_tray: bool = False) -> None:
        super().__init__()
        if start_in_tray:  # автозапуск с Windows: сразу в трей, без мелькания окна
            self.withdraw()
        self.geometry("1120x680")
        self.minsize(900, 460)
        self.mgr = Manager()
        self.tg: Dict[str, dict] = {}          # id -> результат проверки токена
        self.tg_checked: Dict[str, float] = {}
        self.q: "queue.Queue[tuple]" = queue.Queue()
        self._interps: Optional[List[str]] = None
        self._log_shown: tuple = (None, None)
        self._prev_state: Dict[str, str] = {}
        self._hint_shown = False
        self._style()
        self._build()
        self.tray = None
        try:
            import tray
            from PIL import ImageTk
            self._icon_img = ImageTk.PhotoImage(tray.make_icon(True, 64))
            self.iconphoto(True, self._icon_img)
            self.tray = tray.Tray(self)
        except Exception:  # без трея утилита работает как раньше
            self.tray = None
        if start_in_tray:
            if self.tray:
                self._hint_shown = True  # человек сам выбрал автозапуск в трей, подсказка не нужна
            else:
                self.deiconify()  # трея нет — иначе окно было бы не открыть
        self.protocol("WM_DELETE_WINDOW", self.on_window_close)
        self.refresh()
        self.update_log(force=True)
        for b in self.mgr.bots:
            self.check_token_async(b)
        self.after(300, self.autostart_bots)
        self.after(150, self._poll)
        self.after(1000, self._tick)

    # ---------- внешний вид ----------

    def _style(self) -> None:
        s = ttk.Style(self)
        if "vista" in s.theme_names():
            s.theme_use("vista")
        self.option_add("*Font", ("Segoe UI", 10))
        s.configure("Treeview", rowheight=30, font=("Segoe UI", 10))
        s.configure("Treeview.Heading", font=("Segoe UI", 10, "bold"))
        s.configure("Title.TLabel", font=("Segoe UI", 10, "bold"))
        s.configure("Hint.TLabel", foreground="#6b6b6b")
        s.configure("Ok.TLabel", foreground=COLORS["running"])
        s.configure("Bad.TLabel", foreground=COLORS["crashed"])

    def _build(self) -> None:
        self.title(t("app_title"))
        bar = ttk.Frame(self, padding=(10, 10, 10, 4))
        bar.pack(fill="x")
        self.btn: Dict[str, ttk.Button] = {}
        for key, cmd in [
            ("add", self.add_bot),
            ("start", self.start_sel),
            ("stop", self.stop_sel),
            ("restart", self.restart_sel),
            ("edit", self.edit_sel),
            ("remove", self.remove_sel),
        ]:
            b = ttk.Button(bar, text=t("btn_" + key), command=cmd)
            b.pack(side="left", padx=(0, 6))
            self.btn[key] = b
        ttk.Button(bar, text=t("btn_app_settings"), command=self.app_settings).pack(side="right")
        ttk.Button(bar, text=t("stop_all"), command=self.stop_all).pack(side="right", padx=6)
        ttk.Button(bar, text=t("start_all"), command=self.start_all).pack(side="right")

        paned = ttk.PanedWindow(self, orient="vertical")
        paned.pack(fill="both", expand=True, padx=10, pady=4)

        top = ttk.Frame(paned)
        cols = ("status", "tg", "uptime", "pid", "folder")
        self.tree = ttk.Treeview(top, columns=cols, show="tree headings", selectmode="browse")
        self.tree.heading("#0", text=t("col_bot"), anchor="w")
        self.tree.column("#0", width=170, stretch=False)
        for col, title, width, stretch in [("status", t("col_status"), 170, False), ("tg", "Telegram", 230, False),
                                           ("uptime", t("col_uptime"), 90, False), ("pid", "PID", 70, False),
                                           ("folder", t("col_folder"), 250, True)]:
            self.tree.heading(col, text=title, anchor="w")
            self.tree.column(col, width=width, stretch=stretch, anchor="w")
        for tag, color in COLORS.items():
            self.tree.tag_configure(tag, foreground=color)
        sb = ttk.Scrollbar(top, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.empty = ttk.Label(top, style="Hint.TLabel", justify="center", text=t("empty"))
        self.tree.bind("<<TreeviewSelect>>", lambda e: (self.update_buttons(), self.update_log(force=True)))
        self.tree.bind("<Double-1>", lambda e: self.edit_sel() if self.tree.identify_row(e.y) else None)
        self.tree.bind("<Button-3>", self._context_menu)
        paned.add(top, weight=3)

        bottom = ttk.Frame(paned)
        head = ttk.Frame(bottom)
        head.pack(fill="x", pady=(6, 4))
        self.log_title = ttk.Label(head, text=t("log"), style="Title.TLabel")
        self.log_title.pack(side="left")
        ttk.Button(head, text=t("clear"), command=self.clear_log).pack(side="right")
        ttk.Button(head, text=t("open_log"), command=self.open_log).pack(side="right", padx=6)
        body = ttk.Frame(bottom)
        body.pack(fill="both", expand=True)
        self.log = tk.Text(body, wrap="none", font=("Consolas", 9), bg="#1e1e1e", fg="#d4d4d4",
                           relief="flat", padx=8, pady=6, state="disabled", height=10)
        ys = ttk.Scrollbar(body, orient="vertical", command=self.log.yview)
        xs = ttk.Scrollbar(body, orient="horizontal", command=self.log.xview)
        self.log.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        ys.pack(side="right", fill="y")
        xs.pack(side="bottom", fill="x")
        self.log.pack(side="left", fill="both", expand=True)
        paned.add(bottom, weight=2)

        self.statusbar = ttk.Label(self, anchor="w", padding=(12, 3, 12, 6), style="Hint.TLabel")
        self.statusbar.pack(fill="x")

        self.menu = tk.Menu(self, tearoff=False)
        self.menu.add_command(label=t("menu_start"), command=self.start_sel)
        self.menu.add_command(label=t("menu_stop"), command=self.stop_sel)
        self.menu.add_command(label=t("menu_restart"), command=self.restart_sel)
        self.menu.add_separator()
        self.menu.add_command(label=t("menu_check"), command=lambda: self.selected() and self.check_token_async(self.selected()))
        self.menu.add_command(label=t("menu_settings"), command=self.edit_sel)
        self.menu.add_command(label=t("menu_folder"), command=self.open_folder)
        self.menu.add_command(label=t("open_log"), command=self.open_log)
        self.menu.add_separator()
        self.menu.add_command(label=t("menu_remove"), command=self.remove_sel)

    def rebuild(self) -> None:
        """Пересобирает окно — после смены языка. Выбранный бот остаётся выбранным."""
        sel = self.tree.selection()
        for w in self.winfo_children():
            if not isinstance(w, tk.Toplevel):
                w.destroy()
        self._build()
        self._log_shown = (None, None)
        self.refresh()
        if sel and self.tree.exists(sel[0]):
            self.tree.selection_set(sel[0])
        self.update_log(force=True)
        if self.tray:
            self.tray.relabel()

    def app_settings(self) -> None:
        dlg = SettingsDialog(self)
        if not dlg.result:
            return
        language, start_with_windows = dlg.result
        if start_with_windows != autostart.is_enabled():
            try:
                autostart.set_enabled(start_with_windows)
            except OSError as e:
                messagebox.showerror(t("error"), t("autostart_failed", err=e), parent=self)
        if language != i18n.lang():
            i18n.set_lang(language)
            self.rebuild()

    # ---------- обновление ----------

    def _poll(self) -> None:
        """Очередь из фоновых потоков: результаты проверки токена и команды из трея."""
        try:
            while True:
                kind, bot_id, data = self.q.get_nowait()
                if kind == "tg":
                    self.tg[bot_id] = data
                elif kind == "call":
                    fn, args = data
                    try:
                        fn(*args)
                    except Exception as e:
                        messagebox.showerror(t("error"), str(e), parent=self)
        except queue.Empty:
            pass
        if self.winfo_exists():
            self.after(150, self._poll)

    def _tick(self) -> None:
        now = time.time()
        for b in self.mgr.bots:
            if now - self.tg_checked.get(b.id, 0) > TG_RECHECK:
                self.check_token_async(b)
        self.refresh()
        self.update_log()
        self.after(1000, self._tick)

    def refresh(self) -> None:
        existing = set(self.tree.get_children())
        ids = [b.id for b in self.mgr.bots]
        for iid in existing - set(ids):
            self.tree.delete(iid)
        running = 0
        snapshot = []
        for i, b in enumerate(self.mgr.bots):
            st = self.mgr.state(b)
            running += st == "running"
            snapshot.append((b.id, b.name, st == "running"))
            if self._prev_state.get(b.id) == "running" and st == "crashed" and self.tray:
                self.tray.notify(t("crashed_notify", name=b.name))
            self._prev_state[b.id] = st
            vals = (self._status_text(b, st), self._tg_column(b, st),
                    fmt_uptime(self.mgr.uptime(b)) if st == "running" else "", b.pid or "", b.folder)
            if b.id in existing:
                self.tree.item(b.id, text=b.name, values=vals, tags=(st,))
                self.tree.move(b.id, "", i)
            else:
                self.tree.insert("", i, iid=b.id, text=b.name, values=vals, tags=(st,))
        if self.mgr.bots:
            self.empty.place_forget()
        else:
            self.empty.place(relx=0.5, rely=0.5, anchor="center")
        n = len(self.mgr.bots)
        self.statusbar.config(text=t("statusbar", n=n, running=running, path=core.DATA))
        self.update_buttons()
        if self.tray:
            self.tray.update(snapshot)

    def _status_text(self, b: Bot, st: str) -> str:
        if st == "running":
            return t("st_running")
        if st == "stopped":
            return t("st_stopped")
        code = self.mgr.exit_codes.get(b.id)
        if code == 0:
            return t("st_exited")
        return t("st_crashed", code=code) if code is not None else t("st_gone")

    def _tg_column(self, b: Bot, st: str) -> str:
        if st == "running":
            tail = START_RE.split(self.mgr.log_tail(b, 6000))[-1]
            if "Conflict" in tail and "getUpdates" in tail:
                return t("tg_409")
        res = self.tg.get(b.id)
        return self._tg_text(res) if res is not None else ""

    @staticmethod
    def _tg_text(res: dict) -> str:
        if res.get("checking"):
            return t("checking")
        if res.get("ok"):
            return f"✓ @{res['username']}"
        if res.get("missing"):
            return t("tg_missing")
        if res.get("network"):
            return t("tg_network")
        err = res.get("error", "")
        return t("tg_bad") if "Unauthorized" in err or "Not Found" in err else f"✕ {err}"

    def check_token_async(self, bot: Bot) -> None:
        self.tg_checked[bot.id] = time.time()
        token = core.find_token(bot)
        if not token:
            self.tg[bot.id] = {"missing": True}
            return
        self.tg.setdefault(bot.id, {"checking": True})
        threading.Thread(target=lambda: self.q.put(("tg", bot.id, core.check_token(token))), daemon=True).start()

    def update_buttons(self) -> None:
        b = self.selected()
        st = self.mgr.state(b) if b else None
        for key in ("edit", "remove"):
            self.btn[key].state(["!disabled"] if b else ["disabled"])
        self.btn["start"].state(["!disabled"] if b and st != "running" else ["disabled"])
        self.btn["stop"].state(["!disabled"] if st == "running" else ["disabled"])
        self.btn["restart"].state(["!disabled"] if st == "running" else ["disabled"])

    def update_log(self, force: bool = False) -> None:
        b = self.selected()
        if not b:
            if self._log_shown != (None, None) or force:
                self._log_shown = (None, None)
                self._set_log(t("log_pick"))
            return
        try:
            size = b.log_path.stat().st_size
        except OSError:
            size = -1
        if not force and self._log_shown == (b.id, size):
            return
        same_bot = self._log_shown[0] == b.id
        self._log_shown = (b.id, size)
        at_bottom = self.log.yview()[1] > 0.999
        self._set_log(self.mgr.log_tail(b) or t("log_empty"))
        if at_bottom or not same_bot:
            self.log.see("end")

    def _set_log(self, text: str) -> None:
        y = self.log.yview()[0]
        self.log.config(state="normal")
        self.log.delete("1.0", "end")
        self.log.insert("1.0", text)
        self.log.config(state="disabled")
        self.log.yview_moveto(y)

    # ---------- выбор ----------

    def selected(self) -> Optional[Bot]:
        s = self.tree.selection()
        return self.mgr.get(s[0]) if s else None

    def _context_menu(self, e: tk.Event) -> None:
        row = self.tree.identify_row(e.y)
        if row:
            self.tree.selection_set(row)
            self.menu.tk_popup(e.x_root, e.y_root)

    def interps(self) -> List[str]:
        if self._interps is None:
            self._interps = core.find_interpreters()
        return self._interps

    # ---------- действия ----------

    def _busy(self, fn, *args) -> bool:
        self.config(cursor="watch")
        self.update_idletasks()
        try:
            fn(*args)
            return True
        except Exception as e:
            messagebox.showerror(t("failed"), str(e), parent=self)
            return False
        finally:
            self.config(cursor="")
            self.refresh()
            self.update_log(force=True)

    def _start(self, b: Bot) -> bool:
        probs = self.mgr.problems(b)
        if probs:
            if messagebox.askyesno(t("cant_start", name=b.name),
                                   "\n".join(probs) + "\n\n" + t("open_bot_settings"), parent=self):
                self.edit_bot(b)
            return False
        ok = self._busy(self.mgr.start, b)
        if ok:
            self.check_token_async(b)
        return ok

    def start_sel(self) -> None:
        b = self.selected()
        if b:
            self._start(b)

    def stop_sel(self) -> None:
        b = self.selected()
        if b:
            self._busy(self.mgr.stop, b)

    def restart_sel(self) -> None:
        b = self.selected()
        if b:
            self._busy(self.mgr.restart, b)

    def autostart_bots(self) -> None:
        """При открытии менеджера запускает ботов с галочкой «Запускать вместе с менеджером».
        Уже работающих (оставленных в фоне) не трогает. Ошибки не всплывают окнами по одной:
        менеджер мог стартовать вместе с Windows в трей, поэтому одно общее уведомление."""
        failed = []
        for b in self.mgr.bots:
            if not b.autostart or self.mgr.state(b) == "running":
                continue
            try:
                self.mgr.start(b)
                self.check_token_async(b)
            except Exception as e:
                failed.append(b.name)
                self.mgr.log_note(b, t("l_autostart_failed", err=str(e).replace("\n", "; ")))
        self.refresh()
        self.update_log(force=True)
        if failed:
            text = t("autostart_bots_failed", names=", ".join(failed))
            if self.tray and self.state() == "withdrawn":
                self.tray.notify(text)
            else:
                messagebox.showwarning(t("app_title"), text, parent=self)

    def start_all(self) -> None:
        for b in self.mgr.bots:
            if self.mgr.state(b) != "running" and not self.mgr.problems(b):
                self._busy(self.mgr.start, b)

    def stop_all(self) -> None:
        for b in self.mgr.bots:
            if self.mgr.state(b) == "running":
                self._busy(self.mgr.stop, b)

    def add_bot(self) -> None:
        folder = filedialog.askdirectory(parent=self, title=t("bot_folder"))
        if not folder:
            return
        folder = str(Path(folder))
        dup = next((b for b in self.mgr.bots if os.path.normcase(b.folder) == os.path.normcase(folder)), None)
        if dup and not messagebox.askyesno(t("dup_title"), t("dup_text", name=dup.name), parent=self):
            return
        self.config(cursor="watch")
        self.update_idletasks()
        try:
            draft = core.detect(folder)
        finally:
            self.config(cursor="")
        dlg = BotDialog(self, draft, new=True)
        if dlg.result:
            self.mgr.add(dlg.result)
            self.refresh()
            self.tree.selection_set(dlg.result.id)
            self.check_token_async(dlg.result)

    def edit_sel(self) -> None:
        b = self.selected()
        if b:
            self.edit_bot(b)

    def edit_bot(self, b: Bot) -> None:
        dlg = BotDialog(self, b, new=False)
        if dlg.result:
            self.mgr.save()
            self.check_token_async(b)
            self.refresh()
            if self.mgr.state(b) == "running" and dlg.changed_runtime:
                if messagebox.askyesno(t("restart_q"), t("restart_text"), parent=self):
                    self._busy(self.mgr.restart, b)

    def remove_sel(self) -> None:
        b = self.selected()
        if not b:
            return
        extra = t("remove_running") if self.mgr.state(b) == "running" else ""
        if messagebox.askyesno(t("remove_title"), t("remove_text", name=b.name, extra=extra), parent=self):
            self._busy(self.mgr.remove, b)

    def open_folder(self) -> None:
        b = self.selected()
        if b and Path(b.folder).is_dir():
            os.startfile(b.folder)

    def open_log(self) -> None:
        b = self.selected()
        if b and b.log_path.exists():
            os.startfile(b.log_path)

    def clear_log(self) -> None:
        b = self.selected()
        if b and b.log_path.exists():
            try:
                open(b.log_path, "w").close()
            except OSError as e:
                messagebox.showerror(t("failed"), str(e), parent=self)
            self.update_log(force=True)

    def on_close(self) -> None:
        running = [b for b in self.mgr.bots if self.mgr.state(b) == "running"]
        if running:
            r = messagebox.askyesnocancel(t("exit"), t("exit_text", n=len(running)), parent=self)
            if r is None:
                return
            if r:
                self.config(cursor="watch")
                for b in running:
                    self.mgr.stop(b)
        if self.tray:
            self.tray.stop()
        self.destroy()

    # ---------- трей ----------

    def on_window_close(self) -> None:
        """Крестик: с треем — свернуть туда, без трея — обычный выход."""
        if not self.tray:
            self.on_close()
            return
        self.withdraw()
        if not self._hint_shown:
            self._hint_shown = True
            self.tray.notify(t("to_tray"))

    def show_window(self) -> None:
        self.deiconify()
        self.state("normal")
        self.lift()
        self.attributes("-topmost", True)
        self.after(200, lambda: self.attributes("-topmost", False))
        self.focus_force()

    def quit_app(self) -> None:
        self.show_window()
        self.on_close()

    def toggle_bot(self, bot_id: str) -> None:
        b = self.mgr.get(bot_id)
        if not b:
            return
        if self.mgr.state(b) == "running":
            self._busy(self.mgr.stop, b)
        else:
            if self.mgr.problems(b):
                self.show_window()
            self._start(b)


def _center(dlg: tk.Toplevel, app: tk.Tk) -> None:
    dlg.update_idletasks()
    x = app.winfo_rootx() + (app.winfo_width() - dlg.winfo_width()) // 2
    y = app.winfo_rooty() + 60
    dlg.geometry(f"+{max(x, 0)}+{max(y, 0)}")


class SettingsDialog(tk.Toplevel):
    """Параметры приложения: язык и автозапуск. result — (код языка, автозапуск) или None, если отменили."""

    def __init__(self, app: App) -> None:
        super().__init__(app)
        self.result: Optional[tuple] = None
        self.title(t("settings_title"))
        self.transient(app)
        self.resizable(False, False)

        f = ttk.Frame(self, padding=14)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text=t("language")).grid(row=0, column=0, sticky="w", padx=(0, 10))
        self._codes = list(i18n.LANGUAGES)
        self.cb = ttk.Combobox(f, state="readonly", width=18, values=[i18n.LANGUAGES[c] for c in self._codes])
        self.cb.current(self._codes.index(i18n.lang()))
        self.cb.grid(row=0, column=1, sticky="ew")

        self.v_autostart = tk.BooleanVar(value=autostart.is_enabled())
        ttk.Checkbutton(f, text=t("autostart"), variable=self.v_autostart).grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(14, 0))
        ttk.Label(f, text=t("autostart_hint"), style="Hint.TLabel", wraplength=340, justify="left").grid(
            row=2, column=0, columnspan=2, sticky="w", pady=(4, 0))

        btns = ttk.Frame(f)
        btns.grid(row=3, column=0, columnspan=2, sticky="e", pady=(16, 0))
        ttk.Button(btns, text=t("cancel"), command=self.destroy).pack(side="right")
        ttk.Button(btns, text=t("save"), command=self.ok).pack(side="right", padx=6)

        self.bind("<Escape>", lambda e: self.destroy())
        self.bind("<Return>", lambda e: self.ok())
        _center(self, app)
        self.grab_set()
        self.wait_window()

    def ok(self) -> None:
        self.result = (self._codes[self.cb.current()], self.v_autostart.get())
        self.destroy()


class BotDialog(tk.Toplevel):
    """Добавление или настройка бота. result — бот или None, если отменили."""

    def __init__(self, app: App, bot: Bot, new: bool) -> None:
        super().__init__(app)
        self.app, self.bot, self.new = app, bot, new
        self.result: Optional[Bot] = None
        self.changed_runtime = False
        self.title(t("new_bot") if new else t("bot_settings", name=bot.name))
        self.transient(app)
        self.resizable(True, False)
        self.minsize(640, 0)

        f = ttk.Frame(self, padding=14)
        f.pack(fill="both", expand=True)
        f.columnconfigure(1, weight=1)
        self.v_name = tk.StringVar(value=bot.name)
        self.v_folder = tk.StringVar(value=bot.folder)
        self.v_entry = tk.StringVar(value=bot.entry)
        self.v_python = tk.StringVar(value=bot.python)

        def row(r: int, label: str) -> None:
            ttk.Label(f, text=label).grid(row=r, column=0, sticky="nw", pady=4, padx=(0, 10))

        row(0, t("f_name"))
        ttk.Entry(f, textvariable=self.v_name).grid(row=0, column=1, columnspan=2, sticky="ew")
        row(1, t("f_folder"))
        ttk.Entry(f, textvariable=self.v_folder).grid(row=1, column=1, sticky="ew")
        ttk.Button(f, text=t("browse"), command=self.pick_folder).grid(row=1, column=2, padx=(6, 0))
        row(2, t("f_entry"))
        self.cb_entry = ttk.Combobox(f, textvariable=self.v_entry)
        self.cb_entry.grid(row=2, column=1, columnspan=2, sticky="ew")
        row(3, "Python")
        self.cb_python = ttk.Combobox(f, textvariable=self.v_python)
        self.cb_python.grid(row=3, column=1, sticky="ew")
        ttk.Button(f, text=t("browse"), command=self.pick_python).grid(row=3, column=2, padx=(6, 0))

        lib = ttk.Frame(f)
        lib.grid(row=4, column=1, columnspan=2, sticky="ew", pady=(2, 6))
        self.lbl_lib = ttk.Label(lib, text="")
        self.lbl_lib.pack(side="left")
        self.btn_install = ttk.Button(lib, text=t("install_deps"), command=self.install)
        self.btn_fix = ttk.Button(lib, text=t("fix"))

        row(5, t("f_env"))
        self.txt_env = tk.Text(f, height=5, font=("Consolas", 10), relief="solid", borderwidth=1)
        self.txt_env.grid(row=5, column=1, columnspan=2, sticky="ew")
        self.txt_env.insert("1.0", "\n".join(f"{k}={v}" for k, v in bot.env.items()))
        ttk.Label(f, style="Hint.TLabel", wraplength=560, justify="left",
                  text=t("env_hint")).grid(row=6, column=1, columnspan=2, sticky="w", pady=(4, 0))

        tok = ttk.Frame(f)
        tok.grid(row=7, column=1, columnspan=2, sticky="ew", pady=(8, 0))
        ttk.Button(tok, text=t("check_token"), command=self.test_token).pack(side="left")
        self.lbl_token = ttk.Label(tok, text="")
        self.lbl_token.pack(side="left", padx=10)

        self.v_autostart = tk.BooleanVar(value=bot.autostart)
        ttk.Checkbutton(f, text=t("bot_autostart"), variable=self.v_autostart).grid(
            row=8, column=1, columnspan=2, sticky="w", pady=(12, 0))
        ttk.Label(f, style="Hint.TLabel", wraplength=560, justify="left",
                  text=t("bot_autostart_hint")).grid(row=9, column=1, columnspan=2, sticky="w", pady=(2, 0))

        btns = ttk.Frame(f)
        btns.grid(row=10, column=0, columnspan=3, sticky="e", pady=(16, 0))
        ttk.Button(btns, text=t("cancel"), command=self.destroy).pack(side="right")
        ttk.Button(btns, text=t("add") if new else t("save"), command=self.ok).pack(side="right", padx=6)

        self.refresh_choices()
        self.v_python.trace_add("write", lambda *a: self.after_idle(self.check_lib))
        self.bind("<Escape>", lambda e: self.destroy())
        self.check_lib()

        _center(self, app)
        self.grab_set()
        self.wait_window()

    def refresh_choices(self) -> None:
        folder = Path(self.v_folder.get())
        self.cb_entry["values"] = core.entry_choices(folder)
        choices = []
        v = core.venv_python(folder)
        if v:
            choices.append(v)
        choices += [p for p in self.app.interps() if p not in choices]
        self.cb_python["values"] = choices

    def pick_folder(self) -> None:
        d = filedialog.askdirectory(parent=self, initialdir=self.v_folder.get() or None)
        if d:
            self.apply_folder(Path(d))

    def apply_folder(self, d: Path) -> None:
        """Ставит папку проекта, файл запуска и venv проекта (если он есть)."""
        root, entry = core.resolve_folder(d)
        self.v_folder.set(str(root))
        f = core.entry_file(root, self.v_entry.get())
        if root != d or not f or not f.is_file():
            self.v_entry.set(entry)
        v = core.venv_python(root)
        if v:
            self.v_python.set(v)
        self.refresh_choices()
        self.check_lib()

    def pick_python(self) -> None:
        p = filedialog.askopenfilename(parent=self, title="python.exe",
                                       filetypes=[("Python", "python*.exe"), (t("all_files"), "*.*")])
        if p:
            self.v_python.set(str(Path(p)))

    def _offer(self, text: str, style: str, button: str, command) -> None:
        self.lbl_lib.config(text=text, style=style)
        self.btn_fix.config(text=button, command=command)
        self.btn_fix.pack(side="left", padx=10)

    def check_lib(self) -> None:
        self.btn_install.pack_forget()
        self.btn_fix.pack_forget()
        folder, py = Path(self.v_folder.get()), self.v_python.get().strip()
        root, _ = core.resolve_folder(folder)
        if root != folder:
            self._offer(t("pkg_inside", root=root.name), "Bad.TLabel",
                        t("fix"), lambda: self.apply_folder(folder))
            return
        mod = core.detect_library(folder, self.v_entry.get())
        if not py or not Path(py).is_file():
            self.lbl_lib.config(text=t("pick_python"), style="Bad.TLabel")
            return
        if not mod:
            self.lbl_lib.config(text=t("lib_unknown"), style="Hint.TLabel")
            return
        pkg = core.LIBS[mod]
        if core.has_module(py, mod):
            self.lbl_lib.config(text=t("lib_ok", pkg=pkg), style="Ok.TLabel")
        else:
            self.lbl_lib.config(text=t("lib_missing", pkg=pkg), style="Bad.TLabel")
            # может, она есть в другом Python (venv проекта или другая версия) — предложим переключиться
            other = next((p for p in self.cb_python["values"]
                          if os.path.normcase(p) != os.path.normcase(py) and core.has_module(p, mod)), None)
            if other:
                short = t("project_venv") if core.venv_python(folder) == other else Path(other).parent.name
                self._offer(t("lib_elsewhere", pkg=pkg, where=short), "Bad.TLabel",
                            t("switch_to", where=short), lambda: self.v_python.set(other))
            elif (folder / "requirements.txt").exists():
                self.btn_install.config(text=t("install_deps"), command=self.install)
                self.btn_install.pack(side="left", padx=10)

    def install(self) -> None:
        tmp = Bot(name="", folder=self.v_folder.get(), python=self.v_python.get().strip())
        core.install_requirements(tmp)
        self.lbl_lib.config(text=t("installing"), style="Hint.TLabel")
        self.btn_install.config(text=t("check"), command=self.check_lib)

    def parse_env(self) -> Optional[Dict[str, str]]:
        env: Dict[str, str] = {}
        for n, line in enumerate(self.txt_env.get("1.0", "end").splitlines(), 1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" not in line:
                messagebox.showerror(t("f_env"), t("env_line", n=n), parent=self)
                return None
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip()
        return env

    def test_token(self) -> None:
        env = self.parse_env()
        if env is None:
            return
        tmp = Bot(name="", folder=self.v_folder.get(), env=env)
        token = core.find_token(tmp)
        if not token:
            self.lbl_token.config(text=t("no_token"), style="Bad.TLabel")
            return
        self.lbl_token.config(text=t("checking"), style="Hint.TLabel")
        self.update_idletasks()
        res = core.check_token(token)
        ok = res.get("ok")
        self.lbl_token.config(text=App._tg_text(res), style="Ok.TLabel" if ok else "Bad.TLabel")

    def ok(self) -> None:
        env = self.parse_env()
        if env is None:
            return
        name, folder = self.v_name.get().strip(), self.v_folder.get().strip()
        entry, py = self.v_entry.get().strip(), self.v_python.get().strip()
        if not name:
            messagebox.showerror(t("f_name"), t("enter_name"), parent=self)
            return
        if not Path(folder).is_dir():
            messagebox.showerror(t("f_folder"), t("no_folder"), parent=self)
            return
        b = self.bot
        self.changed_runtime = (b.folder, b.entry, b.python, b.env) != (folder, entry, py, env)
        b.name, b.folder, b.entry, b.python, b.env = name, folder, entry, py, env
        b.autostart = self.v_autostart.get()
        self.result = b
        self.destroy()


def already_running() -> bool:
    """Именованный мьютекс Windows: второй экземпляр менеджера не нужен — он бы не знал о ботах первого."""
    try:
        import ctypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        main._mutex = k.CreateMutexW(None, False, "Local\\BotManager.single-instance")  # держим, пока жив процесс
        return ctypes.get_last_error() == 183  # ERROR_ALREADY_EXISTS
    except Exception:
        return False


def main() -> None:
    try:  # чёткий шрифт на мониторах с масштабированием
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    if already_running():
        root = tk.Tk()
        root.withdraw()
        messagebox.showinfo("Bot Manager", t("already_running"))
        root.destroy()
        return
    autostart.refresh()
    App(start_in_tray=autostart.TRAY_ARG in sys.argv[1:]).mainloop()


if __name__ == "__main__":
    main()
