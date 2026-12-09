"""Ядро менеджера: список ботов, запуск/остановка процессов, автоопределение, проверка токена."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

import psutil

import i18n
from i18n import t

NO_WINDOW = 0x08000000          # CREATE_NO_WINDOW
NEW_GROUP = 0x00000200          # CREATE_NEW_PROCESS_GROUP
NEW_CONSOLE = 0x00000010        # CREATE_NEW_CONSOLE

ENTRY_CANDIDATES = ("bot.py", "main.py", "app.py", "run.py", "__main__.py")
# модуль для import -> как он называется в requirements.txt
LIBS = {"telegram": "python-telegram-bot", "aiogram": "aiogram", "telebot": "pytelegrambotapi"}
TOKEN_RE = re.compile(r"^\d{5,}:[\w-]{30,}$")


def app_dir() -> Path:
    """Папка, где лежат bots.json и logs/: рядом с exe или рядом со скриптом."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


DATA = app_dir()
CONFIG = DATA / "bots.json"
LOGS = DATA / "logs"
SETTINGS = DATA / "settings.json"
i18n.load(SETTINGS)


@dataclass
class Bot:
    name: str
    folder: str
    entry: str = "bot.py"
    python: str = ""
    env: Dict[str, str] = field(default_factory=dict)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    pid: Optional[int] = None
    started: Optional[float] = None   # create_time процесса: защищает от чужого процесса с тем же PID
    autostart: bool = False           # запускать при открытии менеджера

    @property
    def log_path(self) -> Path:
        safe = re.sub(r"[^\w.-]+", "_", self.name).strip("_") or "bot"
        return LOGS / f"{safe}-{self.id}.log"

    @property
    def library(self) -> Optional[str]:
        return detect_library(Path(self.folder), self.entry)


# ---------- автоопределение ----------

def _read(path: Path, limit: int = 2_000_000) -> str:
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read(limit)
    except OSError:
        return ""


def py_files(folder: Path) -> List[str]:
    try:
        return sorted(p.name for p in folder.iterdir() if p.suffix == ".py")
    except OSError:
        return []


SKIP_DIRS = {"venv", ".venv", "env", "__pycache__", "site-packages", "node_modules", "tests", "build", "dist"}
POLLING_RE = re.compile(r"run_polling|start_polling|infinity_polling|\.polling\(|asyncio\.run\(")


def is_module_entry(entry: str) -> bool:
    """Файл запуска вида «-m bot.main» — запуск модуля из папки проекта."""
    return entry.strip().startswith("-m ")


def entry_args(entry: str) -> List[str]:
    return ["-m", entry.strip()[3:].strip()] if is_module_entry(entry) else [entry]


def entry_file(folder: Path, entry: str) -> Optional[Path]:
    """Путь к .py, который реально запустится (для «-m pkg» это pkg/__main__.py)."""
    if not entry:
        return None
    if not is_module_entry(entry):
        return folder / entry
    base = folder.joinpath(*entry.strip()[3:].strip().split("."))
    for p in (base.with_suffix(".py"), base / "__main__.py"):
        if p.is_file():
            return p
    return None


def packages(folder: Path) -> List[str]:
    try:
        return sorted(d.name for d in folder.iterdir()
                      if d.is_dir() and (d / "__init__.py").is_file() and d.name not in SKIP_DIRS)
    except OSError:
        return []


def module_entries(folder: Path, pkg: str) -> List[str]:
    """Варианты запуска пакета: -m pkg (если есть __main__.py), -m pkg.main и т.п."""
    d = folder / pkg
    out = [f"-m {pkg}"] if (d / "__main__.py").is_file() else []
    out += [f"-m {pkg}.{Path(n).stem}" for n in ENTRY_CANDIDATES if n != "__main__.py" and (d / n).is_file()]
    return out


def entry_choices(folder: Path) -> List[str]:
    out = py_files(folder)
    for pkg in packages(folder):
        out += module_entries(folder, pkg)
    return out


def guess_entry(folder: Path) -> str:
    files = py_files(folder)
    for name in ENTRY_CANDIDATES:
        if name in files:
            return name
    for pkg in packages(folder):  # проект, где бот — пакет: event-bot/bot/main.py → -m bot.main
        mods = module_entries(folder, pkg)
        if mods:
            return mods[0]
    for name in files:  # любой файл, где запускается бот
        if POLLING_RE.search(_read(folder / name)):
            return name
    return files[0] if files else ""


def resolve_folder(folder: Path) -> tuple:
    """Если выбрали пакет внутри проекта (в нём __init__.py), запускать надо из папки проекта.

    Возвращает (папка проекта, файл запуска)."""
    if (folder / "__init__.py").is_file() and folder.parent != folder:
        mods = module_entries(folder.parent, folder.name)
        if mods:
            return folder.parent, mods[0]
    return folder, guess_entry(folder)


def project_sources(folder: Path, limit: int = 300) -> List[Path]:
    """.py-файлы проекта без venv, тестов и т.п."""
    out: List[Path] = []
    stack = [folder]
    while stack and len(out) < limit:
        d = stack.pop()
        try:
            items = list(d.iterdir())
        except OSError:
            continue
        for p in items:
            if p.is_dir():
                if p.name not in SKIP_DIRS and not p.name.startswith("."):
                    stack.append(p)
            elif p.suffix == ".py":
                out.append(p)
    return out


def detect_library(folder: Path, entry: str = "") -> Optional[str]:
    text = _read(folder / "requirements.txt").lower() + _read(folder / "pyproject.toml").lower()
    for mod, pkg in LIBS.items():
        if pkg in text:
            return mod
    f = entry_file(folder, entry)
    src = _read(f) if f else ""
    for mod in LIBS:
        if re.search(rf"^\s*(from|import)\s+{mod}\b", src, re.M):
            return mod
    return None


def token_env_names(folder: Path, entry: str = "") -> List[str]:
    """Имена переменных с токеном, которые бот читает из окружения (ищем по всем файлам проекта)."""
    pat = re.compile(r"""(?:environ\.get|getenv|environ\[)\(?\s*['"]([A-Za-z0-9_]*TOKEN[A-Za-z0-9_]*)['"]""")
    names: List[str] = []
    for p in project_sources(folder):
        names += pat.findall(_read(p))
    return list(dict.fromkeys(names))


def read_dotenv(folder: Path) -> Dict[str, str]:
    out = {}
    for line in _read(folder / ".env").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        out[k.strip().removeprefix("export ").strip()] = v.strip().strip('"').strip("'")
    return out


def venv_python(folder: Path) -> Optional[str]:
    """venv в папке бота или в папке на уровень-два выше (общий venv проекта)."""
    for base in [folder, *list(folder.parents)[:2]]:
        for d in ("venv", ".venv", "env"):
            p = base / d / "Scripts" / "python.exe"
            if p.exists():
                return str(p)
    return None


def find_interpreters() -> List[str]:
    found: List[str] = []
    try:
        out = subprocess.run(["py", "-0p"], capture_output=True, text=True, timeout=5,
                             creationflags=NO_WINDOW).stdout
        for line in out.splitlines():
            m = re.search(r"([A-Za-z]:\\.*?python\.exe)\s*$", line.strip())
            if m:
                found.append(m.group(1))
    except (OSError, subprocess.SubprocessError):
        pass
    w = shutil.which("python")
    if w and "WindowsApps" not in w:  # заглушка Microsoft Store не годится
        found.append(w)
    seen, result = set(), []
    for p in found:
        key = os.path.normcase(os.path.abspath(p))
        if key not in seen and os.path.exists(p):
            seen.add(key)
            result.append(p)
    return result


def has_module(python: str, module: str) -> bool:
    try:
        r = subprocess.run([python, "-c", f"import importlib.util,sys;sys.exit(0 if importlib.util.find_spec('{module}') else 1)"],
                           capture_output=True, timeout=10, creationflags=NO_WINDOW)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def guess_python(folder: Path, module: Optional[str]) -> str:
    v = venv_python(folder)
    if v:
        return v
    interps = find_interpreters()
    if module:
        for p in interps:
            if has_module(p, module):
                return p
    return interps[0] if interps else ""


def detect(folder: str) -> Bot:
    """Черновик бота по папке: имя, файл запуска, Python, переменные с токеном."""
    f, entry = resolve_folder(Path(folder))
    bot = Bot(name=f.name, folder=str(f), entry=entry)
    bot.python = guess_python(f, detect_library(f, entry))
    dotenv = read_dotenv(f)
    for name in token_env_names(f, entry):
        if name not in dotenv:
            bot.env[name] = ""
    return bot


# ---------- Telegram ----------

def find_token(bot: Bot) -> Optional[str]:
    env = {**read_dotenv(Path(bot.folder)), **bot.env}
    keys = sorted(env, key=lambda k: "TOKEN" not in k.upper())
    for k in keys:
        if TOKEN_RE.match(env[k].strip()):
            return env[k].strip()
    return None


def check_token(token: str) -> dict:
    """getMe: {'ok': True, 'username': ...} или {'ok': False, 'error': ...}."""
    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/getMe", timeout=10) as r:
            data = json.loads(r.read().decode())
        return {"ok": True, "username": data["result"].get("username", "?")}
    except urllib.error.HTTPError as e:
        try:
            desc = json.loads(e.read().decode()).get("description", str(e.code))
        except Exception:
            desc = str(e.code)
        return {"ok": False, "error": desc}
    except Exception as e:  # нет сети и т.п.
        return {"ok": False, "error": t("no_network", err=type(e).__name__), "network": True}


# ---------- менеджер ----------

class Manager:
    def __init__(self) -> None:
        self.bots: List[Bot] = []
        self._popen: Dict[str, subprocess.Popen] = {}
        self.exit_codes: Dict[str, Optional[int]] = {}   # боты, которые завершились сами
        self.load()

    # хранение
    def load(self) -> None:
        try:
            raw = json.loads(CONFIG.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            raw = []
        known = Bot.__dataclass_fields__
        self.bots = [Bot(**{k: v for k, v in b.items() if k in known}) for b in raw]

    def save(self) -> None:
        tmp = CONFIG.with_suffix(".tmp")
        tmp.write_text(json.dumps([asdict(b) for b in self.bots], ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, CONFIG)

    def get(self, bot_id: str) -> Optional[Bot]:
        return next((b for b in self.bots if b.id == bot_id), None)

    def add(self, bot: Bot) -> None:
        self.bots.append(bot)
        self.save()

    def remove(self, bot: Bot) -> None:
        self.stop(bot)
        self.bots.remove(bot)
        self.save()

    # процессы
    def process(self, bot: Bot) -> Optional[psutil.Process]:
        if not bot.pid:
            return None
        try:
            p = psutil.Process(bot.pid)
            if bot.started and abs(p.create_time() - bot.started) > 1:
                return None
            if p.status() == psutil.STATUS_ZOMBIE:
                return None
            return p
        except psutil.Error:
            return None

    def state(self, bot: Bot) -> str:
        """running / stopped / crashed. Замечает, что процесс завершился сам."""
        if self.process(bot):
            return "running"
        if bot.pid:  # был запущен, а процесса больше нет
            popen = self._popen.pop(bot.id, None)
            code = popen.poll() if popen else None
            self.exit_codes[bot.id] = code
            bot.pid = bot.started = None
            self.save()
            self._log_line(bot, t("l_exited", code=code if code is not None else "?"))
        return "crashed" if bot.id in self.exit_codes else "stopped"

    def problems(self, bot: Bot) -> List[str]:
        out = []
        folder = Path(bot.folder)
        if not folder.is_dir():
            out.append(t("p_folder", path=bot.folder))
        else:
            f = entry_file(folder, bot.entry)
            if not f or not f.is_file():
                out.append(t("p_entry", entry=bot.entry or t("p_entry_none")))
            if resolve_folder(folder)[0] != folder:
                out.append(t("p_package"))
        if not bot.python or not Path(bot.python).is_file():
            out.append(t("p_python"))
        dotenv = read_dotenv(folder)
        empty = [k for k, v in bot.env.items() if not v.strip() and not dotenv.get(k)]
        if empty:
            out.append(t("p_empty", names=", ".join(empty)))
        return out

    def start(self, bot: Bot) -> None:
        if self.process(bot):
            return
        probs = self.problems(bot)
        if probs:
            raise RuntimeError("\n".join(probs))
        env = {k: v for k, v in os.environ.items()
               if not k.startswith(("_PYI", "_MEI")) and k not in ("TCL_LIBRARY", "TK_LIBRARY")}
        env.update(read_dotenv(Path(bot.folder)))
        env.update({k: v for k, v in bot.env.items() if v.strip()})  # пустое поле не затирает .env
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        LOGS.mkdir(parents=True, exist_ok=True)
        self._log_line(bot, t("l_start", cmd=f"{bot.python} {bot.entry}"))
        with open(bot.log_path, "ab") as log:
            p = subprocess.Popen([bot.python, "-u", *entry_args(bot.entry)], cwd=bot.folder, env=env,
                                 stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                 creationflags=NO_WINDOW | NEW_GROUP)
        self._popen[bot.id] = p
        self.exit_codes.pop(bot.id, None)
        bot.pid = p.pid
        try:
            bot.started = psutil.Process(p.pid).create_time()
        except psutil.Error:
            bot.started = None
        self.save()

    def stop(self, bot: Bot) -> None:
        p = self.process(bot)
        if p:
            try:
                procs = p.children(recursive=True) + [p]
            except psutil.Error:
                procs = [p]
            for x in procs:
                try:
                    x.terminate()
                except psutil.Error:
                    pass
            _, alive = psutil.wait_procs(procs, timeout=5)
            for x in alive:
                try:
                    x.kill()
                except psutil.Error:
                    pass
            self._log_line(bot, t("l_stopped"))
        popen = self._popen.pop(bot.id, None)
        if popen:
            try:
                popen.wait(timeout=2)
            except subprocess.TimeoutExpired:
                pass
        self.exit_codes.pop(bot.id, None)
        bot.pid = bot.started = None
        self.save()

    def restart(self, bot: Bot) -> None:
        self.stop(bot)
        self.start(bot)

    def uptime(self, bot: Bot) -> Optional[float]:
        return time.time() - bot.started if bot.started and bot.pid else None

    def log_tail(self, bot: Bot, nbytes: int = 64_000) -> str:
        try:
            with open(bot.log_path, "rb") as f:
                f.seek(0, os.SEEK_END)
                size = f.tell()
                f.seek(max(0, size - nbytes))
                data = f.read()
        except FileNotFoundError:
            return ""
        text = data.decode("utf-8", errors="replace")
        if size > nbytes:
            text = text.split("\n", 1)[-1]
        return text

    def log_note(self, bot: Bot, msg: str) -> None:
        """Служебная строка менеджера в логе бота."""
        self._log_line(bot, msg)

    def _log_line(self, bot: Bot, msg: str) -> None:
        LOGS.mkdir(parents=True, exist_ok=True)
        with open(bot.log_path, "a", encoding="utf-8") as f:
            f.write(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S')} [manager] {msg} ===\n")


def install_requirements(bot: Bot) -> None:
    """pip install -r requirements.txt в отдельном окне консоли, чтобы было видно ход."""
    # cmd /c "..." снимает только внешние кавычки, поэтому строка, а не список
    cmd = f'cmd /c ""{bot.python}" -m pip install -r requirements.txt & echo. & pause"'
    subprocess.Popen(cmd, cwd=bot.folder, creationflags=NEW_CONSOLE)
