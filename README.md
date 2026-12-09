# Bot Manager

A small Windows app that starts and stops your Python Telegram bots from one window.

No need to keep a console open for every bot: the manager runs them in the background without windows and shows:

- **status**: whether a bot is running, stopped or crashed (and with what exit code)
- **Telegram**: whether the token works (`getMe`) and whether the same bot is already running somewhere else (error 409)
- **log**: everything the bot prints, updated live

The window minimizes to the tray and the bots keep running. If a bot crashes, you get a Windows notification.

The interface is in English by default; Russian can be chosen in **⚙ Settings**.

## Download and try it

1. Download `BotManager.exe` from the [latest release](https://github.com/NurOmarBakh/BotManager/releases). No installation or Python is needed for the manager itself; it needs Windows 10 or 11, 64-bit. Your bots run with the Python installed on your PC.
2. Run it. The exe isn't code-signed, so Windows may show **"Windows protected your PC"**: click **More info**, then **Run anyway**. Some antivirus tools also flag apps packaged with PyInstaller by mistake.
3. Click **＋ Add bot**, choose the bot's folder, enter the token and click **▶ Start**. See [Usage](#usage) for details.

Everything stays on your PC: `bots.json` (the bot list and their variables), `settings.json` (the interface language) and the `logs\` folder are kept next to the exe. If you move the exe, move them with it. The manager only contacts `api.telegram.org`, to check tokens.

**To remove it:** choose **Exit** in the tray menu and stop the bots, then delete `BotManager.exe`, `bots.json`, `settings.json` and the `logs\` folder.

**Found a bug or have an idea?** Open an [issue](https://github.com/NurOmarBakh/BotManager/issues) and include your Windows version and what you did.

## Usage

Requires Windows 10 or 11. `dist\BotManager.exe` runs without Python. Running from source needs Python 3.9+ and three packages: `pip install -r requirements.txt` (`psutil` watches the bots' processes, `pystray` and `pillow` draw the tray icon).

### Window

Start `BotManager.exe`, or run `py app.py` from the project folder. The bot list is at the top, the selected bot's log at the bottom, and the status bar shows how many bots are running and where the settings are kept.

| Column | Values |
|---|---|
| Status | ● Running · ○ Stopped · ✕ Crashed (code N): the reason is in the log |
| Telegram | ✓ @username: the token works · ✕ invalid token · ⚠ 409: the same bot is running somewhere else |

- **Toolbar**: **＋ Add bot**, **▶ Start**, **■ Stop**, **⟳ Restart**, **✎ Bot settings**, **Remove**, and on the right **Start all**, **Stop all**, **⚙ Settings**.
- **Right-click a bot**: Start, Stop, Restart, Check token, Settings…, Open folder, Open log file, Remove from list. Double-click opens the bot's settings.
- **Log**: **Clear** empties the selected bot's log file, **Open log file** opens it in full.

### Adding a bot

Click **＋ Add bot** and choose the bot's folder. The manager detects:

- **the entry file**: `bot.py`, `main.py`, `app.py`, `run.py`, a package with `__main__.py` (started as `-m bot.main`), or a file that calls `run_polling`/`start_polling`;
- **Python**: a `venv`/`.venv` in the bot's folder or one or two levels up; if there isn't one, an installed Python that has the bot's library (python-telegram-bot, aiogram or pyTelegramBotAPI);
- **token variables** the bot reads through `os.environ`/`getenv` (e.g. `BOT_TOKEN`).

Enter the token in **Variables** (one per line: `NAME=value`) and click **Check token**. Variables from `.env` in the bot's folder are picked up automatically, and an empty field doesn't override the value from `.env`. If the chosen Python doesn't have the bot's library, **Install dependencies** runs `pip install -r requirements.txt` in a separate window.

Tick **Start when the manager starts** and the bot starts every time the manager opens (bots that are already running are left alone). Together with **Start with Windows** in **⚙ Settings**, this starts your bots when you sign in. If a bot can't start, you get one notification and the reason is written to its log.

### Settings

- **Language**: **English** (the default) or **Русский**. The change applies right away, to the window and the tray menu, and is saved in `settings.json` next to the exe.
- **Start with Windows**: the manager starts when you sign in, straight to the tray, without opening the window. It adds a `BotManager` entry to `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` (no admin rights needed), so it also shows up in Task Manager → Startup apps, where it can be turned off too. If you move the exe, open it once from the new place and it updates the entry by itself.

### Tray

- The close button doesn't quit the manager, it minimizes it to the tray (the icon next to the clock). The bots keep running.
- The icon is in color while at least one bot is running and grayed out when all are stopped. Hover over it to see "N of M running".
- Click the icon to open the window. The right-click menu has:
  - the bot list: a check mark means the bot is running, a click starts or stops it;
  - **Start all** and **Stop all**;
  - **Exit**.
- On **Exit** the manager asks what to do with the bots: stop them, or leave them running in the background. If you leave them, the manager sees them again the next time it opens.
- Only one copy of the manager runs at a time: starting a second one shows a message that it's already open.

### Logs

Everything a bot prints goes to `logs\<name>-<id>.log` next to the exe. The manager adds its own lines there: when the bot was started, stopped, or exited on its own and with what code.

## Building BotManager.exe

Run `.\build.ps1`. It installs PyInstaller and the dependencies into Python 3.13 (`py -3.13`), makes `build\icon.ico` from `assets\icon.png`, bundles the icon into the exe and writes `dist\BotManager.exe`, a single file that runs without Python. Close a running `BotManager.exe` first, or Windows won't let the build overwrite it.

## Project structure

```
app.py             window (Tkinter): bot list, log, Settings, adding and editing a bot
autostart.py       Start with Windows: the entry in the registry's Run key
core.py            core: bots.json, starting and stopping processes, auto-detection, token check
i18n.py            interface strings in English and Russian, language saved in settings.json
tray.py            tray icon (pystray) and its menu
assets/icon.png    app icon
build.ps1          builds dist\BotManager.exe with PyInstaller
requirements.txt   dependencies for running from source
```

## Limitations

- Windows only: processes are started with Windows flags, and a venv is looked up in `Scripts\python.exe`.
- Tokens are stored in `bots.json` as plain text. Don't share this file (it's already excluded in `.gitignore`).
- Only bots started by the manager are tracked: a bot started by hand from a console won't show as running. The same token in two places gives error 409.
- A bot that crashes isn't restarted automatically.
