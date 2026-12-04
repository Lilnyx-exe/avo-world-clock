"""Avo — World Clock & Top Mini-Bar Application (Neon Pink Anime Glass Theme)."""

from __future__ import annotations

import ctypes
import json
import os
import struct
import sys
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import tkinter as tk
from typing import Callable

import customtkinter as ctk
from PIL import Image, ImageDraw, ImageFilter, ImageOps, ImageTk
import pytz

PREFERRED_PRIMARY_TZ: dict[str, str] = {
    "AU": "Australia/Sydney",
    "BR": "America/Sao_Paulo",
    "CA": "America/Toronto",
    "CN": "Asia/Shanghai",
    "DE": "Europe/Berlin",
    "ES": "Europe/Madrid",
    "FR": "Europe/Paris",
    "GB": "Europe/London",
    "ID": "Asia/Jakarta",
    "IN": "Asia/Kolkata",
    "JP": "Asia/Tokyo",
    "LK": "Asia/Colombo",
    "MX": "America/Mexico_City",
    "NZ": "Pacific/Auckland",
    "PT": "Europe/Lisbon",
    "RU": "Europe/Moscow",
    "US": "America/New_York",
    "ZA": "Africa/Johannesburg",
}

DEFAULT_PINNED = ["LK", "GB", "US", "JP", "AE", "AU"]
DISCORD_CLIENT_ID = "1442894191129657507"


def parse_timer_offset(text: str) -> int:
    """Parse 'MM:SS', 'HH:MM:SS', or minutes into total seconds."""
    raw = text.strip()
    if not raw:
        return 0
    parts = raw.split(":")
    try:
        if len(parts) == 1:
            return max(0, int(float(parts[0]) * 60))
        if len(parts) == 2:
            m, s = int(parts[0]), int(parts[1])
            return max(0, m * 60 + s)
        if len(parts) == 3:
            h, m, s = int(parts[0]), int(parts[1]), int(parts[2])
            return max(0, h * 3600 + m * 60 + s)
    except ValueError:
        pass
    return 0


class DiscordRPC:
    """Lightweight, non-blocking Windows Discord IPC Rich Presence client."""

    def __init__(self, client_id: str) -> None:
        self._client_id = client_id
        self._start_ts = int(time.time())
        self._lock = threading.Lock()
        self._details = "World Clock"
        self._state = "247 Countries"
        self._enabled = True
        self._show_timer = True
        self._large_image = "avo_logo"
        self._large_text = "Avo — World Clock"
        self._timer_offset_sec = 0
        self._key = ""
        self._last_sent_at = 0.0
        self._dirty = True
        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._pipe: object | None = None
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def update(
        self,
        details: str,
        state: str,
        enabled: bool = True,
        show_timer: bool = True,
        large_image: str = "avo_logo",
        large_text: str = "Avo — World Clock",
        timer_offset_sec: int | None = None,
        key: str = "",
        force: bool = False,
    ) -> None:
        now = time.monotonic()
        with self._lock:
            offset_changed = timer_offset_sec is not None and timer_offset_sec != self._timer_offset_sec
            if offset_changed and timer_offset_sec is not None:
                self._timer_offset_sec = max(0, timer_offset_sec)
                self._start_ts = int(time.time()) - self._timer_offset_sec
            settings_changed = (
                enabled != self._enabled
                or show_timer != self._show_timer
                or large_image != self._large_image
                or large_text != self._large_text
                or offset_changed
            )
            key_changed = key != self._key
            text_changed = details != self._details or state != self._state
            if force or settings_changed or key_changed or (text_changed and now - self._last_sent_at >= 15.0):
                self._details = details
                self._state = state
                self._enabled = enabled
                self._show_timer = show_timer
                self._large_image = large_image
                self._large_text = large_text
                self._key = key
                self._dirty = True
                self._wake_event.set()

    def stop(self) -> None:
        self._stop_event.set()
        self._wake_event.set()
        self._close_pipe()

    def _close_pipe(self) -> None:
        pipe = self._pipe
        self._pipe = None
        if pipe is not None:
            try:
                pipe.close()
            except OSError:
                pass

    def _send_frame(self, op: int, payload: dict[str, object]) -> None:
        if self._pipe is None:
            raise OSError("Pipe not connected")
        raw = json.dumps(payload).encode("utf-8")
        self._pipe.write(struct.pack("<II", op, len(raw)) + raw)
        hdr = self._pipe.read(8)
        if len(hdr) < 8:
            raise OSError("Pipe closed")
        _rop, length = struct.unpack("<II", hdr)
        if length > 0:
            self._pipe.read(length)

    def _connect(self) -> bool:
        for i in range(10):
            pipe_path = rf"\\.\pipe\discord-ipc-{i}"
            try:
                pipe = open(pipe_path, "r+b", buffering=0)
                self._pipe = pipe
                self._send_frame(0, {"v": 1, "client_id": self._client_id})
                return True
            except OSError:
                self._close_pipe()
        return False

    def _run(self) -> None:
        while not self._stop_event.is_set():
            if self._pipe is None:
                if not self._connect():
                    self._wake_event.wait(10.0)
                    self._wake_event.clear()
                    continue
                with self._lock:
                    self._dirty = True

            with self._lock:
                should_send = self._dirty
                details = self._details
                state = self._state
                enabled = self._enabled
                show_timer = self._show_timer
                large_image = self._large_image
                large_text = self._large_text
                self._dirty = False

            if should_send:
                try:
                    if not enabled:
                        activity: dict[str, object] | None = None
                    else:
                        activity = {
                            "details": details[:128] or "Avo — World Clock",
                            "state": state[:128] or "World Clock",
                        }
                        if show_timer:
                            activity["timestamps"] = {"start": self._start_ts}
                        if large_image:
                            activity["assets"] = {
                                "large_image": large_image,
                                "large_text": large_text or "Avo — World Clock",
                            }

                    self._send_frame(
                        1,
                        {
                            "cmd": "SET_ACTIVITY",
                            "args": {
                                "pid": os.getpid(),
                                "activity": activity,
                            },
                            "nonce": str(uuid.uuid4()),
                        },
                    )
                    with self._lock:
                        self._last_sent_at = time.monotonic()
                except OSError:
                    self._close_pipe()

            self._wake_event.wait(15.0)
            self._wake_event.clear()
            with self._lock:
                self._dirty = True


def get_config_path() -> Path:
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) / "Avo" if appdata else Path.home() / ".avo"
    base.mkdir(parents=True, exist_ok=True)
    return base / "config.json"


def resource_path(relative: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / relative


@dataclass
class CountryEntry:
    code: str
    name: str
    timezones: list[str]
    selected_tz: str

    @property
    def city_label(self) -> str:
        return self.selected_tz.split("/")[-1].replace("_", " ")

    @property
    def search_blob(self) -> str:
        cities = " ".join(tz.split("/")[-1].replace("_", " ") for tz in self.timezones)
        return f"{self.code} {self.name} {cities}".lower()


def build_country_entries() -> list[CountryEntry]:
    entries: list[CountryEntry] = []
    for code, tz_list in pytz.country_timezones.items():
        if not tz_list:
            continue
        name = pytz.country_names.get(code, code)
        preferred = PREFERRED_PRIMARY_TZ.get(code)
        primary = preferred if preferred in tz_list else tz_list[0]
        entries.append(
            CountryEntry(
                code=code,
                name=name,
                timezones=list(tz_list),
                selected_tz=primary,
            )
        )
    entries.sort(key=lambda e: e.name.lower())
    return entries


def format_tz_time(tz_name: str | None, use_24h: bool) -> tuple[str, str, bool]:
    """Return (time_str, date_offset_str, is_daytime)."""
    if tz_name is None:
        now = datetime.now().astimezone()
    else:
        tz = pytz.timezone(tz_name)
        now = datetime.now(tz)

    time_fmt = "%H:%M:%S" if use_24h else "%I:%M:%S %p"
    time_str = now.strftime(time_fmt)

    offset = now.utcoffset()
    if offset is not None:
        total_mins = int(offset.total_seconds() // 60)
        sign = "+" if total_mins >= 0 else "-"
        hrs, mins = divmod(abs(total_mins), 60)
        offset_str = f"UTC{sign}{hrs:02d}:{mins:02d}"
    else:
        offset_str = "UTC"

    date_str = now.strftime("%a, %b %d")
    is_day = 6 <= now.hour < 18
    return time_str, f"{date_str} · {offset_str}", is_day


@dataclass
class ListItem:
    kind: str  # "header" or "country"
    title: str = ""
    entry: CountryEntry | None = None


class GlassThemeCanvas(tk.Frame):
    """Full-bleed wallpaper + frosted glass virtualized world clock canvas."""

    HEADER_AREA_H = 128
    SEC_HEADER_H = 30
    ROW_H = 74
    PAD_X = 18

    def __init__(
        self,
        master: tk.Misc,
        bg_image_path: Path,
        on_toggle_pin: Callable[[str], None],
        on_set_mini: Callable[[str], None],
        on_cycle_tz: Callable[[str], None],
        on_toggle_format: Callable[[], None],
        on_enter_mini: Callable[[], None],
        on_open_discord: Callable[[], None],
    ) -> None:
        super().__init__(master, bg="#0D040E", highlightthickness=0, bd=0)
        self._on_toggle_pin = on_toggle_pin
        self._on_set_mini = on_set_mini
        self._on_cycle_tz = on_cycle_tz
        self._on_toggle_format = on_toggle_format
        self._on_enter_mini = on_enter_mini
        self._on_open_discord = on_open_discord

        self._orig_bg: Image.Image | None = None
        if bg_image_path.exists():
            try:
                self._orig_bg = Image.open(bg_image_path).convert("RGBA")
            except OSError:
                self._orig_bg = None

        self._bg_photo: ImageTk.PhotoImage | None = None
        self._header_scrim_photo: ImageTk.PhotoImage | None = None
        self._card_normal_photo: ImageTk.PhotoImage | None = None
        self._card_active_photo: ImageTk.PhotoImage | None = None
        self._badge_photo: ImageTk.PhotoImage | None = None
        self._btn_top_photo: ImageTk.PhotoImage | None = None
        self._btn_active_photo: ImageTk.PhotoImage | None = None
        self._btn_24h_photo: ImageTk.PhotoImage | None = None
        self._btn_rpc_photo: ImageTk.PhotoImage | None = None
        self._btn_mini_photo: ImageTk.PhotoImage | None = None
        self._pill_local_photo: ImageTk.PhotoImage | None = None
        self._pill_local_active_photo: ImageTk.PhotoImage | None = None
        self._cached_w = 0
        self._cached_h = 0

        self.canvas = tk.Canvas(self, bg="#0D040E", highlightthickness=0, bd=0)
        self.canvas.pack(side="left", fill="both", expand=True)

        self.scrollbar = ctk.CTkScrollbar(
            self,
            orientation="vertical",
            command=self._on_scrollbar,
            fg_color="#120514",
            button_color="#59204A",
            button_hover_color="#FF4FA3",
            width=12,
        )
        self.scrollbar.place(relx=1.0, y=self.HEADER_AREA_H, anchor="ne")

        # Search Entry placed cleanly above the canvas
        self.search_var = tk.StringVar()
        self.search_entry = ctk.CTkEntry(
            self,
            textvariable=self.search_var,
            placeholder_text="Search any country or city (e.g. Sri Lanka, Tokyo, London)...",
            height=36,
            corner_radius=10,
            fg_color="#160718",
            bg_color="#100412",
            border_color="#6E2457",
            border_width=1,
            text_color="#FFFFFF",
            placeholder_text_color="#A884A0",
            font=ctk.CTkFont(family="Segoe UI", size=13),
        )
        self.search_entry.place(x=182, y=76)
        self.search_entry.lift()

        self._items: list[ListItem] = []
        self._offsets: list[int] = []
        self._total_h = 0
        self._scroll_y = 0.0
        self._pinned_set: set[str] = set()
        self._mini_code = "LK"
        self._use_24h = True
        self._local_time_str = "--:--:--"
        self._hitboxes: list[tuple[int, int, int, int, str, str]] = []
        self._bg_item_id: int | None = None
        self._local_text_id: int | None = None
        self._row_time_ids: list[tuple[int, int, CountryEntry]] = []
        self._redraw_pending = False

        self.canvas.bind("<Configure>", self._on_resize)
        self.canvas.bind("<Button-1>", self._on_click)
        self.canvas.bind("<Motion>", self._on_motion)
        self.canvas.bind("<MouseWheel>", self._on_mousewheel)
        self.bind("<MouseWheel>", self._on_mousewheel)

    def _make_rounded_sprite(
        self,
        w: int,
        h: int,
        radius: int,
        fill: tuple[int, int, int, int],
        outline: tuple[int, int, int, int] | None = None,
        outline_w: int = 1,
        glow: tuple[int, int, int, int] | None = None,
        glow_pad: int = 0,
    ) -> ImageTk.PhotoImage:
        img = Image.new("RGBA", (w + glow_pad * 2, h + glow_pad * 2), (0, 0, 0, 0))
        if glow is not None and glow_pad > 0:
            glow_layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
            gd = ImageDraw.Draw(glow_layer)
            gd.rounded_rectangle(
                [glow_pad - 1, glow_pad - 1, glow_pad + w + 1, glow_pad + h + 1],
                radius=radius + 2,
                outline=glow,
                width=4,
            )
            glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(radius=4))
            img = Image.alpha_composite(img, glow_layer)

        draw = ImageDraw.Draw(img)
        draw.rounded_rectangle(
            [glow_pad, glow_pad, glow_pad + w - 1, glow_pad + h - 1],
            radius=radius,
            fill=fill,
            outline=outline,
            width=outline_w,
        )
        return ImageTk.PhotoImage(img)

    def _rebuild_sprites(self, w: int, h: int) -> None:
        self._cached_w = w
        self._cached_h = h

        # Background wallpaper scaled to cover window with subtle dark tint
        if self._orig_bg is not None:
            fitted = ImageOps.fit(self._orig_bg, (w, h), method=Image.Resampling.LANCZOS)
            tint = Image.new("RGBA", (w, h), (10, 3, 12, 65))
            composited = Image.alpha_composite(fitted, tint)
            self._bg_photo = ImageTk.PhotoImage(composited)
        else:
            self._bg_photo = None

        # Top header frosted scrim (fades slightly at bottom)
        scrim = Image.new("RGBA", (w, self.HEADER_AREA_H), (14, 5, 16, 195))
        scrim_draw = ImageDraw.Draw(scrim)
        scrim_draw.line([(0, self.HEADER_AREA_H - 1), (w, self.HEADER_AREA_H - 1)], fill=(90, 28, 72, 140), width=1)
        self._header_scrim_photo = ImageTk.PhotoImage(scrim)

        card_w = max(200, w - self.PAD_X * 2 - 10)
        card_h = self.ROW_H - 8

        self._card_normal_photo = self._make_rounded_sprite(
            card_w,
            card_h,
            radius=11,
            fill=(18, 6, 20, 185),
            outline=(86, 30, 72, 200),
            outline_w=1,
        )
        self._card_active_photo = self._make_rounded_sprite(
            card_w,
            card_h,
            radius=11,
            fill=(28, 8, 30, 205),
            outline=(255, 85, 175, 255),
            outline_w=2,
            glow=(255, 60, 160, 200),
            glow_pad=6,
        )

        self._badge_photo = self._make_rounded_sprite(
            38, 34, radius=8, fill=(65, 16, 52, 225), outline=(120, 35, 92, 160), outline_w=1
        )
        self._btn_top_photo = self._make_rounded_sprite(
            56, 28, radius=7, fill=(46, 16, 40, 230), outline=(105, 36, 86, 190), outline_w=1
        )
        self._btn_active_photo = self._make_rounded_sprite(
            58,
            28,
            radius=7,
            fill=(255, 110, 185, 255),
            outline=(255, 175, 220, 255),
            outline_w=1,
            glow=(255, 70, 165, 160),
            glow_pad=4,
        )

        self._btn_24h_photo = self._make_rounded_sprite(
            54, 34, radius=9, fill=(22, 7, 24, 215), outline=(100, 34, 82, 200), outline_w=1
        )
        self._btn_rpc_photo = self._make_rounded_sprite(
            68, 34, radius=9, fill=(22, 7, 24, 215), outline=(100, 34, 82, 200), outline_w=1
        )
        self._btn_mini_photo = self._make_rounded_sprite(
            162,
            34,
            radius=9,
            fill=(255, 115, 185, 255),
            outline=(255, 180, 220, 255),
            outline_w=1,
            glow=(255, 75, 165, 165),
            glow_pad=4,
        )
        self._pill_local_photo = self._make_rounded_sprite(
            152, 36, radius=10, fill=(20, 6, 22, 210), outline=(95, 32, 78, 200), outline_w=1
        )
        self._pill_local_active_photo = self._make_rounded_sprite(
            152,
            36,
            radius=10,
            fill=(30, 8, 32, 225),
            outline=(255, 85, 175, 255),
            outline_w=2,
            glow=(255, 65, 160, 150),
            glow_pad=4,
        )

    def _on_resize(self, event: tk.Event) -> None:
        w, h = event.width, event.height
        if w < 50 or h < 50:
            return
        if w != self._cached_w or h != self._cached_h:
            self._rebuild_sprites(w, h)
            self.scrollbar.configure(height=max(40, h - self.HEADER_AREA_H - 8))
            search_x = self.PAD_X + 164
            search_w = max(140, w - search_x - self.PAD_X - 8)
            self.search_entry.place(x=search_x, y=76)
            self.search_entry.configure(width=search_w)
            self.search_entry.lift()
            if self._bg_item_id is not None:
                self.canvas.delete(self._bg_item_id)
                self._bg_item_id = None
            if self._bg_photo is not None:
                self._bg_item_id = self.canvas.create_image(0, 0, image=self._bg_photo, anchor="nw", tags=("bg_img",))
                self.canvas.tag_lower("bg_img")
        self.redraw()

    def set_data(
        self,
        items: list[ListItem],
        pinned_codes: list[str],
        mini_code: str,
        use_24h: bool,
        reset_scroll: bool = False,
    ) -> None:
        self._items = items
        self._pinned_set = set(pinned_codes)
        self._mini_code = mini_code
        self._use_24h = use_24h

        self._offsets = []
        y = 6
        for item in items:
            self._offsets.append(y)
            y += self.SEC_HEADER_H if item.kind == "header" else self.ROW_H
        self._total_h = y + 10

        if reset_scroll:
            self._scroll_y = 0.0
        self._clamp_scroll()
        self.redraw()

    def set_local_time(self, time_str: str) -> None:
        self._local_time_str = time_str

    def set_format(self, use_24h: bool) -> None:
        self._use_24h = use_24h
        self.redraw()

    def _clamp_scroll(self) -> None:
        view_h = max(1, self.canvas.winfo_height() - self.HEADER_AREA_H)
        max_scroll = max(0.0, float(self._total_h - view_h))
        self._scroll_y = max(0.0, min(self._scroll_y, max_scroll))

    def _request_redraw(self) -> None:
        if not self._redraw_pending:
            self._redraw_pending = True
            self.after_idle(self._run_scheduled_redraw)

    def _run_scheduled_redraw(self) -> None:
        self._redraw_pending = False
        self.redraw()

    def _on_scrollbar(self, action: str, *args: str) -> None:
        view_h = max(1, self.canvas.winfo_height() - self.HEADER_AREA_H)
        max_scroll = max(0.0, float(self._total_h - view_h))
        if action == "moveto" and max_scroll > 0:
            frac = float(args[0])
            self._scroll_y = frac * self._total_h
        elif action == "scroll":
            units = int(args[0])
            what = args[1]
            step = self.ROW_H if what == "units" else view_h * 0.85
            self._scroll_y += units * step
        self._clamp_scroll()
        self._request_redraw()

    def _on_mousewheel(self, event: tk.Event) -> None:
        delta = -1 * (event.delta / 120) * 48
        self._scroll_y += delta
        self._clamp_scroll()
        self._request_redraw()

    def _update_scrollbar(self) -> None:
        view_h = max(1, self.canvas.winfo_height() - self.HEADER_AREA_H)
        if self._total_h <= view_h:
            self.scrollbar.set(0.0, 1.0)
        else:
            start = self._scroll_y / self._total_h
            end = min(1.0, (self._scroll_y + view_h) / self._total_h)
            self.scrollbar.set(start, end)

    def _on_motion(self, event: tk.Event) -> None:
        x, y = event.x, event.y
        for x1, y1, x2, y2, _action, _code in self._hitboxes:
            if x1 <= x <= x2 and y1 <= y <= y2:
                self.canvas.configure(cursor="hand2")
                return
        self.canvas.configure(cursor="")

    def _on_click(self, event: tk.Event) -> None:
        x, y = event.x, event.y
        for x1, y1, x2, y2, action, code in self._hitboxes:
            if x1 <= x <= x2 and y1 <= y <= y2:
                if action == "pin":
                    self._on_toggle_pin(code)
                elif action == "mini":
                    self._on_set_mini(code)
                elif action == "tz":
                    self._on_cycle_tz(code)
                elif action == "fmt":
                    self._on_toggle_format()
                elif action == "enter_mini":
                    self._on_enter_mini()
                elif action == "discord":
                    self._on_open_discord()
                return

    def update_times_only(self) -> None:
        if self._local_text_id is not None:
            self.canvas.itemconfigure(self._local_text_id, text=f"◷ Local: {self._local_time_str}")
        for time_id, meta_id, entry in self._row_time_ids:
            time_str, meta_str, is_day = format_tz_time(entry.selected_tz, self._use_24h)
            icon = "☀" if is_day else "☾"
            self.canvas.itemconfigure(time_id, text=f"{icon} {time_str}")
            self.canvas.itemconfigure(meta_id, text=meta_str)

    def redraw(self) -> None:
        w = self.canvas.winfo_width()
        h = self.canvas.winfo_height()
        if w < 50 or h < 50 or self._cached_w != w:
            return

        self.canvas.addtag_withtag("fg_old", "fg_item")
        self.canvas.dtag("fg_old", "fg_item")
        self._hitboxes.clear()
        self._row_time_ids.clear()
        self._local_text_id = None

        self._clamp_scroll()
        self._update_scrollbar()

        # Background wallpaper stays untouched; only raise/lower if needed
        if self._bg_item_id is not None:
            self.canvas.tag_lower(self._bg_item_id)

        # 2. Scrollable list items (drawn below header area; header scrim covers top)
        top_y = self._scroll_y
        bot_y = top_y + (h - self.HEADER_AREA_H)
        card_w = w - self.PAD_X * 2 - 10
        card_x1 = self.PAD_X
        card_x2 = card_x1 + card_w

        for idx, item in enumerate(self._items):
            item_y = self._offsets[idx]
            item_h = self.SEC_HEADER_H if item.kind == "header" else self.ROW_H
            if item_y + item_h < top_y:
                continue
            if item_y > bot_y:
                break

            vy = self.HEADER_AREA_H + (item_y - top_y)

            if item.kind == "header":
                self.canvas.create_text(
                    card_x1 + 2,
                    vy + 16,
                    text=item.title,
                    anchor="w",
                    fill="#F472B6",
                    font=("Segoe UI", 9, "bold"),
                    tags=("fg_item",),
                )
                continue

            entry = item.entry
            if entry is None:
                continue

            is_mini = self._mini_code == entry.code
            is_pinned = entry.code in self._pinned_set
            card_y1 = vy + 4
            card_y2 = vy + self.ROW_H - 4

            if is_mini and self._card_active_photo is not None:
                self.canvas.create_image(card_x1 - 6, card_y1 - 6, image=self._card_active_photo, anchor="nw", tags=("fg_item",))
            elif self._card_normal_photo is not None:
                self.canvas.create_image(card_x1, card_y1, image=self._card_normal_photo, anchor="nw", tags=("fg_item",))

            # Country code badge
            bx1, by1 = card_x1 + 14, card_y1 + 16
            if self._badge_photo is not None:
                self.canvas.create_image(bx1, by1, image=self._badge_photo, anchor="nw", tags=("fg_item",))
            self.canvas.create_text(
                bx1 + 19,
                by1 + 17,
                text=entry.code,
                fill="#FF6BB5",
                font=("Segoe UI", 10, "bold"),
                tags=("fg_item",),
            )

            # Country name & city
            text_x = bx1 + 52
            self.canvas.create_text(
                text_x,
                card_y1 + 22,
                text=entry.name,
                anchor="w",
                fill="#FFFFFF",
                font=("Segoe UI", 11, "bold"),
                tags=("fg_item",),
            )

            tz_text = entry.city_label
            if len(entry.timezones) > 1:
                tz_text += f"  ({len(entry.timezones)} zones ↻)"
                if card_y1 + 34 >= self.HEADER_AREA_H:
                    self._hitboxes.append(
                        (text_x, int(card_y1 + 34), int(text_x + 210), int(card_y2 - 2), "tz", entry.code)
                    )
            self.canvas.create_text(
                text_x,
                card_y1 + 45,
                text=tz_text,
                anchor="w",
                fill="#C4A7BF",
                font=("Segoe UI", 9),
                tags=("fg_item",),
            )

            # Pin star
            star_x1, star_x2 = card_x2 - 38, card_x2 - 10
            star_y1, star_y2 = card_y1 + 16, card_y1 + 48
            self.canvas.create_text(
                (star_x1 + star_x2) / 2,
                (star_y1 + star_y2) / 2,
                text="★" if is_pinned else "☆",
                fill="#FBBF24" if is_pinned else "#8C6A85",
                font=("Segoe UI", 14),
                tags=("fg_item",),
            )
            if star_y2 > self.HEADER_AREA_H:
                self._hitboxes.append((int(star_x1), int(star_y1), int(star_x2), int(star_y2), "pin", entry.code))

            # Active / Top button
            top_x2 = star_x1 - 8
            top_x1 = top_x2 - 56
            top_y1 = card_y1 + 19
            top_y2 = top_y1 + 28
            if is_mini and self._btn_active_photo is not None:
                self.canvas.create_image(top_x1 - 5, top_y1 - 4, image=self._btn_active_photo, anchor="nw", tags=("fg_item",))
            elif self._btn_top_photo is not None:
                self.canvas.create_image(top_x1, top_y1, image=self._btn_top_photo, anchor="nw", tags=("fg_item",))

            self.canvas.create_text(
                (top_x1 + top_x2) / 2,
                (top_y1 + top_y2) / 2,
                text="Active" if is_mini else "Top",
                fill="#140614" if is_mini else "#FFFFFF",
                font=("Segoe UI", 9, "bold"),
                tags=("fg_item",),
            )
            if top_y2 > self.HEADER_AREA_H:
                self._hitboxes.append((int(top_x1), int(top_y1), int(top_x2), int(top_y2), "mini", entry.code))

            # Time + Date/Offset
            time_str, meta_str, is_day = format_tz_time(entry.selected_tz, self._use_24h)
            icon = "☀" if is_day else "☾"
            time_x = top_x1 - 14
            t_id = self.canvas.create_text(
                time_x,
                card_y1 + 22,
                text=f"{icon} {time_str}",
                anchor="e",
                fill="#FFFFFF",
                font=("Consolas", 13, "bold"),
                tags=("fg_item",),
            )
            m_id = self.canvas.create_text(
                time_x,
                card_y1 + 45,
                text=meta_str,
                anchor="e",
                fill="#A889A3",
                font=("Segoe UI", 9),
                tags=("fg_item",),
            )
            self._row_time_ids.append((t_id, m_id, entry))

        # 3. Header frosted scrim drawn ON TOP so scrolling cards tuck cleanly underneath
        if self._header_scrim_photo is not None:
            self.canvas.create_image(0, 0, image=self._header_scrim_photo, anchor="nw", tags=("fg_item",))

        # Brand title: Avo World Clock
        self.canvas.create_text(
            self.PAD_X + 2,
            34,
            text="Avo",
            anchor="w",
            fill="#FF4FA3",
            font=("Segoe UI", 21, "bold"),
            tags=("fg_item",),
        )
        self.canvas.create_text(
            self.PAD_X + 60,
            36,
            text="World Clock",
            anchor="w",
            fill="#EADCEB",
            font=("Segoe UI", 12),
            tags=("fg_item",),
        )

        # Minimize to Top Bar button (top right)
        mini_x2 = w - self.PAD_X
        mini_x1 = mini_x2 - 162
        mini_y1 = 17
        mini_y2 = mini_y1 + 34
        if self._btn_mini_photo is not None:
            self.canvas.create_image(mini_x1 - 4, mini_y1 - 4, image=self._btn_mini_photo, anchor="nw", tags=("fg_item",))
        self.canvas.create_text(
            (mini_x1 + mini_x2) / 2,
            (mini_y1 + mini_y2) / 2,
            text="▾ Minimize to Top Bar",
            fill="#140614",
            font=("Segoe UI", 10, "bold"),
            tags=("fg_item",),
        )
        self._hitboxes.append((mini_x1, mini_y1, mini_x2, mini_y2, "enter_mini", ""))

        # 24H / 12H toggle button
        fmt_x2 = mini_x1 - 10
        fmt_x1 = fmt_x2 - 54
        fmt_y1 = 17
        fmt_y2 = fmt_y1 + 34
        if self._btn_24h_photo is not None:
            self.canvas.create_image(fmt_x1, fmt_y1, image=self._btn_24h_photo, anchor="nw", tags=("fg_item",))
        self.canvas.create_text(
            (fmt_x1 + fmt_x2) / 2,
            (fmt_y1 + fmt_y2) / 2,
            text="24H" if self._use_24h else "12H",
            fill="#FFFFFF",
            font=("Segoe UI", 10, "bold"),
            tags=("fg_item",),
        )
        self._hitboxes.append((fmt_x1, fmt_y1, fmt_x2, fmt_y2, "fmt", ""))

        # Discord RPC Settings button
        rpc_x2 = fmt_x1 - 8
        rpc_x1 = rpc_x2 - 68
        rpc_y1 = 17
        rpc_y2 = rpc_y1 + 34
        if self._btn_rpc_photo is not None:
            self.canvas.create_image(rpc_x1, rpc_y1, image=self._btn_rpc_photo, anchor="nw", tags=("fg_item",))
        self.canvas.create_text(
            (rpc_x1 + rpc_x2) / 2,
            (rpc_y1 + rpc_y2) / 2,
            text="⚙ RPC",
            fill="#FF75B8",
            font=("Segoe UI", 10, "bold"),
            tags=("fg_item",),
        )
        self._hitboxes.append((rpc_x1, rpc_y1, rpc_x2, rpc_y2, "discord", ""))

        # Local time pill (left of search bar)
        loc_x1 = self.PAD_X
        loc_y1 = 76
        loc_x2 = loc_x1 + 152
        loc_y2 = loc_y1 + 36
        if self._mini_code == "LOCAL" and self._pill_local_active_photo is not None:
            self.canvas.create_image(loc_x1 - 4, loc_y1 - 4, image=self._pill_local_active_photo, anchor="nw", tags=("fg_item",))
        elif self._pill_local_photo is not None:
            self.canvas.create_image(loc_x1, loc_y1, image=self._pill_local_photo, anchor="nw", tags=("fg_item",))
        self._local_text_id = self.canvas.create_text(
            (loc_x1 + loc_x2) / 2,
            (loc_y1 + loc_y2) / 2,
            text=f"◷ Local: {self._local_time_str}",
            fill="#FF94C9" if self._mini_code == "LOCAL" else "#EADCEB",
            font=("Consolas", 10, "bold"),
            tags=("fg_item",),
        )
        self._hitboxes.append((loc_x1, loc_y1, loc_x2, loc_y2, "mini", "LOCAL"))
        self.canvas.delete("fg_old")


class MiniBarWindow(tk.Toplevel):
    """Compact always-on-top floating clock pill docked at the top of the screen."""

    def __init__(
        self,
        master: tk.Tk,
        on_restore: Callable[[], None],
        on_prev: Callable[[], None],
        on_next: Callable[[], None],
        on_quit: Callable[[], None],
    ) -> None:
        super().__init__(master)
        self._on_restore = on_restore
        self._on_prev = on_prev
        self._on_next = on_next
        self._on_quit = on_quit
        self._drag_x = 0
        self._drag_y = 0
        self._last_text = ""

        self.title("Avo")
        ico = resource_path("avo.ico")
        if ico.exists():
            try:
                self.iconbitmap(str(ico))
            except tk.TclError:
                pass

        self.overrideredirect(True)
        self.attributes("-topmost", True)

        transparent_key = "#010101"
        self.configure(bg=transparent_key)
        try:
            self.attributes("-transparentcolor", transparent_key)
        except tk.TclError:
            pass

        self.canvas = tk.Canvas(
            self,
            bg=transparent_key,
            highlightthickness=0,
            bd=0,
            width=150,
            height=30,
        )
        self.canvas.pack(fill="both", expand=True)

        self._shadow_id = self.canvas.create_text(
            76,
            16,
            text="00:00:00",
            fill="#120412",
            font=("Consolas", 15, "bold"),
        )
        self._time_id = self.canvas.create_text(
            75,
            15,
            text="00:00:00",
            fill="#FF75B8",
            font=("Consolas", 15, "bold"),
        )

        self._menu = tk.Menu(
            self,
            tearoff=0,
            bg="#140614",
            fg="#FFFFFF",
            activebackground="#FF4FA3",
            activeforeground="#140614",
        )
        self._menu.add_command(label="Open Avo", command=self._on_restore)
        self._menu.add_separator()
        self._menu.add_command(label="Exit", command=self._on_quit)

        self.canvas.bind("<ButtonPress-1>", self._start_drag)
        self.canvas.bind("<B1-Motion>", self._do_drag)
        self.canvas.bind("<Double-Button-1>", lambda _e: self._on_restore())
        self.canvas.bind("<Button-3>", self._show_menu)

        self.withdraw()

    def _show_menu(self, event: tk.Event) -> None:
        try:
            self._menu.tk_popup(event.x_root, event.y_root)
        finally:
            self._menu.grab_release()

    def _start_drag(self, event: tk.Event) -> None:
        self._drag_x = event.x_root - self.winfo_x()
        self._drag_y = event.y_root - self.winfo_y()

    def _do_drag(self, event: tk.Event) -> None:
        x = event.x_root - self._drag_x
        y = max(0, event.y_root - self._drag_y)
        self.geometry(f"+{x}+{y}")

    def show_at_top(self) -> None:
        self.update_idletasks()
        req_w = 150
        req_h = 30
        screen_w = self.winfo_screenwidth()
        x = max(0, (screen_w - req_w) // 2)
        self.geometry(f"{req_w}x{req_h}+{x}+6")
        self.deiconify()
        self.lift()
        self.attributes("-topmost", True)

    def update_clock(self, _label: str, time_str: str) -> None:
        self.canvas.itemconfigure(self._shadow_id, text=time_str)
        self.canvas.itemconfigure(self._time_id, text=time_str)


class DiscordSettingsDialog(tk.Toplevel):
    """In-app editor for customizing Discord Rich Presence activity."""

    def __init__(
        self,
        master: tk.Tk,
        settings: dict[str, object],
        on_save: Callable[[dict[str, object]], None],
    ) -> None:
        super().__init__(master)
        self._on_save = on_save
        self.title("Avo — Discord Activity Editor")
        self.geometry("430x560")
        self.resizable(False, False)
        self.configure(bg="#0D040E")
        self.transient(master)
        self.grab_set()

        ico = resource_path("avo.ico")
        if ico.exists():
            try:
                self.iconbitmap(str(ico))
            except tk.TclError:
                pass

        try:
            self.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(self.winfo_id())
            dark = ctypes.c_int(1)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, 20, ctypes.byref(dark), ctypes.sizeof(dark)
            )
        except Exception:
            pass

        self.enabled_var = tk.BooleanVar(value=bool(settings.get("enabled", True)))
        self.timer_var = tk.BooleanVar(value=bool(settings.get("show_timer", True)))
        self.mode_var = tk.StringVar(value=str(settings.get("mode", "auto")))
        self.details_var = tk.StringVar(value=str(settings.get("details", "{country} · {time}")))
        self.state_var = tk.StringVar(value=str(settings.get("state", "{date} | World Clock")))
        self.image_var = tk.StringVar(value=str(settings.get("large_image", "avo_logo")))
        self.image_text_var = tk.StringVar(value=str(settings.get("large_text", "Avo — World Clock")))
        self.timer_offset_var = tk.StringVar(value=str(settings.get("timer_offset", "00:00")))

        # Pin Save & Apply button at the bottom so it is never clipped
        ctk.CTkButton(
            self,
            text="Save & Apply",
            height=38,
            corner_radius=9,
            fg_color="#FF4FA3",
            hover_color="#FF75B8",
            text_color="#140614",
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            command=self._save,
        ).pack(side="bottom", padx=20, pady=(8, 16), fill="x")

        pad = {"padx": 20, "fill": "x"}

        tk.Label(
            self,
            text="Discord Activity Settings",
            bg="#0D040E",
            fg="#FF4FA3",
            font=("Segoe UI", 14, "bold"),
            anchor="w",
        ).pack(padx=20, pady=(16, 10), fill="x")

        # Toggles
        toggles = tk.Frame(self, bg="#0D040E")
        toggles.pack(**pad, pady=(0, 8))

        ctk.CTkSwitch(
            toggles,
            text="Enable Discord Activity",
            variable=self.enabled_var,
            progress_color="#FF4FA3",
            button_color="#FFFFFF",
            fg_color="#3B1533",
            text_color="#F8E7F3",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
        ).pack(anchor="w", pady=4)

        ctk.CTkSwitch(
            toggles,
            text="Show Elapsed Timer (0:00)",
            variable=self.timer_var,
            progress_color="#FF4FA3",
            button_color="#FFFFFF",
            fg_color="#3B1533",
            text_color="#F8E7F3",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
        ).pack(anchor="w", pady=4)

        # Mode selector
        tk.Label(
            self,
            text="Activity Text Mode",
            bg="#0D040E",
            fg="#C4A7BF",
            font=("Segoe UI", 10, "bold"),
            anchor="w",
        ).pack(**pad, pady=(6, 2))

        self.mode_seg = ctk.CTkSegmentedButton(
            self,
            values=["Auto (Active Country)", "Custom Text"],
            selected_color="#FF4FA3",
            selected_hover_color="#FF75B8",
            unselected_color="#220A20",
            unselected_hover_color="#381234",
            text_color="#FFFFFF",
            command=self._on_mode_change,
        )
        self.mode_seg.set("Custom Text" if self.mode_var.get() == "custom" else "Auto (Active Country)")
        self.mode_seg.pack(**pad, pady=(0, 8))

        # Custom fields
        self._build_field("Details (Line 1)", self.details_var)
        self._build_field("State (Line 2)", self.state_var)

        tk.Label(
            self,
            text="Tip: Use {country}, {time}, {date} in Custom Text if you want live values.",
            bg="#0D040E",
            fg="#8C6A85",
            font=("Segoe UI", 9),
            anchor="w",
        ).pack(**pad, pady=(0, 6))

        self._build_field("Elapsed Start Time (MM:SS or HH:MM:SS)", self.timer_offset_var)
        self._build_field("Logo Asset Key (Discord Portal)", self.image_var)
        self._build_field("Logo Hover Text", self.image_text_var)

        self._sync_field_state()

    def _build_field(self, label: str, var: tk.StringVar) -> None:
        tk.Label(
            self,
            text=label,
            bg="#0D040E",
            fg="#C4A7BF",
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).pack(padx=20, fill="x", pady=(4, 1))
        ctk.CTkEntry(
            self,
            textvariable=var,
            height=30,
            corner_radius=8,
            fg_color="#160718",
            border_color="#6E2457",
            text_color="#FFFFFF",
            font=ctk.CTkFont(family="Segoe UI", size=12),
        ).pack(padx=20, fill="x")

    def _on_mode_change(self, val: str) -> None:
        self.mode_var.set("custom" if val == "Custom Text" else "auto")
        self._sync_field_state()

    def _sync_field_state(self) -> None:
        pass

    def _save(self) -> None:
        self._on_save(
            {
                "enabled": self.enabled_var.get(),
                "show_timer": self.timer_var.get(),
                "mode": self.mode_var.get(),
                "details": self.details_var.get().strip() or "{country} · {time}",
                "state": self.state_var.get().strip() or "{date} | World Clock",
                "large_image": self.image_var.get().strip(),
                "large_text": self.image_text_var.get().strip() or "Avo — World Clock",
                "timer_offset": self.timer_offset_var.get().strip() or "00:00",
            }
        )
        self.destroy()


class AvoApp:
    """Main controller for Avo World Clock."""

    def __init__(self) -> None:
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Avo.WorldClock.1.0")
        except Exception:
            pass

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("dark-blue")

        self.root = tk.Tk()
        self.root.title("Avo — World Clock")
        self.root.geometry("720x660")
        self.root.minsize(560, 480)
        self.root.configure(bg="#0D040E")

        # Enable Windows 11 dark titlebar on tk.Tk
        try:
            self.root.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
            dark = ctypes.c_int(1)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, 20, ctypes.byref(dark), ctypes.sizeof(dark)
            )
        except Exception:
            pass

        self._icon_photo: ImageTk.PhotoImage | None = None
        self._apply_app_icon()

        self.entries = build_country_entries()
        self.entry_map: dict[str, CountryEntry] = {e.code: e for e in self.entries}

        self.config_path = get_config_path()
        self.pinned_codes: list[str] = list(DEFAULT_PINNED)
        self.mini_code: str = "LK"
        self.use_24h: bool = True
        self.discord_settings: dict[str, object] = {
            "enabled": True,
            "show_timer": True,
            "mode": "auto",
            "details": "{country} · {time}",
            "state": "{date} | World Clock",
            "large_image": "avo_logo",
            "large_text": "Avo — World Clock",
            "timer_offset": "00:00",
        }
        self._load_config()

        self._is_mini = False
        self.theme_canvas = GlassThemeCanvas(
            self.root,
            bg_image_path=resource_path("bg.jpg"),
            on_toggle_pin=self._toggle_pin,
            on_set_mini=self._set_mini_country,
            on_cycle_tz=self._cycle_tz,
            on_toggle_format=self._toggle_format,
            on_enter_mini=self.enter_mini_mode,
            on_open_discord=self._open_discord_settings,
        )
        self.theme_canvas.pack(fill="both", expand=True)
        self.theme_canvas.search_var.trace_add(
            "write", lambda *_: self._refresh_list(reset_scroll=True)
        )

        self.mini_bar = MiniBarWindow(
            self.root,
            on_restore=self.restore_from_mini,
            on_prev=lambda: self._cycle_mini(-1),
            on_next=lambda: self._cycle_mini(1),
            on_quit=self._quit_app,
        )

        self.root.bind("<Unmap>", self._on_window_unmap)
        self.root.protocol("WM_DELETE_WINDOW", self._quit_app)

        self.discord_rpc = DiscordRPC(DISCORD_CLIENT_ID)

        self._refresh_list(reset_scroll=True)
        self._tick()

    def _apply_app_icon(self) -> None:
        ico = resource_path("avo.ico")
        if ico.exists():
            try:
                self.root.iconbitmap(default=str(ico))
                self.root.iconbitmap(str(ico))
                if self._icon_photo is None:
                    img = Image.open(ico).convert("RGBA")
                    self._icon_photo = ImageTk.PhotoImage(img)
                self.root.wm_iconphoto(True, self._icon_photo)
            except (tk.TclError, OSError):
                pass

    def _load_config(self) -> None:
        if not self.config_path.exists():
            return
        try:
            data = json.loads(self.config_path.read_text(encoding="utf-8"))
            if isinstance(data.get("pinned"), list):
                self.pinned_codes = [c for c in data["pinned"] if c in self.entry_map]
            if isinstance(data.get("mini_code"), str):
                mc = data["mini_code"]
                if mc == "LOCAL" or mc in self.entry_map:
                    self.mini_code = mc
            if isinstance(data.get("use_24h"), bool):
                self.use_24h = data["use_24h"]
            if isinstance(data.get("discord"), dict):
                self.discord_settings.update(data["discord"])
            tz_overrides = data.get("selected_tz", {})
            if isinstance(tz_overrides, dict):
                for code, tz in tz_overrides.items():
                    if code in self.entry_map and tz in self.entry_map[code].timezones:
                        self.entry_map[code].selected_tz = tz
        except (OSError, json.JSONDecodeError):
            pass

    def _save_config(self) -> None:
        tz_overrides = {
            e.code: e.selected_tz
            for e in self.entries
            if e.selected_tz != (PREFERRED_PRIMARY_TZ.get(e.code) or e.timezones[0])
        }
        payload = {
            "pinned": self.pinned_codes,
            "mini_code": self.mini_code,
            "use_24h": self.use_24h,
            "discord": self.discord_settings,
            "selected_tz": tz_overrides,
        }
        try:
            self.config_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        except OSError:
            pass

    def _open_discord_settings(self) -> None:
        DiscordSettingsDialog(self.root, self.discord_settings, self._apply_discord_settings)

    def _apply_discord_settings(self, new_settings: dict[str, object]) -> None:
        self.discord_settings = new_settings
        self._save_config()
        self._refresh_mini_bar(force_rpc=True)

    def _toggle_format(self) -> None:
        self.use_24h = not self.use_24h
        self._save_config()
        self.theme_canvas.set_format(self.use_24h)
        self._refresh_all_times()

    def _toggle_pin(self, code: str) -> None:
        if code in self.pinned_codes:
            self.pinned_codes.remove(code)
        else:
            self.pinned_codes.append(code)
        self._save_config()
        self._refresh_list(reset_scroll=False)

    def _set_mini_country(self, code: str) -> None:
        self.mini_code = code
        self._save_config()
        self._refresh_list(reset_scroll=False)
        self._refresh_mini_bar()

    def _cycle_tz(self, code: str) -> None:
        entry = self.entry_map[code]
        if len(entry.timezones) <= 1:
            return
        idx = entry.timezones.index(entry.selected_tz)
        entry.selected_tz = entry.timezones[(idx + 1) % len(entry.timezones)]
        self._save_config()
        self._refresh_list(reset_scroll=False)

    def _cycle_mini(self, step: int) -> None:
        choices = ["LOCAL"] + [c for c in self.pinned_codes if c in self.entry_map]
        if self.mini_code not in choices:
            choices.append(self.mini_code)
        idx = choices.index(self.mini_code)
        self.mini_code = choices[(idx + step) % len(choices)]
        self._save_config()
        self._refresh_mini_bar()

    def _refresh_list(self, reset_scroll: bool) -> None:
        query = self.theme_canvas.search_var.get().strip().lower()
        items: list[ListItem] = []

        if query:
            matches = [e for e in self.entries if query in e.search_blob]
            matches.sort(key=lambda e: (not e.name.lower().startswith(query), e.name.lower()))
            items.append(ListItem(kind="header", title=f"SEARCH RESULTS ({len(matches)})"))
            for e in matches:
                items.append(ListItem(kind="country", entry=e))
        else:
            pinned_entries = [
                self.entry_map[c] for c in self.pinned_codes if c in self.entry_map
            ]
            if pinned_entries:
                items.append(ListItem(kind="header", title=f"📌  PINNED COUNTRIES ({len(pinned_entries)})"))
                for e in pinned_entries:
                    items.append(ListItem(kind="country", entry=e))

            items.append(ListItem(kind="header", title=f"ALL COUNTRIES ({len(self.entries)})"))
            for e in self.entries:
                items.append(ListItem(kind="country", entry=e))

        self.theme_canvas.set_data(
            items=items,
            pinned_codes=self.pinned_codes,
            mini_code=self.mini_code,
            use_24h=self.use_24h,
            reset_scroll=reset_scroll,
        )

    def _refresh_all_times(self) -> None:
        local_time, _, _ = format_tz_time(None, self.use_24h)
        self.theme_canvas.set_local_time(local_time)

        if not self._is_mini:
            self.theme_canvas.update_times_only()

        self._refresh_mini_bar()

    def _refresh_mini_bar(self, force_rpc: bool = False) -> None:
        if self.mini_code == "LOCAL":
            time_str, meta_str, is_day = format_tz_time(None, self.use_24h)
            label = "Local"
        else:
            entry = self.entry_map.get(self.mini_code)
            if entry:
                time_str, meta_str, is_day = format_tz_time(entry.selected_tz, self.use_24h)
                label = f"{entry.name}"
            else:
                time_str, meta_str, is_day = format_tz_time(None, self.use_24h)
                label = "Local"

        icon = "☀" if is_day else "☾"
        self.mini_bar.update_clock(f"{icon} {label}", time_str)
        if hasattr(self, "discord_rpc"):
            ds = self.discord_settings
            if ds.get("mode") == "custom":
                repl = {"country": label, "time": time_str, "date": meta_str}
                details = str(ds.get("details", "{country} · {time}"))
                state = str(ds.get("state", "{date} | World Clock"))
                for k, v in repl.items():
                    details = details.replace(f"{{{k}}}", v)
                    state = state.replace(f"{{{k}}}", v)
            else:
                mode_lbl = "Top Mini-Bar" if self._is_mini else "World Clock (247 Countries)"
                details = f"{label} · {time_str}"
                state = f"{meta_str} | {mode_lbl}"

            self.discord_rpc.update(
                details=details,
                state=state,
                enabled=bool(ds.get("enabled", True)),
                show_timer=bool(ds.get("show_timer", True)),
                large_image=str(ds.get("large_image", "avo_logo")),
                large_text=str(ds.get("large_text", "Avo — World Clock")),
                timer_offset_sec=parse_timer_offset(str(ds.get("timer_offset", "00:00"))),
                key=f"{self.mini_code}:{self._is_mini}:{self.use_24h}:{ds.get('mode')}",
                force=force_rpc,
            )

    def _on_window_unmap(self, event: tk.Event) -> None:
        if event.widget is self.root and not self._is_mini:
            if self.root.state() == "iconic":
                self.enter_mini_mode()

    def enter_mini_mode(self) -> None:
        if self._is_mini:
            return
        self._is_mini = True
        self.root.withdraw()
        self._refresh_mini_bar()
        self.mini_bar.show_at_top()

    def restore_from_mini(self) -> None:
        if not self._is_mini:
            return
        self._is_mini = False
        self.mini_bar.withdraw()
        self.root.deiconify()
        self.root.state("normal")
        self.root.lift()
        self.root.focus_force()
        self._refresh_all_times()

    def _tick(self) -> None:
        self._refresh_all_times()
        self.root.after(1000, self._tick)

    def _quit_app(self) -> None:
        if hasattr(self, "discord_rpc"):
            self.discord_rpc.stop()
        self._save_config()
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()


if __name__ == "__main__":
    AvoApp().run()
