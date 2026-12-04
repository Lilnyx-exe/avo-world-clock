# Avo — World Clock

**Developer:** Lilnyx (Pamuda Yehansith)

A lightweight, neon-pink anime glass-themed Windows World Clock & floating Top Mini-Bar built with Python, Tkinter, CustomTkinter, Pillow, and PyInstaller.

## Features
- **247 Countries & Territories**: Fast virtualized list with instant search by country name, code, or city.
- **Pinned Countries & Multi-Zone Support**: Pin favorites (`★`) and cycle timezones (`↻`) for multi-timezone countries.
- **Transparent Top Mini-Bar**: Minimizing switches to a borderless, transparent floating clock at the top of your screen. Double-click to restore, drag to move, or right-click for menu.
- **Discord Rich Presence (`⚙ RPC`)**: Built-in Discord IPC integration with an in-app editor for custom details, state, elapsed start timer offset, and logo asset settings.

## Run from Source
```bash
pip install -r requirements.txt
python avo_app.py
```

## Build `Avo.exe`
```bash
python -m PyInstaller --noconfirm Avo.spec
```
