"""Interface language: English by default, Russian can be chosen in Settings (saved in settings.json)."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Dict, Optional

LANGUAGES = {"en": "English", "ru": "Русский"}
DEFAULT = "en"

_lang = DEFAULT
_settings_path: Optional[Path] = None

# key -> (English, Russian)
STRINGS: Dict[str, tuple] = {
    # main window
    "app_title": ("Bot Manager", "Bot Manager"),
    "btn_add": ("＋ Add bot", "＋ Добавить бота"),
    "btn_start": ("▶ Start", "▶ Запустить"),
    "btn_stop": ("■ Stop", "■ Остановить"),
    "btn_restart": ("⟳ Restart", "⟳ Перезапустить"),
    "btn_edit": ("✎ Bot settings", "✎ Настройки"),
    "btn_remove": ("Remove", "Удалить"),
    "btn_app_settings": ("⚙ Settings", "⚙ Параметры"),
    "start_all": ("Start all", "Запустить все"),
    "stop_all": ("Stop all", "Остановить все"),
    "col_bot": ("Bot", "Бот"),
    "col_status": ("Status", "Статус"),
    "col_uptime": ("Uptime", "Работает"),
    "col_folder": ("Folder", "Папка"),
    "empty": ("No bots yet.\nClick “＋ Add bot” and choose the folder your bot is in.",
              "Ботов пока нет.\nНажмите «＋ Добавить бота» и выберите папку, где лежит бот."),
    "log": ("Log", "Лог"),
    "log_pick": ("Select a bot to see its log", "Выберите бота, чтобы увидеть лог"),
    "log_empty": ("(empty, the bot hasn't been started yet)", "(пусто, бот ещё не запускался)"),
    "clear": ("Clear", "Очистить"),
    "open_log": ("Open log file", "Открыть файл лога"),
    "menu_start": ("Start", "Запустить"),
    "menu_stop": ("Stop", "Остановить"),
    "menu_restart": ("Restart", "Перезапустить"),
    "menu_check": ("Check token", "Проверить токен"),
    "menu_settings": ("Settings…", "Настройки…"),
    "menu_folder": ("Open folder", "Открыть папку"),
    "menu_remove": ("Remove from list", "Удалить из списка"),
    "statusbar": ("Bots: {n}   Running: {running}   ·   Settings and logs: {path}",
                  "Ботов: {n}   Запущено: {running}   ·   Настройки и логи: {path}"),
    "crashed_notify": ("“{name}” stopped on its own. See the log for details.",
                       "«{name}» остановился сам. Подробности в логе."),
    # status / Telegram columns
    "st_running": ("● Running", "● Работает"),
    "st_stopped": ("○ Stopped", "○ Остановлен"),
    "st_exited": ("○ Exited", "○ Завершился сам"),
    "st_crashed": ("✕ Crashed (code {code})", "✕ Упал (код {code})"),
    "st_gone": ("✕ Process gone", "✕ Процесс пропал"),
    "tg_409": ("⚠ 409: bot is running somewhere else", "⚠ 409: бот запущен ещё где-то"),
    "tg_missing": ("no token", "токен не указан"),
    "tg_network": ("? no connection to Telegram", "? нет связи с Telegram"),
    "tg_bad": ("✕ invalid token", "✕ неверный токен"),
    "checking": ("checking…", "проверка…"),
    # uptime
    "up_d": ("{d}d {h}h", "{d}д {h}ч"),
    "up_h": ("{h}h {m}m", "{h}ч {m}м"),
    "up_m": ("{m}m {s}s", "{m}м {s}с"),
    "up_s": ("{s}s", "{s}с"),
    # dialogs
    "error": ("Error", "Ошибка"),
    "failed": ("Something went wrong", "Не получилось"),
    "cant_start": ("Can't start “{name}”", "Нельзя запустить «{name}»"),
    "open_bot_settings": ("Open the bot's settings?", "Открыть настройки бота?"),
    "bot_folder": ("Bot folder", "Папка с ботом"),
    "dup_title": ("Already added", "Уже есть"),
    "dup_text": ("This folder is already added as “{name}”.\nAdd it again?",
                 "Эта папка уже добавлена как «{name}».\nДобавить ещё раз?"),
    "restart_q": ("Restart?", "Перезапустить?"),
    "restart_text": ("The bot is running. Restart it to apply the changes?",
                     "Бот запущен. Перезапустить, чтобы применить изменения?"),
    "remove_title": ("Remove from list", "Удалить из списка"),
    "remove_running": ("\nIt is running now and will be stopped.", "\nОн сейчас запущен и будет остановлен."),
    "remove_text": ("Remove “{name}” from the manager?{extra}\n\nThe bot's files are not deleted.",
                    "Убрать «{name}» из менеджера?{extra}\n\nФайлы бота не удаляются."),
    "exit": ("Exit", "Выход"),
    "exit_text": ("Bots running now: {n}.\n\n"
                  "Yes: stop them and exit.\n"
                  "No: exit and leave the bots running in the background (the manager will see them next time).",
                  "Сейчас работает ботов: {n}.\n\n"
                  "Да: остановить их и выйти.\n"
                  "Нет: выйти, а боты пусть работают в фоне (при следующем открытии менеджер их увидит)."),
    "to_tray": ("Minimized to the tray, the bots keep running. Exit from the icon's menu.",
                "Свернул в трей, боты работают дальше. Выйти можно через меню иконки."),
    "already_running": ("Bot Manager is already running. Its icon is in the tray next to the clock.",
                        "Bot Manager уже запущен. Его иконка в трее рядом с часами."),
    # app settings
    "settings_title": ("Settings", "Параметры"),
    "language": ("Language", "Язык"),
    "autostart": ("Start with Windows", "Запускать вместе с Windows"),
    "autostart_hint": ("The manager starts in the tray when you sign in to Windows, without opening the window. "
                       "It can also be turned off in Task Manager → Startup apps.",
                       "Менеджер запускается в трее при входе в Windows, без открытия окна. "
                       "Выключить можно и в Диспетчере задач → Автозагрузка."),
    "autostart_failed": ("Couldn't change autostart: {err}", "Не получилось изменить автозапуск: {err}"),
    "save": ("Save", "Сохранить"),
    "cancel": ("Cancel", "Отмена"),
    # bot dialog
    "new_bot": ("New bot", "Новый бот"),
    "bot_settings": ("{name}", "{name}"),
    "f_name": ("Name", "Название"),
    "f_folder": ("Folder", "Папка"),
    "f_entry": ("Entry file", "Файл запуска"),
    "f_env": ("Variables", "Переменные"),
    "browse": ("Browse…", "Обзор…"),
    "install_deps": ("Install dependencies", "Установить зависимости"),
    "fix": ("Fix", "Исправить"),
    "env_hint": ("One per line: NAME=value, e.g. BOT_TOKEN=123456:ABC…\n"
                 "Variables from the .env file in the bot's folder are picked up automatically. "
                 "Values are stored in bots.json next to the program.",
                 "По одной на строку: ИМЯ=значение, например BOT_TOKEN=123456:ABC…\n"
                 "Переменные из файла .env в папке бота подхватываются сами. "
                 "Значения хранятся в bots.json рядом с программой."),
    "check_token": ("Check token", "Проверить токен"),
    "bot_autostart": ("Start when the manager starts", "Запускать вместе с менеджером"),
    "bot_autostart_hint": ("Together with “Start with Windows” in ⚙ Settings, the bot starts when you sign in to Windows.",
                           "Вместе с «Запускать вместе с Windows» в ⚙ Параметрах бот будет запускаться при входе в Windows."),
    "autostart_bots_failed": ("Couldn't start automatically: {names}. See the log for details.",
                              "Не удалось запустить автоматически: {names}. Подробности в логе."),
    "add": ("Add", "Добавить"),
    "all_files": ("All files", "Все файлы"),
    "pkg_inside": ("This is a package inside the “{root}” project, start it from there",
                   "Это пакет внутри проекта «{root}», запускать нужно оттуда"),
    "pick_python": ("Choose the python.exe to run the bot with", "Укажите python.exe, которым запускать бота"),
    "lib_unknown": ("Bot library not recognized, check skipped", "Библиотека бота не распознана, проверка пропущена"),
    "lib_ok": ("✓ {pkg} is installed in this Python", "✓ {pkg} установлена в этом Python"),
    "lib_missing": ("✕ {pkg} is not installed in this Python", "✕ {pkg} не установлена в этом Python"),
    "project_venv": ("the project's venv", "venv проекта"),
    "lib_elsewhere": ("✕ {pkg} isn't in this Python, but is in {where}", "✕ {pkg} нет в этом Python, но есть в {where}"),
    "switch_to": ("Switch to {where}", "Переключить на {where}"),
    "installing": ("Installing in a separate window. When it's done, click “Check” again.",
                   "Установка идёт в отдельном окне. Когда закончится, нажмите «Проверить» ещё раз."),
    "check": ("Check", "Проверить"),
    "env_line": ("Line {n}: use the NAME=value format", "Строка {n}: нужен формат ИМЯ=значение"),
    "no_token": ("No token found in the variables or in .env", "Токен не найден ни в переменных, ни в .env"),
    "enter_name": ("Enter a name", "Введите название"),
    "no_folder": ("This folder doesn't exist", "Такой папки нет"),
    # tray
    "tray_open": ("Open window", "Открыть окно"),
    "tray_no_bots": ("No bots yet", "Ботов пока нет"),
    "tray_title": ("Bot Manager: {running} of {n} running", "Bot Manager: запущено {running} из {n}"),
    # core
    "p_folder": ("Folder not found: {path}", "Папка не найдена: {path}"),
    "p_entry": ("Entry file not found: {entry}", "Файл запуска не найден: {entry}"),
    "p_entry_none": ("(not set)", "(не указан)"),
    "p_package": ("A package folder is selected: the bot must be started from the project folder one level up "
                  "(click “Fix” in the bot's settings)",
                  "Выбрана папка-пакет: бота нужно запускать из папки проекта на уровень выше "
                  "(в настройках нажмите «Исправить»)"),
    "p_python": ("Python is not selected (or the file doesn't exist)", "Не выбран Python (или файл не существует)"),
    "p_empty": ("Not filled in: {names}", "Не заполнено: {names}"),
    "l_start": ("start: {cmd}", "запуск: {cmd}"),
    "l_stopped": ("stopped", "остановлен"),
    "l_autostart_failed": ("autostart failed: {err}", "автозапуск не удался: {err}"),
    "l_exited": ("the process exited on its own (code {code})", "процесс завершился сам (код {code})"),
    "no_network": ("no connection: {err}", "нет связи: {err}"),
}


def t(key: str, **kw) -> str:
    en, ru = STRINGS[key]
    text = ru if _lang == "ru" else en
    return text.format(**kw) if kw else text


def lang() -> str:
    return _lang


def load(path: Path) -> None:
    """Reads the language from settings.json; anything unknown means English."""
    global _lang, _settings_path
    _settings_path = path
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    value = data.get("language") if isinstance(data, dict) else None
    _lang = value if value in LANGUAGES else DEFAULT


def set_lang(code: str) -> None:
    global _lang
    if code not in LANGUAGES:
        raise ValueError(code)
    _lang = code
    if _settings_path is None:
        return
    try:
        data = json.loads(_settings_path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            data = {}
    except (OSError, ValueError):
        data = {}
    data["language"] = code
    tmp = _settings_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, _settings_path)
