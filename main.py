"""
Nova - ein moderner, komplett lokaler Musikplayer.

Einfach starten mit:
    python main.pyw

Fehlende Pakete (customtkinter, pygame, mutagen, numpy, Pillow) werden beim
ersten Start automatisch per pip installiert - dafuer musst du nichts
manuell machen.

Beim ersten Start werden zwei Ordner neben dieser Datei angelegt:
    music/      -> hier deine .mp3-Dateien reinlegen
    playlists/  -> hier werden Playlists automatisch als .json gespeichert

App-Name, App-Symbol, Akzentfarbe, Eckenradius, das "Jetzt läuft"-Panel und
vieles mehr lassen sich in den Einstellungen (Zahnrad-Button) frei anpassen.

Zufallswiedergabe: Der 🔀-Button mischt die aktuelle Abspielliste (ohne
direkte Wiederholungen), bis alle Titel einmal dran waren.

Cover-Anzeige: Eingebettete Cover (ID3-APIC) werden automatisch im
"Jetzt läuft"-Panel angezeigt, falls vorhanden - abschaltbar in den
Einstellungen.

Tastenkuerzel (abschaltbar in den Einstellungen): Leertaste = Play/Pause,
N = naechster Titel, P = vorheriger Titel, S = Zufallswiedergabe,
R = Wiederholen, M = Stumm, J/L = 10s zurueck/vor.

Terminal-Logs: einfache Logzeilen fuer "Jetzt laeuft: X", defekte MP3s usw.
erscheinen direkt im Terminal, aus dem das Skript gestartet wurde.

Hinweis: Eine Funktion wurde bewusst NICHT eingebaut - das Senden von
IP-/MAC-Adresse o.ae. an einen Discord-Webhook. Das ist genau das Muster,
das in Stealer-/Tracker-Malware verwendet wird, um Nutzer heimlich zu
identifizieren, und das unterstuetze ich nicht.
"""

import os
import sys
import io
import json
import time
import random
import subprocess
import importlib

# ---------------------------------------------------------------------------
# Automatische Installation fehlender Pakete
# ---------------------------------------------------------------------------

REQUIRED_PACKAGES = {
    "customtkinter": "customtkinter",
    "pygame": "pygame",
    "mutagen": "mutagen",
    "numpy": "numpy",
    "PIL": "Pillow",
}


def ensure_packages():
    missing = []
    for module_name, pip_name in REQUIRED_PACKAGES.items():
        try:
            importlib.import_module(module_name)
        except ImportError:
            missing.append(pip_name)

    if missing:
        print(f"Installiere fehlende Pakete: {', '.join(missing)} ...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", *missing])
        print("Installation abgeschlossen.")


ensure_packages()

import tkinter as tk
from tkinter import ttk, simpledialog, filedialog, colorchooser, messagebox
import customtkinter as ctk
import pygame
import numpy as np
from mutagen.mp3 import MP3
from mutagen.id3 import ID3
from PIL import Image, ImageDraw, ImageTk, ImageOps

# ---------------------------------------------------------------------------
# Pfade & Einstellungen
# ---------------------------------------------------------------------------

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_MUSIC_DIR = os.path.join(BASE_DIR, "music")
PLAYLIST_DIR = os.path.join(BASE_DIR, "playlists")
SETTINGS_PATH = os.path.join(BASE_DIR, "settings.json")
DEFAULT_ICON_PATH = os.path.join(BASE_DIR, "app_icon.png")

os.makedirs(DEFAULT_MUSIC_DIR, exist_ok=True)
os.makedirs(PLAYLIST_DIR, exist_ok=True)


def ensure_default_icon():
    """Erzeugt beim allerersten Start ein einfaches Standard-App-Symbol
    (abgerundetes Quadrat mit Play-Dreieck), falls noch keines existiert."""
    if os.path.exists(DEFAULT_ICON_PATH):
        return
    try:
        img = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        draw.rounded_rectangle([6, 6, 250, 250], radius=64, fill=(139, 92, 246, 255))
        draw.polygon([(96, 76), (96, 180), (188, 128)], fill=(15, 15, 20, 255))
        img.save(DEFAULT_ICON_PATH)
    except Exception:
        pass


ensure_default_icon()

DEFAULT_SETTINGS = {
    "app_name": "Nova",
    "app_icon_path": "",
    "volume": 0.7,
    "repeat_mode": "off",   # "off", "context" (Playlist/Bibliothek wiederholen) oder "track" (Song wiederholen)
    "shuffle_mode": False,
    "music_dir": DEFAULT_MUSIC_DIR,
    "agc_enabled": False,
    "agc_target_db": -15.0,
    "logo_path": "",
    "accent_color": "#8B5CF6",
    "corner_radius": 14,
    "compact_rows": False,
    "show_track_numbers": True,
    "show_now_playing_panel": True,
    "sort_mode": "default",   # "default", "name", "duration"
    "remember_last_view": False,
    "last_view_mode": "library",
    "last_playlist": "",
    "log_to_file": False,
    "window_geometry": "1300x780",
    "autoplay_next": True,
    "confirm_remove_from_playlist": True,
    "show_album_art": True,
    "always_on_top": False,
    "enable_keyboard_shortcuts": True,
    "double_click_to_play": False,
    "seek_step_seconds": 10,
}

ACCENT_PRESETS = [
    ("#8B5CF6", "Violett"),
    ("#22D3EE", "Cyan"),
    ("#F472B6", "Pink"),
    ("#FB923C", "Orange"),
    ("#34D399", "Grün"),
    ("#F87171", "Rot"),
]

SORT_MODE_LABELS = {
    "default": "Standard (Reihenfolge)",
    "name": "Name (A-Z)",
    "duration": "Dauer",
}
SORT_LABEL_TO_MODE = {v: k for k, v in SORT_MODE_LABELS.items()}


def load_settings():
    if os.path.exists(SETTINGS_PATH):
        try:
            with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            merged = DEFAULT_SETTINGS.copy()
            merged.update(data)
            return merged
        except Exception:
            pass
    return DEFAULT_SETTINGS.copy()


def save_settings(settings):
    try:
        with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
            json.dump(settings, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


LOG_TO_FILE = False
LOG_FILE_PATH = os.path.join(BASE_DIR, "player.log")


def log(message, level="INFO"):
    """Einfaches Terminal-Logging, z.B. 'Jetzt laeuft: X' oder Fehler bei
    defekten MP3s. Wenn in den Einstellungen aktiviert, wird zusaetzlich in
    player.log geschrieben."""
    timestamp = time.strftime("%H:%M:%S")
    line = f"[{timestamp}] [{level}] {message}"
    print(line)
    if LOG_TO_FILE:
        try:
            with open(LOG_FILE_PATH, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Farbschema (dunkel, modern, per Akzentfarbe individualisierbar)
# ---------------------------------------------------------------------------

BG_MAIN = "#0E0E13"
BG_SIDEBAR = "#08080C"
BG_PANEL = "#121218"
BG_ROW_ALT = "#17171F"
BG_HOVER = "#22222E"
ACCENT = "#8B5CF6"
ACCENT_HOVER = "#a479f9"


def lighten_color(hex_color, amount=0.15):
    """Hellt eine Hex-Farbe etwas auf, fuer den Hover-Zustand von ACCENT."""
    try:
        hex_color = hex_color.lstrip("#")
        r, g, b = int(hex_color[0:2], 16), int(hex_color[2:4], 16), int(hex_color[4:6], 16)
        r = min(255, int(r + (255 - r) * amount))
        g = min(255, int(g + (255 - g) * amount))
        b = min(255, int(b + (255 - b) * amount))
        return f"#{r:02x}{g:02x}{b:02x}"
    except Exception:
        return hex_color
TEXT_WHITE = "#FFFFFF"
TEXT_GRAY = "#9A9AA6"

ctk.set_appearance_mode("dark")


# ---------------------------------------------------------------------------
# Daten & Player-Logik
# ---------------------------------------------------------------------------

class Track:
    def __init__(self, path):
        self.path = path
        self.title = os.path.splitext(os.path.basename(path))[0]
        try:
            self.duration = MP3(path).info.length
        except Exception as e:
            self.duration = 0.0
            log(f"MP3 defekt oder Metadaten nicht lesbar: {path} ({e})", level="WARNING")


def format_time(seconds):
    seconds = max(0, int(seconds))
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


def format_library_summary(tracks):
    total = int(sum(t.duration for t in tracks))
    hours, rem = divmod(total, 3600)
    minutes, _ = divmod(rem, 60)
    duration_txt = f"{hours} Std {minutes} Min" if hours else f"{minutes} Min"
    n = len(tracks)
    word = "Song" if n == 1 else "Songs"
    return f"{n} {word} · {duration_txt}"


def split_display_title(title):
    """Zerlegt einen Dateinamen wie 'Artist - Songtitel' in (Artist, Titel)
    fuers 'Jetzt laeuft'-Panel. Rein kosmetisch, aendert nichts an der
    gespeicherten Playlist/Datei."""
    if " - " in title:
        artist, rest = title.split(" - ", 1)
        artist, rest = artist.strip(), rest.strip()
        if artist and rest:
            return artist, rest
    return "", title


def load_cover_image(path):
    """Liest ein eingebettetes Cover (ID3-APIC-Frame) aus einer MP3, falls
    vorhanden. Gibt None zurueck, wenn kein Cover eingebettet ist oder die
    Datei keine lesbaren ID3-Tags hat."""
    try:
        tags = ID3(path)
        for key in tags.keys():
            if key.startswith("APIC"):
                return Image.open(io.BytesIO(tags[key].data))
    except Exception:
        pass
    return None


def fit_square(img, size):
    try:
        return ImageOps.fit(img.convert("RGB"), (size, size), method=Image.LANCZOS)
    except Exception:
        return img


class PlaylistManager:
    def __init__(self):
        self.playlists = {}  # name -> Liste von Dateipfaden
        self.load_all()

    def load_all(self):
        self.playlists.clear()
        for fn in os.listdir(PLAYLIST_DIR):
            if fn.endswith(".json"):
                try:
                    with open(os.path.join(PLAYLIST_DIR, fn), "r", encoding="utf-8") as f:
                        data = json.load(f)
                    self.playlists[data["name"]] = data.get("tracks", [])
                except Exception:
                    pass

    def _safe_filename(self, name):
        return "".join(c for c in name if c.isalnum() or c in " _-").strip() or "playlist"

    def save(self, name):
        path = os.path.join(PLAYLIST_DIR, f"{self._safe_filename(name)}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"name": name, "tracks": self.playlists[name]}, f, ensure_ascii=False, indent=2)

    def create(self, name):
        if name and name not in self.playlists:
            self.playlists[name] = []
            self.save(name)

    def add_track(self, playlist_name, track_path):
        if track_path not in self.playlists[playlist_name]:
            self.playlists[playlist_name].append(track_path)
            self.save(playlist_name)

    def remove_track(self, playlist_name, track_path):
        if track_path in self.playlists[playlist_name]:
            self.playlists[playlist_name].remove(track_path)
            self.save(playlist_name)


class Player:
    """Uebernimmt die Wiedergabe ueber pygame.mixer.Sound + Channel (statt des
    music-Streaming-Moduls), weil wir fuer die automatische Lautstaerke-
    Anpassung (AGC) Zugriff auf die rohen Samples brauchen. Haelt selbst Buch
    ueber die aktuelle Position, da pygame das nach einem Seek nicht
    zuverlaessig liefert."""

    def __init__(self, initial_volume=0.7):
        pygame.mixer.init()
        self.channel = pygame.mixer.Channel(0)

        self.current_track = None
        self.sound = None

        self.is_playing = False
        self.start_offset = 0.0
        self.start_time = 0.0
        self.paused_at = 0.0

        self.volume = initial_volume

        # ---- Beta: automatische Lautstaerke-Anpassung (AGC) ----
        # Misst ein grobes RMS-basiertes dBFS-Profil des Tracks (kein echtes
        # LUFS-Loudness-Verfahren, nur eine einfache Naeherung) und regelt die
        # Kanal-Lautstaerke waehrend der Wiedergabe live nach, um ein
        # Ziel-dBFS zu treffen.
        self.agc_enabled = False
        self.agc_target_db = -15.0
        self.loudness_window = 0.5     # Sekunden pro Analyse-Fenster
        self.loudness_db = None        # numpy-Array, ein Wert pro Fenster
        self._agc_gain = 1.0
        self.last_measured_db = None

    def set_volume(self, value):
        self.volume = max(0.0, min(1.0, value))
        if not self.agc_enabled:
            self._apply_volume(self.volume)

    def _apply_volume(self, linear_value):
        self.channel.set_volume(max(0.0, min(1.0, linear_value)))

    def _analyze_loudness(self):
        """Berechnet das dBFS-Profil des aktuell in self.sound geladenen
        (vollstaendigen, ungeschnittenen) Tracks."""
        try:
            init = pygame.mixer.get_init()
            sample_rate = init[0] if init else 44100
            n_channels = init[2] if init and len(init) > 2 else 2

            raw = self.sound.get_raw()
            data = np.frombuffer(raw, dtype=np.int16)

            if n_channels > 1:
                usable = (len(data) // n_channels) * n_channels
                data = data[:usable].reshape(-1, n_channels).mean(axis=1)

            window_samples = max(1, int(self.loudness_window * sample_rate))
            n_windows = len(data) // window_samples

            if n_windows < 1:
                self.loudness_db = np.array([-30.0])
                return

            trimmed = data[:n_windows * window_samples].reshape(n_windows, window_samples)
            rms = np.sqrt(np.mean(trimmed.astype(np.float64) ** 2, axis=1))
            self.loudness_db = 20 * np.log10(np.maximum(rms, 1.0) / 32768.0)
        except Exception:
            self.loudness_db = None

    def _slice_from_offset(self, offset_seconds):
        """Schneidet self.sound (vollstaendiger Track) auf den Bereich ab
        offset_seconds zu, fuers Seeken."""
        try:
            init = pygame.mixer.get_init()
            sr = init[0] if init else 44100
            ch = init[2] if init and len(init) > 2 else 2

            raw = self.sound.get_raw()
            data = np.frombuffer(raw, dtype=np.int16)

            start_sample = int(offset_seconds * sr) * ch
            sliced = data[start_sample:]
            if len(sliced) > 0:
                self.sound = pygame.mixer.Sound(buffer=sliced.tobytes())
        except Exception:
            pass

    def play(self, track, start=0.0):
        try:
            sound = pygame.mixer.Sound(track.path)
        except Exception as e:
            log(f"MP3 ist beschädigt oder kann nicht geladen werden: {track.path} ({e})", level="ERROR")
            self.current_track = None
            self.is_playing = False
            return False

        self.current_track = track
        self.sound = sound

        self._analyze_loudness()  # auf Basis des vollstaendigen, ungeschnittenen Tracks

        if start > 0.0:
            self._slice_from_offset(start)

        self._agc_gain = 1.0
        self.channel.play(self.sound)
        self._apply_volume(self.volume)

        self.start_offset = start
        self.start_time = time.time()
        self.is_playing = True

        if start == 0.0:
            log(f"Jetzt läuft: {track.title}")

        return True

    def pause(self):
        if self.is_playing:
            self.channel.pause()
            self.paused_at = self.get_position()
            self.is_playing = False

    def resume(self):
        if not self.is_playing and self.current_track:
            self.channel.unpause()
            self.start_offset = self.paused_at
            self.start_time = time.time()
            self.is_playing = True

    def seek(self, seconds):
        if self.current_track:
            seconds = max(0.0, min(seconds, self.current_track.duration))
            was_playing = self.is_playing
            self.play(self.current_track, start=seconds)
            if not was_playing:
                self.pause()

    def get_position(self):
        if not self.current_track:
            return 0.0
        if self.is_playing:
            return min(self.start_offset + (time.time() - self.start_time), self.current_track.duration)
        return self.paused_at

    def is_finished(self):
        return self.current_track is not None and self.is_playing and not self.channel.get_busy()

    def update_agc(self):
        """Regelmaessig aufrufen waehrend der Wiedergabe (Beta-Feature): passt
        die Kanal-Lautstaerke live an das Ziel-dBFS an."""
        if not self.agc_enabled or self.loudness_db is None or not self.is_playing:
            return

        pos = self.get_position()
        idx = int(pos / self.loudness_window)
        idx = max(0, min(idx, len(self.loudness_db) - 1))
        measured_db = float(self.loudness_db[idx])
        self.last_measured_db = measured_db

        gain_db = self.agc_target_db - measured_db
        target_gain = 10 ** (gain_db / 20)
        target_gain = max(0.2, min(target_gain, 4.0))  # Begrenzung gegen Extremwerte

        # sanft angleichen statt harter Spruenge
        self._agc_gain += (target_gain - self._agc_gain) * 0.15

        self._apply_volume(self.volume * self._agc_gain)


# ---------------------------------------------------------------------------
# UI
# ---------------------------------------------------------------------------

class SettingsDialog(ctk.CTkToplevel):
    def __init__(self, app):
        super().__init__(app.root)
        self.app = app
        self.title("Einstellungen")
        self.geometry("560x680")
        self.configure(fg_color=BG_MAIN)
        self.resizable(False, False)
        self.grab_set()  # modal

        ctk.CTkLabel(self, text="Einstellungen", font=("Segoe UI", 18, "bold"),
                     text_color=TEXT_WHITE).pack(anchor="w", padx=20, pady=(20, 10))

        self.tabview = ctk.CTkTabview(self, fg_color=BG_MAIN, segmented_button_fg_color=BG_HOVER,
                                       segmented_button_selected_color=ACCENT,
                                       segmented_button_selected_hover_color=ACCENT_HOVER,
                                       segmented_button_unselected_color=BG_HOVER,
                                       text_color=TEXT_WHITE)
        self.tabview.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        tab_names = ["Wiedergabe", "Bibliothek", "Aussehen", "Verhalten", "Diagnose"]
        for name in tab_names:
            self.tabview.add(name)

        self._build_playback_tab(self.tabview.tab("Wiedergabe"))
        self._build_library_tab(self.tabview.tab("Bibliothek"))
        self._build_appearance_tab(self.tabview.tab("Aussehen"))
        self._build_behavior_tab(self.tabview.tab("Verhalten"))
        self._build_diagnostics_tab(self.tabview.tab("Diagnose"))

        # Buttons
        btn_row = ctk.CTkFrame(self, fg_color="transparent")
        btn_row.pack(fill="x", padx=20, pady=(0, 20))
        ctk.CTkButton(btn_row, text="Abbrechen", fg_color=BG_HOVER, hover_color=BG_MAIN,
                      command=self.destroy).pack(side="left")
        ctk.CTkButton(btn_row, text="Speichern", fg_color=ACCENT, hover_color=ACCENT_HOVER,
                      text_color="black", command=self.save).pack(side="right")

    @staticmethod
    def _section(parent, title):
        ctk.CTkLabel(parent, text=title, text_color=TEXT_GRAY,
                     font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=10, pady=(16, 4))
        ctk.CTkFrame(parent, fg_color=BG_HOVER, height=1).pack(fill="x", padx=10, pady=(0, 8))

    # ---- Tab: Wiedergabe ----

    def _build_playback_tab(self, tab):
        body = ctk.CTkScrollableFrame(tab, fg_color=BG_MAIN, scrollbar_button_color=BG_HOVER)
        body.pack(fill="both", expand=True)

        self._section(body, "LAUTSTÄRKE")
        ctk.CTkLabel(body, text="Standard-Lautstärke beim Start", text_color=TEXT_WHITE,
                     font=("Segoe UI", 11)).pack(anchor="w", padx=10)
        self.volume_var = tk.DoubleVar(value=self.app.settings["volume"])
        ctk.CTkSlider(body, from_=0, to=1, variable=self.volume_var, progress_color=ACCENT,
                      button_color=ACCENT, button_hover_color=ACCENT_HOVER).pack(fill="x", padx=10, pady=(5, 15))

        self._section(body, "ABLAUF")
        self.autoplay_var = tk.BooleanVar(value=self.app.settings.get("autoplay_next", True))
        ctk.CTkSwitch(body, text="Automatisch nächsten Titel abspielen", variable=self.autoplay_var,
                      progress_color=ACCENT, text_color=TEXT_WHITE, font=("Segoe UI", 11)).pack(anchor="w", padx=10, pady=6)

        seek_row = ctk.CTkFrame(body, fg_color="transparent")
        seek_row.pack(fill="x", padx=10, pady=(4, 10))
        ctk.CTkLabel(seek_row, text="Sprung bei J / L (Sekunden):", text_color=TEXT_WHITE,
                     font=("Segoe UI", 11)).pack(side="left")
        self.seek_step_var = tk.StringVar(value=str(self.app.settings.get("seek_step_seconds", 10)))
        ctk.CTkOptionMenu(seek_row, values=["5", "10", "15", "30"], variable=self.seek_step_var,
                          fg_color=BG_HOVER, button_color=BG_HOVER, button_hover_color=BG_MAIN,
                          text_color=TEXT_WHITE, width=80).pack(side="right")

        self._section(body, "BETA: AUTOMATISCHE LAUTSTÄRKE-ANPASSUNG")
        ctk.CTkLabel(body, text="Grobe RMS-Näherung, kein echter Loudness-Standard.\n"
                                 "Regelt live nach, damit Songs ähnlich laut klingen.",
                     text_color=TEXT_GRAY, font=("Segoe UI", 9), justify="left").pack(anchor="w", padx=10)

        self.agc_var = tk.BooleanVar(value=self.app.settings["agc_enabled"])
        ctk.CTkSwitch(body, text="Aktivieren", variable=self.agc_var, progress_color=ACCENT,
                      text_color=TEXT_WHITE, font=("Segoe UI", 11)).pack(anchor="w", padx=10, pady=(8, 4))

        target_row = ctk.CTkFrame(body, fg_color="transparent")
        target_row.pack(fill="x", padx=10, pady=(0, 10))
        ctk.CTkLabel(target_row, text="Ziel-dBFS:", text_color=TEXT_WHITE,
                     font=("Segoe UI", 10)).pack(side="left")
        self.agc_target_var = tk.DoubleVar(value=self.app.settings["agc_target_db"])
        self.agc_value_label = ctk.CTkLabel(target_row, text=f"{self.app.settings['agc_target_db']:.0f} dB",
                                             text_color=ACCENT, font=("Segoe UI", 10, "bold"))
        self.agc_value_label.pack(side="right")
        ctk.CTkSlider(target_row, from_=-30, to=0, variable=self.agc_target_var, progress_color=ACCENT,
                      button_color=ACCENT, button_hover_color=ACCENT_HOVER,
                      command=self._on_agc_slider).pack(side="left", fill="x", expand=True, padx=10)

    # ---- Tab: Bibliothek ----

    def _build_library_tab(self, tab):
        body = ctk.CTkScrollableFrame(tab, fg_color=BG_MAIN, scrollbar_button_color=BG_HOVER)
        body.pack(fill="both", expand=True)

        self._section(body, "MUSIK-ORDNER")
        ctk.CTkLabel(body, text="Musik-Ordner", text_color=TEXT_WHITE,
                     font=("Segoe UI", 11)).pack(anchor="w", padx=10)
        self.music_dir_var = tk.StringVar(value=self.app.settings["music_dir"])
        path_row = ctk.CTkFrame(body, fg_color="transparent")
        path_row.pack(fill="x", padx=10, pady=(5, 12))
        ctk.CTkLabel(path_row, textvariable=self.music_dir_var, text_color=TEXT_GRAY,
                     font=("Segoe UI", 9), anchor="w").pack(side="left", fill="x", expand=True)
        ctk.CTkButton(path_row, text="Ändern...", width=90, fg_color=BG_HOVER,
                       hover_color=BG_MAIN, command=self.choose_folder).pack(side="right")

        self._section(body, "SORTIERUNG")
        self.sort_var = tk.StringVar(value=SORT_MODE_LABELS.get(self.app.settings.get("sort_mode", "default")))
        ctk.CTkOptionMenu(body, values=list(SORT_MODE_LABELS.values()), variable=self.sort_var,
                          fg_color=BG_HOVER, button_color=BG_HOVER, button_hover_color=BG_MAIN,
                          text_color=TEXT_WHITE).pack(anchor="w", padx=10, pady=(0, 12))

        self._section(body, "ANSICHT")
        self.remember_view_var = tk.BooleanVar(value=self.app.settings.get("remember_last_view", False))
        ctk.CTkSwitch(body, text="Letzte Ansicht beim Start wiederherstellen", variable=self.remember_view_var,
                      progress_color=ACCENT, text_color=TEXT_WHITE, font=("Segoe UI", 11)).pack(anchor="w", padx=10, pady=6)

    # ---- Tab: Aussehen ----

    def _build_appearance_tab(self, tab):
        body = ctk.CTkScrollableFrame(tab, fg_color=BG_MAIN, scrollbar_button_color=BG_HOVER)
        body.pack(fill="both", expand=True)

        self._section(body, "APP-NAME")
        self.app_name_var = tk.StringVar(value=self.app.settings.get("app_name", "Nova"))
        ctk.CTkEntry(body, textvariable=self.app_name_var, fg_color=BG_HOVER, border_width=0,
                     text_color=TEXT_WHITE).pack(fill="x", padx=10, pady=(5, 12))

        self._section(body, "APP-SYMBOL (TASKLEISTE)")
        self._icon_path = self.app.settings.get("app_icon_path", "")
        self.icon_path_display = tk.StringVar(value=self._icon_path if self._icon_path else "Standard-Symbol")
        icon_row = ctk.CTkFrame(body, fg_color="transparent")
        icon_row.pack(fill="x", padx=10, pady=(5, 12))
        ctk.CTkLabel(icon_row, textvariable=self.icon_path_display, text_color=TEXT_GRAY,
                     font=("Segoe UI", 9), anchor="w").pack(side="left", fill="x", expand=True)
        ctk.CTkButton(icon_row, text="Wählen...", width=90, fg_color=BG_HOVER,
                       hover_color=BG_MAIN, command=self.choose_icon).pack(side="right")
        ctk.CTkButton(body, text="Zurück auf Standard-Symbol", fg_color=BG_HOVER, hover_color=BG_MAIN,
                      text_color=TEXT_WHITE, command=self.reset_icon).pack(anchor="w", padx=10, pady=(0, 12))

        self._section(body, "SIDEBAR-LOGO (PNG, optional)")
        self._logo_path = self.app.settings.get("logo_path", "")
        self.logo_path_display = tk.StringVar(value=self._logo_path if self._logo_path else "Kein Logo gesetzt")
        logo_row = ctk.CTkFrame(body, fg_color="transparent")
        logo_row.pack(fill="x", padx=10, pady=(5, 12))
        ctk.CTkLabel(logo_row, textvariable=self.logo_path_display, text_color=TEXT_GRAY,
                     font=("Segoe UI", 9), anchor="w").pack(side="left", fill="x", expand=True)
        ctk.CTkButton(logo_row, text="Wählen...", width=90, fg_color=BG_HOVER,
                       hover_color=BG_MAIN, command=self.choose_logo).pack(side="right")

        self._section(body, "AKZENTFARBE")
        self._accent_color = self.app.settings.get("accent_color", ACCENT)

        preset_row = ctk.CTkFrame(body, fg_color="transparent")
        preset_row.pack(fill="x", padx=10, pady=(0, 8))
        for color, label in ACCENT_PRESETS:
            ctk.CTkButton(preset_row, text="", width=30, height=30, corner_radius=8,
                          fg_color=color, hover_color=color, border_width=0,
                          command=lambda c=color: self._pick_preset(c)).pack(side="left", padx=4)

        accent_row = ctk.CTkFrame(body, fg_color="transparent")
        accent_row.pack(fill="x", padx=10, pady=(0, 12))
        ctk.CTkLabel(accent_row, text="Eigene Farbe", text_color=TEXT_WHITE,
                     font=("Segoe UI", 11)).pack(side="left")
        self.accent_preview = ctk.CTkButton(accent_row, text="", width=36, height=26, corner_radius=6,
                                             fg_color=self._accent_color, hover_color=self._accent_color,
                                             command=self.choose_accent_color)
        self.accent_preview.pack(side="right")

        self._section(body, "FORM")
        radius_row = ctk.CTkFrame(body, fg_color="transparent")
        radius_row.pack(fill="x", padx=10, pady=(0, 12))
        ctk.CTkLabel(radius_row, text="Eckenradius:", text_color=TEXT_WHITE,
                     font=("Segoe UI", 10)).pack(side="left")
        self.radius_var = tk.IntVar(value=self.app.settings.get("corner_radius", 14))
        self.radius_value_label = ctk.CTkLabel(radius_row, text=str(self.radius_var.get()),
                                                text_color=ACCENT, font=("Segoe UI", 10, "bold"))
        self.radius_value_label.pack(side="right")
        ctk.CTkSlider(radius_row, from_=0, to=28, number_of_steps=28, variable=self.radius_var,
                      progress_color=ACCENT, button_color=ACCENT, button_hover_color=ACCENT_HOVER,
                      command=self._on_radius_slider).pack(side="left", fill="x", expand=True, padx=10)

        self._section(body, "LISTENANSICHT")
        self.compact_var = tk.BooleanVar(value=self.app.settings.get("compact_rows", False))
        ctk.CTkSwitch(body, text="Kompakte Listenansicht", variable=self.compact_var,
                      progress_color=ACCENT, text_color=TEXT_WHITE, font=("Segoe UI", 11)).pack(anchor="w", padx=10, pady=6)

        self.track_numbers_var = tk.BooleanVar(value=self.app.settings.get("show_track_numbers", True))
        ctk.CTkSwitch(body, text="Titelnummern anzeigen", variable=self.track_numbers_var,
                      progress_color=ACCENT, text_color=TEXT_WHITE, font=("Segoe UI", 11)).pack(anchor="w", padx=10, pady=6)

        self.album_art_var = tk.BooleanVar(value=self.app.settings.get("show_album_art", True))
        ctk.CTkSwitch(body, text="Cover im 'Jetzt läuft'-Panel anzeigen (aus MP3-Tags)", variable=self.album_art_var,
                      progress_color=ACCENT, text_color=TEXT_WHITE, font=("Segoe UI", 11)).pack(anchor="w", padx=10, pady=6)

        self.panel_var = tk.BooleanVar(value=self.app.settings.get("show_now_playing_panel", True))
        ctk.CTkSwitch(body, text="'Jetzt läuft'-Panel anzeigen", variable=self.panel_var,
                      progress_color=ACCENT, text_color=TEXT_WHITE, font=("Segoe UI", 11)).pack(anchor="w", padx=10, pady=6)

    def _pick_preset(self, color):
        self._accent_color = color
        self.accent_preview.configure(fg_color=color, hover_color=color)

    def _on_radius_slider(self, value):
        self.radius_value_label.configure(text=str(int(float(value))))

    def choose_icon(self):
        path = filedialog.askopenfilename(filetypes=[("Bilder", "*.png;*.ico;*.jpg;*.jpeg")], parent=self)
        if path:
            self._icon_path = path
            self.icon_path_display.set(path)

    def reset_icon(self):
        self._icon_path = ""
        self.icon_path_display.set("Standard-Symbol")

    # ---- Tab: Verhalten ----

    def _build_behavior_tab(self, tab):
        body = ctk.CTkScrollableFrame(tab, fg_color=BG_MAIN, scrollbar_button_color=BG_HOVER)
        body.pack(fill="both", expand=True)

        self._section(body, "WIEDERGABE-STEUERUNG")
        self.double_click_var = tk.BooleanVar(value=self.app.settings.get("double_click_to_play", False))
        ctk.CTkSwitch(body, text="Doppelklick zum Abspielen (statt einfacher Klick)", variable=self.double_click_var,
                      progress_color=ACCENT, text_color=TEXT_WHITE, font=("Segoe UI", 11)).pack(anchor="w", padx=10, pady=6)

        self._section(body, "PLAYLISTS")
        self.confirm_remove_var = tk.BooleanVar(value=self.app.settings.get("confirm_remove_from_playlist", True))
        ctk.CTkSwitch(body, text="Vor Entfernen aus einer Playlist bestätigen", variable=self.confirm_remove_var,
                      progress_color=ACCENT, text_color=TEXT_WHITE, font=("Segoe UI", 11)).pack(anchor="w", padx=10, pady=6)

        self._section(body, "FENSTER")
        self.always_on_top_var = tk.BooleanVar(value=self.app.settings.get("always_on_top", False))
        ctk.CTkSwitch(body, text="Fenster immer im Vordergrund", variable=self.always_on_top_var,
                      progress_color=ACCENT, text_color=TEXT_WHITE, font=("Segoe UI", 11)).pack(anchor="w", padx=10, pady=6)

        self._section(body, "TASTENKÜRZEL")
        self.shortcuts_var = tk.BooleanVar(value=self.app.settings.get("enable_keyboard_shortcuts", True))
        ctk.CTkSwitch(body, text="Tastenkürzel aktivieren", variable=self.shortcuts_var,
                      progress_color=ACCENT, text_color=TEXT_WHITE, font=("Segoe UI", 11)).pack(anchor="w", padx=10, pady=6)
        ctk.CTkLabel(body, text="Leertaste Play/Pause · N/P nächster/vorheriger Titel\n"
                                 "S Zufallswiedergabe · R Wiederholen · M Stumm · J/L Sprung",
                     text_color=TEXT_GRAY, font=("Segoe UI", 9), justify="left").pack(anchor="w", padx=10, pady=(0, 6))

    # ---- Tab: Diagnose ----

    def _build_diagnostics_tab(self, tab):
        body = ctk.CTkScrollableFrame(tab, fg_color=BG_MAIN, scrollbar_button_color=BG_HOVER)
        body.pack(fill="both", expand=True)

        self._section(body, "LOGGING")
        self.log_file_var = tk.BooleanVar(value=self.app.settings.get("log_to_file", False))
        ctk.CTkSwitch(body, text="Logs zusätzlich in player.log speichern", variable=self.log_file_var,
                      progress_color=ACCENT, text_color=TEXT_WHITE, font=("Segoe UI", 11)).pack(anchor="w", padx=10, pady=(0, 16))

        self._section(body, "PFADE")
        ctk.CTkLabel(body, text=f"Einstellungen: {SETTINGS_PATH}\nPlaylists: {PLAYLIST_DIR}",
                     text_color=TEXT_GRAY, font=("Segoe UI", 9), justify="left", wraplength=460).pack(anchor="w", padx=10, pady=(0, 12))

        self._section(body, "ZURÜCKSETZEN")
        ctk.CTkLabel(body, text="Setzt alle Einstellungen auf dieser Seite auf Standard zurück.\n"
                                 "Musik-Ordner und Fenstergröße bleiben erhalten.",
                     text_color=TEXT_GRAY, font=("Segoe UI", 9), justify="left").pack(anchor="w", padx=10, pady=(0, 8))
        ctk.CTkButton(body, text="Einstellungen zurücksetzen", fg_color="#c83c3c", hover_color="#e04b4b",
                      text_color="white", command=self.reset_defaults).pack(anchor="w", padx=10)

    # ---- Aktionen ----

    def choose_folder(self):
        folder = filedialog.askdirectory(initialdir=self.music_dir_var.get(), parent=self)
        if folder:
            self.music_dir_var.set(folder)

    def choose_logo(self):
        path = filedialog.askopenfilename(filetypes=[("PNG-Bilder", "*.png")], parent=self)
        if path:
            self._logo_path = path
            self.logo_path_display.set(path)

    def choose_accent_color(self):
        result = colorchooser.askcolor(color=self._accent_color, parent=self, title="Akzentfarbe wählen")
        if result and result[1]:
            self._accent_color = result[1]
            self.accent_preview.configure(fg_color=self._accent_color, hover_color=self._accent_color)

    def _on_agc_slider(self, value):
        self.agc_value_label.configure(text=f"{float(value):.0f} dB")

    def reset_defaults(self):
        if not messagebox.askyesno("Zurücksetzen",
                                    "Alle Einstellungen (außer Musik-Ordner und Fenstergröße) auf Standard "
                                    "zurücksetzen?", parent=self):
            return
        keep_music_dir = self.app.settings["music_dir"]
        keep_geometry = self.app.settings.get("window_geometry", "1300x780")
        self.app.settings = DEFAULT_SETTINGS.copy()
        self.app.settings["music_dir"] = keep_music_dir
        self.app.settings["window_geometry"] = keep_geometry
        save_settings(self.app.settings)
        self.destroy()
        self.app.apply_runtime_settings()
        self.app.rebuild_ui()

    def save(self):
        global ACCENT, ACCENT_HOVER

        s = self.app.settings
        s["app_name"] = self.app_name_var.get().strip() or "Nova"
        s["app_icon_path"] = self._icon_path
        s["volume"] = self.volume_var.get()
        s["autoplay_next"] = self.autoplay_var.get()
        s["seek_step_seconds"] = int(self.seek_step_var.get())
        s["agc_enabled"] = self.agc_var.get()
        s["agc_target_db"] = self.agc_target_var.get()
        s["sort_mode"] = SORT_LABEL_TO_MODE.get(self.sort_var.get(), "default")
        s["compact_rows"] = self.compact_var.get()
        s["show_track_numbers"] = self.track_numbers_var.get()
        s["show_album_art"] = self.album_art_var.get()
        s["show_now_playing_panel"] = self.panel_var.get()
        s["corner_radius"] = int(self.radius_var.get())
        s["remember_last_view"] = self.remember_view_var.get()
        s["log_to_file"] = self.log_file_var.get()
        s["confirm_remove_from_playlist"] = self.confirm_remove_var.get()
        s["always_on_top"] = self.always_on_top_var.get()
        s["enable_keyboard_shortcuts"] = self.shortcuts_var.get()
        s["double_click_to_play"] = self.double_click_var.get()

        old_music_dir = s["music_dir"]
        s["music_dir"] = self.music_dir_var.get()

        s["logo_path"] = self._logo_path
        s["accent_color"] = self._accent_color

        ACCENT = s["accent_color"]
        ACCENT_HOVER = lighten_color(ACCENT)

        save_settings(s)
        self.app.apply_runtime_settings()

        if s["music_dir"] != old_music_dir:
            os.makedirs(s["music_dir"], exist_ok=True)
            self.app.scan_library()

        self.destroy()
        self.app.rebuild_ui()


class App:
    def __init__(self, root):
        global ACCENT, ACCENT_HOVER, LOG_TO_FILE

        self.root = root

        self.settings = load_settings()
        os.makedirs(self.settings["music_dir"], exist_ok=True)

        root.title(self.settings.get("app_name", "Nova"))
        root.geometry(self.settings.get("window_geometry", "1300x780"))
        root.minsize(900, 560)
        root.configure(fg_color=BG_MAIN)
        root.protocol("WM_DELETE_WINDOW", self.on_close)

        ACCENT = self.settings.get("accent_color", ACCENT)
        ACCENT_HOVER = lighten_color(ACCENT)
        LOG_TO_FILE = self.settings.get("log_to_file", False)
        self.radius = int(self.settings.get("corner_radius", 14))

        self.player = Player(initial_volume=self.settings["volume"])
        self.player.agc_enabled = self.settings["agc_enabled"]
        self.player.agc_target_db = self.settings["agc_target_db"]
        self.pm = PlaylistManager()
        self.library = []
        self.scan_library()

        self.view_mode = "library"       # "library" oder "playlist"
        self.selected_playlist = None
        self.add_mode = False
        self.context_list = []           # aktuelle Abspielreihenfolge (Track-Objekte)
        self._user_seeking = False
        self.repeat_mode = self.settings.get("repeat_mode", "off")  # "off", "context", "track"
        self.shuffle_mode = self.settings.get("shuffle_mode", False)
        self._shuffle_bag = []
        self._shuffle_history = []
        self._shuffle_started = False
        self._pre_mute_volume = self.settings["volume"]
        self._cover_cache = {}
        self._icon_photo = None

        if self.settings.get("remember_last_view") and self.settings.get("last_view_mode") == "playlist":
            last_pl = self.settings.get("last_playlist", "")
            if last_pl in self.pm.playlists:
                self.view_mode = "playlist"
                self.selected_playlist = last_pl

        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", lambda *a: self.refresh_track_list())

        self.apply_window_icon()
        self._build_ui()
        self._bind_shortcuts()
        self.apply_runtime_settings()
        self._tick()

    # ---------- Laufzeit-Einstellungen ----------

    def apply_window_icon(self):
        path = self.settings.get("app_icon_path") or DEFAULT_ICON_PATH
        if not os.path.isfile(path):
            path = DEFAULT_ICON_PATH
        try:
            img = Image.open(path).convert("RGBA")
            self._icon_photo = ImageTk.PhotoImage(img)
            self.root.iconphoto(True, self._icon_photo)
        except Exception:
            pass

    def apply_runtime_settings(self):
        """Wendet Einstellungen an, die keinen kompletten UI-Neuaufbau
        brauchen (Lautstärke, AGC, Logging, Fenster immer im Vordergrund)."""
        global LOG_TO_FILE

        LOG_TO_FILE = self.settings.get("log_to_file", False)
        self.player.agc_enabled = self.settings.get("agc_enabled", False)
        self.player.agc_target_db = self.settings.get("agc_target_db", -15.0)
        self.player.set_volume(self.settings.get("volume", 0.7))
        self.apply_window_icon()
        try:
            self.root.attributes("-topmost", bool(self.settings.get("always_on_top", False)))
        except Exception:
            pass
        if hasattr(self, "volume_var"):
            self.volume_var.set(self.settings.get("volume", 0.7))
        if hasattr(self, "agc_var"):
            self.agc_var.set(self.settings.get("agc_enabled", False))
        if hasattr(self, "update_agc_label"):
            self.update_agc_label()

    # ---------- Daten ----------

    def scan_library(self):
        self.library = []
        music_dir = self.settings["music_dir"]
        if not os.path.isdir(music_dir):
            log(f"Musik-Ordner existiert nicht: {music_dir}", level="WARNING")
            return
        for fn in sorted(os.listdir(music_dir)):
            if fn.lower().endswith(".mp3"):
                self.library.append(Track(os.path.join(music_dir, fn)))
        log(f"Bibliothek aktualisiert: {len(self.library)} MP3(s) in {music_dir}")

    def find_track(self, path):
        for t in self.library:
            if t.path == path:
                return t
        return None

    def _sort_tracks(self, tracks):
        mode = self.settings.get("sort_mode", "default")
        if mode == "name":
            return sorted(tracks, key=lambda t: t.title.lower())
        if mode == "duration":
            return sorted(tracks, key=lambda t: t.duration)
        return tracks

    def _visible_library_tracks(self, query):
        tracks = [t for t in self.library if query in t.title.lower()]
        return self._sort_tracks(tracks)

    def _visible_playlist_tracks(self, name, query):
        paths = self.pm.playlists.get(name, [])
        tracks = [self.find_track(p) for p in paths]
        tracks = [t for t in tracks if t and query in t.title.lower()]
        return self._sort_tracks(tracks)

    def update_logo(self):
        for w in self.logo_frame.winfo_children():
            w.destroy()

        app_name = self.settings.get("app_name", "Nova")
        logo_path = self.settings.get("logo_path", "")
        if logo_path and os.path.isfile(logo_path):
            try:
                img = Image.open(logo_path)
                self._logo_image = ctk.CTkImage(light_image=img, dark_image=img, size=(28, 28))
                ctk.CTkLabel(self.logo_frame, image=self._logo_image, text=f"  {app_name}",
                             compound="left", text_color=ACCENT, font=("Segoe UI", 18, "bold")).pack(anchor="w")
                return
            except Exception as e:
                log(f"Logo konnte nicht geladen werden: {logo_path} ({e})", level="WARNING")

        ctk.CTkLabel(self.logo_frame, text=app_name, text_color=ACCENT,
                     font=("Segoe UI", 18, "bold")).pack(anchor="w")

    # ---------- UI Aufbau ----------

    def _build_ui(self):
        r = self.radius

        # ---- Sidebar (Navigation) ----
        self.sidebar = ctk.CTkFrame(self.root, width=230, fg_color=BG_SIDEBAR, corner_radius=0)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)

        self.logo_frame = ctk.CTkFrame(self.sidebar, fg_color=BG_SIDEBAR)
        self.logo_frame.pack(anchor="w", padx=18, pady=(20, 16), fill="x")
        self.update_logo()

        self.lib_btn = ctk.CTkButton(self.sidebar, text="🏠  Bibliothek", anchor="w", corner_radius=r,
                                      fg_color="transparent", hover_color=BG_HOVER, text_color=TEXT_WHITE,
                                      font=("Segoe UI", 13), height=38, command=self.show_library)
        self.lib_btn.pack(fill="x", padx=12, pady=(0, 2))

        refresh_btn = ctk.CTkButton(self.sidebar, text="⟳  Ordner aktualisieren", anchor="w",
                                     fg_color="transparent", hover_color=BG_HOVER, text_color=TEXT_GRAY,
                                     font=("Segoe UI", 10), corner_radius=r, command=self.on_refresh)
        refresh_btn.pack(fill="x", padx=12, pady=(0, 4))

        ctk.CTkLabel(self.sidebar, text="PLAYLISTS", text_color=TEXT_GRAY,
                     font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=20, pady=(18, 6))

        self.playlist_scroll = ctk.CTkScrollableFrame(self.sidebar, fg_color=BG_SIDEBAR,
                                                        scrollbar_button_color=BG_HOVER)
        self.playlist_scroll.pack(fill="both", expand=True, padx=8)

        bottom_col = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        bottom_col.pack(fill="x", side="bottom", padx=12, pady=12)

        ctk.CTkButton(bottom_col, text="+ Neue Playlist", corner_radius=r, fg_color=BG_HOVER, hover_color=BG_MAIN,
                      text_color=TEXT_WHITE, command=self.on_new_playlist).pack(fill="x", pady=(0, 6))

        settings_help_row = ctk.CTkFrame(bottom_col, fg_color="transparent")
        settings_help_row.pack(fill="x")
        ctk.CTkButton(settings_help_row, text="⚙ Einstellungen", corner_radius=r, fg_color=BG_HOVER, hover_color=BG_MAIN,
                      text_color=TEXT_WHITE, command=self.open_settings).pack(side="left", fill="x", expand=True, padx=(0, 4))
        ctk.CTkButton(settings_help_row, text="❓", width=36, corner_radius=r, fg_color=BG_HOVER, hover_color=BG_MAIN,
                      text_color=TEXT_WHITE, command=self.show_shortcuts_help).pack(side="left")

        # ---- Now-Playing-Panel (rechts) ----
        show_panel = self.settings.get("show_now_playing_panel", True)
        if show_panel:
            self._build_now_playing_panel(r)
        else:
            self.now_playing_panel = None

        # ---- Hauptbereich (Mitte) ----
        main = ctk.CTkFrame(self.root, fg_color=BG_MAIN, corner_radius=0)
        main.pack(side="left", fill="both", expand=True)

        topbar = ctk.CTkFrame(main, fg_color=BG_MAIN, height=64, corner_radius=0)
        topbar.pack(fill="x")
        topbar.pack_propagate(False)

        title_col = ctk.CTkFrame(topbar, fg_color="transparent")
        title_col.pack(side="left", padx=24)
        self.title_label = ctk.CTkLabel(title_col, text="Bibliothek", text_color=TEXT_WHITE,
                                         font=("Segoe UI", 19, "bold"), anchor="w")
        self.title_label.pack(anchor="w")
        self.count_label = ctk.CTkLabel(title_col, text="", text_color=TEXT_GRAY,
                                         font=("Segoe UI", 10), anchor="w")
        self.count_label.pack(anchor="w")

        self.panel_toggle_btn = ctk.CTkButton(topbar, text="🎚", width=40, corner_radius=r,
                                               fg_color=BG_HOVER if show_panel else "transparent",
                                               hover_color=BG_HOVER, text_color=TEXT_WHITE,
                                               command=self.toggle_now_playing_panel)
        self.panel_toggle_btn.pack(side="right", padx=(6, 24), pady=14)

        search_entry = ctk.CTkEntry(topbar, textvariable=self.search_var, placeholder_text="Suchen...",
                                     fg_color=BG_HOVER, border_width=0, corner_radius=r,
                                     text_color=TEXT_WHITE, width=240)
        search_entry.pack(side="right", padx=6, pady=12)
        self.search_entry = search_entry

        self.add_mode_btn = ctk.CTkButton(topbar, text="+ Songs hinzufügen", corner_radius=r, fg_color=BG_HOVER,
                                           hover_color=BG_MAIN, text_color=TEXT_WHITE, width=170,
                                           command=self.toggle_add_mode)
        # wird nur bei Playlist-Ansicht sichtbar (siehe show_playlist)

        # Track-Liste
        self.track_scroll = ctk.CTkScrollableFrame(main, fg_color=BG_MAIN,
                                                     scrollbar_button_color=BG_HOVER)
        self.track_scroll.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        if self.view_mode == "playlist" and self.selected_playlist in self.pm.playlists:
            self.show_playlist(self.selected_playlist)
        else:
            self.show_library()

        self.update_now_playing_cover()
        self._refresh_now_playing_labels()

    def _build_now_playing_panel(self, r):
        self.now_playing_panel = ctk.CTkFrame(self.root, width=320, fg_color=BG_PANEL, corner_radius=0)
        self.now_playing_panel.pack(side="right", fill="y")
        self.now_playing_panel.pack_propagate(False)

        inner = ctk.CTkFrame(self.now_playing_panel, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=26, pady=28)

        self.cover_big = ctk.CTkLabel(inner, text="🎵", width=240, height=240, corner_radius=r,
                                       fg_color=BG_HOVER, font=("Segoe UI", 52), text_color=TEXT_GRAY)
        self.cover_big.pack(pady=(4, 22))

        self.now_playing_title = ctk.CTkLabel(inner, text="Kein Titel ausgewählt", text_color=TEXT_WHITE,
                                               font=("Segoe UI", 16, "bold"), wraplength=260, justify="center")
        self.now_playing_title.pack()

        self.now_playing_subtitle = ctk.CTkLabel(inner, text="", text_color=TEXT_GRAY,
                                                  font=("Segoe UI", 11), wraplength=260, justify="center")
        self.now_playing_subtitle.pack(pady=(2, 22))

        controls = ctk.CTkFrame(inner, fg_color="transparent")
        controls.pack(pady=(0, 14))

        self.shuffle_btn = ctk.CTkButton(controls, text="🔀", width=34, corner_radius=r, fg_color="transparent",
                                          hover_color=BG_HOVER, text_color=TEXT_GRAY, font=("Segoe UI", 14),
                                          command=self.on_toggle_shuffle)
        self.shuffle_btn.pack(side="left", padx=4)
        ctk.CTkButton(controls, text="⏮", width=34, corner_radius=r, fg_color="transparent", hover_color=BG_HOVER,
                      text_color=TEXT_WHITE, font=("Segoe UI", 15), command=self.on_prev).pack(side="left", padx=4)
        self.play_btn = ctk.CTkButton(controls, text="▶", width=54, height=54, corner_radius=27, fg_color=ACCENT,
                                       hover_color=ACCENT_HOVER, text_color="black", font=("Segoe UI", 17, "bold"),
                                       command=self.on_play_pause)
        self.play_btn.pack(side="left", padx=8)
        ctk.CTkButton(controls, text="⏭", width=34, corner_radius=r, fg_color="transparent", hover_color=BG_HOVER,
                      text_color=TEXT_WHITE, font=("Segoe UI", 15), command=self.on_next).pack(side="left", padx=4)
        self.repeat_btn = ctk.CTkButton(controls, text="🔁", width=34, corner_radius=r, fg_color="transparent",
                                         hover_color=BG_HOVER, text_color=TEXT_GRAY, font=("Segoe UI", 14),
                                         command=self.on_toggle_repeat)
        self.repeat_btn.pack(side="left", padx=4)

        seek_col = ctk.CTkFrame(inner, fg_color="transparent")
        seek_col.pack(fill="x", pady=(4, 18))
        self.seek_var = tk.DoubleVar(value=0)
        self.seek_slider = ctk.CTkSlider(seek_col, from_=0, to=100, variable=self.seek_var,
                                          progress_color=ACCENT, button_color=ACCENT,
                                          button_hover_color=ACCENT_HOVER, command=self._on_seek_drag)
        self.seek_slider.pack(fill="x")
        self.seek_slider.bind("<Button-1>", lambda e: setattr(self, "_user_seeking", True))
        self.seek_slider.bind("<ButtonRelease-1>", self.on_seek_release)

        time_row = ctk.CTkFrame(seek_col, fg_color="transparent")
        time_row.pack(fill="x", pady=(4, 0))
        self.elapsed_label = ctk.CTkLabel(time_row, text="00:00", text_color=TEXT_GRAY, font=("Segoe UI", 9))
        self.elapsed_label.pack(side="left")
        self.total_label = ctk.CTkLabel(time_row, text="00:00", text_color=TEXT_GRAY, font=("Segoe UI", 9))
        self.total_label.pack(side="right")

        volume_row = ctk.CTkFrame(inner, fg_color="transparent")
        volume_row.pack(fill="x", pady=(4, 10))
        self.volume_icon_label = ctk.CTkLabel(volume_row, text="🔊", text_color=TEXT_GRAY,
                                               font=("Segoe UI", 13), cursor="hand2")
        self.volume_icon_label.pack(side="left", padx=(0, 8))
        self.volume_icon_label.bind("<Button-1>", lambda e: self.on_toggle_mute())

        self.volume_var = tk.DoubleVar(value=self.settings["volume"])
        volume_slider = ctk.CTkSlider(volume_row, from_=0, to=1, variable=self.volume_var,
                                       progress_color=ACCENT, button_color=ACCENT,
                                       button_hover_color=ACCENT_HOVER, command=self.on_volume_change)
        volume_slider.pack(side="left", fill="x", expand=True)

        agc_row = ctk.CTkFrame(inner, fg_color="transparent")
        agc_row.pack(fill="x")
        self.agc_var = tk.BooleanVar(value=self.settings["agc_enabled"])
        ctk.CTkSwitch(agc_row, text="AGC (Beta)", variable=self.agc_var, progress_color=ACCENT,
                      text_color=TEXT_GRAY, font=("Segoe UI", 9), command=self.on_toggle_agc_quick).pack(side="left")
        self.agc_status_label = ctk.CTkLabel(inner, text="", text_color=TEXT_GRAY, font=("Segoe UI", 9))
        self.agc_status_label.pack(anchor="w", pady=(4, 0))

        self._update_repeat_btn()
        self._update_shuffle_btn()
        self._update_volume_icon(self.settings["volume"])

    def rebuild_ui(self):
        """Baut die komplette UI neu auf, z.B. nach einem Wechsel der Akzentfarbe."""
        self.radius = int(self.settings.get("corner_radius", 14))
        for widget in self.root.winfo_children():
            widget.destroy()
        self.root.title(self.settings.get("app_name", "Nova"))
        self._build_ui()

    def on_close(self):
        try:
            self.settings["window_geometry"] = self.root.geometry()
        except Exception:
            pass
        save_settings(self.settings)
        self.root.destroy()

    # ---------- Now-Playing-Panel Sichtbarkeit ----------

    def toggle_now_playing_panel(self):
        self.settings["show_now_playing_panel"] = not self.settings.get("show_now_playing_panel", True)
        save_settings(self.settings)
        self.rebuild_ui()

    def _refresh_now_playing_labels(self):
        if not hasattr(self, "now_playing_title"):
            return
        track = self.player.current_track
        if not track:
            self.now_playing_title.configure(text="Kein Titel ausgewählt")
            self.now_playing_subtitle.configure(text="")
            return
        artist, rest = split_display_title(track.title)
        self.now_playing_title.configure(text=rest)
        self.now_playing_subtitle.configure(text=artist)
        self.seek_slider.configure(to=max(track.duration, 1))
        self.total_label.configure(text=format_time(track.duration))

    # ---------- Tastenkürzel ----------

    def _bind_shortcuts(self):
        self.root.bind("<space>", self._kb_play_pause)
        self.root.bind("n", self._kb_next)
        self.root.bind("N", self._kb_next)
        self.root.bind("p", self._kb_prev)
        self.root.bind("P", self._kb_prev)
        self.root.bind("s", self._kb_shuffle)
        self.root.bind("S", self._kb_shuffle)
        self.root.bind("r", self._kb_repeat)
        self.root.bind("R", self._kb_repeat)
        self.root.bind("m", self._kb_mute)
        self.root.bind("M", self._kb_mute)
        self.root.bind("j", lambda e: self._kb_seek(-1))
        self.root.bind("J", lambda e: self._kb_seek(-1))
        self.root.bind("l", lambda e: self._kb_seek(1))
        self.root.bind("L", lambda e: self._kb_seek(1))

    def _shortcuts_active(self):
        if not self.settings.get("enable_keyboard_shortcuts", True):
            return False
        try:
            focused = self.root.focus_get()
            if focused is not None and focused.winfo_class() in ("Entry", "TEntry"):
                return False
        except Exception:
            pass
        return True

    def _kb_play_pause(self, _event=None):
        if self._shortcuts_active():
            self.on_play_pause()
            return "break"

    def _kb_next(self, _event=None):
        if self._shortcuts_active():
            self.on_next()

    def _kb_prev(self, _event=None):
        if self._shortcuts_active():
            self.on_prev()

    def _kb_shuffle(self, _event=None):
        if self._shortcuts_active():
            self.on_toggle_shuffle()

    def _kb_repeat(self, _event=None):
        if self._shortcuts_active():
            self.on_toggle_repeat()

    def _kb_mute(self, _event=None):
        if self._shortcuts_active():
            self.on_toggle_mute()

    def _kb_seek(self, direction):
        if not self._shortcuts_active() or not self.player.current_track:
            return
        step = self.settings.get("seek_step_seconds", 10) * direction
        self.player.seek(self.player.get_position() + step)
        if hasattr(self, "play_btn"):
            self.play_btn.configure(text="⏸" if self.player.is_playing else "▶")

    def show_shortcuts_help(self):
        messagebox.showinfo(
            "Tastenkürzel",
            "Leertaste  –  Play/Pause\n"
            "N  –  Nächster Titel\n"
            "P  –  Vorheriger Titel\n"
            "S  –  Zufallswiedergabe an/aus\n"
            "R  –  Wiederholen umschalten\n"
            "M  –  Stumm an/aus\n"
            "J / L  –  Zurück/Vor springen\n\n"
            "(In den Einstellungen unter 'Verhalten' abschaltbar.)",
            parent=self.root,
        )

    # ---------- Sidebar ----------

    def refresh_playlists_sidebar(self):
        r = self.radius
        for w in self.playlist_scroll.winfo_children():
            w.destroy()

        for name in sorted(self.pm.playlists.keys()):
            selected = (self.view_mode == "playlist" and self.selected_playlist == name)
            btn = ctk.CTkButton(self.playlist_scroll, text=name, anchor="w", corner_radius=r,
                                 fg_color=ACCENT if selected else "transparent",
                                 hover_color=BG_HOVER if not selected else ACCENT_HOVER,
                                 text_color="black" if selected else TEXT_WHITE,
                                 font=("Segoe UI", 12, "bold" if selected else "normal"), height=34,
                                 command=lambda n=name: self.show_playlist(n))
            btn.pack(fill="x", pady=2)

    def show_library(self):
        self.view_mode = "library"
        self.selected_playlist = None
        self.add_mode = False
        self.title_label.configure(text="Bibliothek")
        self.add_mode_btn.pack_forget()
        r = self.radius
        self.lib_btn.configure(fg_color=ACCENT, text_color="black", font=("Segoe UI", 13, "bold"))
        self.refresh_playlists_sidebar()
        self.refresh_track_list()
        self.settings["last_view_mode"] = "library"
        self.settings["last_playlist"] = ""
        save_settings(self.settings)

    def show_playlist(self, name):
        self.view_mode = "playlist"
        self.selected_playlist = name
        self.add_mode = False
        self.title_label.configure(text=name)
        self.add_mode_btn.configure(text="+ Songs hinzufügen", fg_color=BG_HOVER, text_color=TEXT_WHITE)
        self.add_mode_btn.pack(side="right", padx=6, pady=12)
        self.lib_btn.configure(fg_color="transparent", text_color=TEXT_WHITE, font=("Segoe UI", 13, "normal"))
        self.refresh_playlists_sidebar()
        self.refresh_track_list()
        self.settings["last_view_mode"] = "playlist"
        self.settings["last_playlist"] = name
        save_settings(self.settings)

    def toggle_add_mode(self):
        self.add_mode = not self.add_mode
        self.add_mode_btn.configure(text="Fertig" if self.add_mode else "+ Songs hinzufügen",
                                     fg_color=ACCENT if self.add_mode else BG_HOVER,
                                     text_color="black" if self.add_mode else TEXT_WHITE)
        self.refresh_track_list()

    def on_refresh(self):
        self.scan_library()
        self.refresh_track_list()

    def on_new_playlist(self):
        name = simpledialog.askstring("Neue Playlist", "Name der Playlist:", parent=self.root)
        if name:
            self.pm.create(name)
            self.refresh_playlists_sidebar()

    def open_settings(self):
        SettingsDialog(self)

    # ---------- Track-Liste ----------

    def refresh_track_list(self):
        for w in self.track_scroll.winfo_children():
            w.destroy()

        query = self.search_var.get().lower().strip()

        if self.view_mode == "library":
            tracks = self._visible_library_tracks(query)
            for i, t in enumerate(tracks):
                self._make_row(t, i, show_add=False, show_remove=False, playlist_name=None)
            if not self.library:
                ctk.CTkLabel(self.track_scroll, text="Keine MP3-Dateien gefunden. Lege Dateien in den Musik-Ordner.",
                             text_color=TEXT_GRAY, font=("Segoe UI", 11)).pack(pady=20)
            self.count_label.configure(text=format_library_summary(tracks))

        else:
            name = self.selected_playlist
            paths = self.pm.playlists.get(name, [])

            if not self.add_mode:
                tracks = self._visible_playlist_tracks(name, query)
                for i, t in enumerate(tracks):
                    self._make_row(t, i, show_add=False, show_remove=True, playlist_name=name)
                if not paths:
                    ctk.CTkLabel(self.track_scroll, text="Playlist ist leer. Klicke oben auf '+ Songs hinzufügen'.",
                                 text_color=TEXT_GRAY, font=("Segoe UI", 11)).pack(pady=20)
                self.count_label.configure(text=format_library_summary(tracks))
            else:
                candidates = self._sort_tracks([t for t in self.library if t.path not in paths and query in t.title.lower()])
                for i, t in enumerate(candidates):
                    self._make_row(t, i, show_add=True, show_remove=False, playlist_name=name)
                if not candidates:
                    ctk.CTkLabel(self.track_scroll, text="Keine weiteren Songs im Musik-Ordner zum Hinzufügen.",
                                 text_color=TEXT_GRAY, font=("Segoe UI", 11)).pack(pady=20)
                n = len(candidates)
                self.count_label.configure(text=f"{n} verfügbar" if n != 1 else "1 verfügbar")

    def _make_row(self, track, index, show_add, show_remove, playlist_name):
        r = min(self.radius, 12)
        is_current = self.player.current_track and self.player.current_track.path == track.path
        bg = BG_HOVER if is_current else (BG_ROW_ALT if index % 2 == 1 else BG_MAIN)

        row = ctk.CTkFrame(self.track_scroll, fg_color=bg, corner_radius=r)
        row.pack(fill="x", padx=2, pady=2)

        title_color = ACCENT if is_current else TEXT_WHITE
        row_pady = 4 if self.settings.get("compact_rows") else 9

        widgets_for_hover = [row]

        if self.settings.get("show_track_numbers", True):
            idx_label = ctk.CTkLabel(row, text=str(index + 1), text_color=TEXT_GRAY, font=("Segoe UI", 11),
                                      width=26, cursor="hand2")
            idx_label.pack(side="left", padx=(16, 4), pady=row_pady)
            widgets_for_hover.append(idx_label)
        else:
            idx_label = None

        lbl = ctk.CTkLabel(row, text=track.title, text_color=title_color, font=("Segoe UI", 11),
                            anchor="w", cursor="hand2")
        lbl.pack(side="left", fill="x", expand=True, padx=(4 if idx_label else 16, 15), pady=row_pady)
        widgets_for_hover.append(lbl)

        duration_label = ctk.CTkLabel(row, text=format_time(track.duration), text_color=TEXT_GRAY,
                                       font=("Segoe UI", 10), width=48)
        duration_label.pack(side="right", padx=16, pady=row_pady)

        def on_enter(_e=None):
            row.configure(fg_color=BG_HOVER)
            if idx_label is not None:
                idx_label.configure(text="▶", text_color=title_color)

        def on_leave(_e=None):
            row.configure(fg_color=bg)
            if idx_label is not None:
                idx_label.configure(text=str(index + 1), text_color=TEXT_GRAY)

        for widget in widgets_for_hover:
            widget.bind("<Enter>", on_enter)
            widget.bind("<Leave>", on_leave)

        def play_this(_event=None):
            query = self.search_var.get().lower()
            if self.view_mode == "library":
                self.context_list = self._visible_library_tracks(query)
            elif self.view_mode == "playlist" and not show_add:
                self.context_list = self._visible_playlist_tracks(playlist_name, query)
            else:
                self.context_list = [track]
            self._reset_shuffle_state()
            self.play_track(track)

        click_event = "<Double-Button-1>" if self.settings.get("double_click_to_play", False) else "<Button-1>"
        for widget in widgets_for_hover:
            widget.bind(click_event, play_this)

        if show_add:
            btn = ctk.CTkButton(row, text="+", width=32, corner_radius=r, fg_color=ACCENT, hover_color=ACCENT_HOVER,
                                 text_color="black", font=("Segoe UI", 12, "bold"),
                                 command=lambda: self._add_to_playlist(playlist_name, track))
            btn.pack(side="right", padx=(0, 8), pady=5)

        if show_remove:
            btn = ctk.CTkButton(row, text="✕", width=32, corner_radius=r, fg_color="#c83c3c", hover_color="#e04b4b",
                                 text_color="white", font=("Segoe UI", 11, "bold"),
                                 command=lambda: self._remove_from_playlist(playlist_name, track))
            btn.pack(side="right", padx=(0, 8), pady=5)

    def _add_to_playlist(self, playlist_name, track):
        self.pm.add_track(playlist_name, track.path)
        self.refresh_track_list()

    def _remove_from_playlist(self, playlist_name, track):
        if self.settings.get("confirm_remove_from_playlist", True):
            if not messagebox.askyesno("Entfernen",
                                        f"'{track.title}' aus der Playlist '{playlist_name}' entfernen?",
                                        parent=self.root):
                return
        self.pm.remove_track(playlist_name, track.path)
        self.refresh_track_list()

    # ---------- Wiedergabe ----------

    def play_track(self, track):
        success = self.player.play(track)
        app_name = self.settings.get("app_name", "Nova")
        if not success:
            if hasattr(self, "now_playing_title"):
                self.now_playing_title.configure(text="⚠ Fehler beim Laden")
                self.now_playing_subtitle.configure(text=track.title)
            return
        if hasattr(self, "play_btn"):
            self.play_btn.configure(text="⏸")
        self._refresh_now_playing_labels()
        self.refresh_track_list()
        self.update_now_playing_cover()
        try:
            self.root.title(f"{track.title} – {app_name}")
        except Exception:
            pass

    def update_now_playing_cover(self):
        if not hasattr(self, "cover_big"):
            return
        track = self.player.current_track
        if not track or not self.settings.get("show_album_art", True):
            self.cover_big.configure(image=None, text="🎵")
            return

        cache_key = (track.path, self.radius)
        cached = self._cover_cache.get(cache_key, "unset")
        if cached == "unset":
            img = load_cover_image(track.path)
            if img is not None:
                try:
                    square = fit_square(img, 240)
                    cached = ctk.CTkImage(light_image=square, dark_image=square, size=(240, 240))
                except Exception:
                    cached = None
            else:
                cached = None
            self._cover_cache[cache_key] = cached

        if cached is not None:
            self.cover_big.configure(image=cached, text="")
        else:
            self.cover_big.configure(image=None, text="🎵")

    def on_play_pause(self):
        if not self.player.current_track:
            return
        if self.player.is_playing:
            self.player.pause()
            self.play_btn.configure(text="▶")
        else:
            self.player.resume()
            self.play_btn.configure(text="⏸")

    def _update_volume_icon(self, value):
        if not hasattr(self, "volume_icon_label"):
            return
        value = float(value)
        if value <= 0.0:
            icon = "🔇"
        elif value < 0.4:
            icon = "🔈"
        elif value < 0.75:
            icon = "🔉"
        else:
            icon = "🔊"
        self.volume_icon_label.configure(text=icon)

    def on_volume_change(self, value):
        value = float(value)
        self.player.set_volume(value)
        self.settings["volume"] = value
        save_settings(self.settings)
        self._update_volume_icon(value)

    def on_toggle_mute(self):
        current = self.volume_var.get()
        if current > 0:
            self._pre_mute_volume = current
            self.volume_var.set(0)
            self.on_volume_change(0)
        else:
            restore = self._pre_mute_volume if self._pre_mute_volume > 0 else 0.5
            self.volume_var.set(restore)
            self.on_volume_change(restore)

    def _current_pos_in_context(self):
        if not self.player.current_track or not self.context_list:
            return -1
        for i, t in enumerate(self.context_list):
            if t.path == self.player.current_track.path:
                return i
        return -1

    def _reset_shuffle_state(self):
        self._shuffle_bag = []
        self._shuffle_history = []
        self._shuffle_started = False

    def on_next(self):
        if not self.context_list:
            return
        pos = self._current_pos_in_context()

        if self.shuffle_mode:
            if pos >= 0:
                self._shuffle_history.append(pos)
            if not self._shuffle_bag:
                if self._shuffle_started and self.repeat_mode != "context":
                    self.player.is_playing = False
                    self.play_btn.configure(text="▶")
                    return
                indices = list(range(len(self.context_list)))
                if pos in indices and len(indices) > 1:
                    indices.remove(pos)
                random.shuffle(indices)
                self._shuffle_bag = indices
                self._shuffle_started = True
            if not self._shuffle_bag:
                return
            new_pos = self._shuffle_bag.pop(0)
            self.play_track(self.context_list[new_pos])
            return

        if pos < 0:
            new_pos = 0
        elif pos + 1 < len(self.context_list):
            new_pos = pos + 1
        elif self.repeat_mode == "context":
            new_pos = 0
        else:
            # Ende der Liste erreicht, Repeat ist aus -> sauber stoppen
            self.player.is_playing = False
            self.play_btn.configure(text="▶")
            return
        self.play_track(self.context_list[new_pos])

    def on_prev(self):
        if not self.context_list:
            return

        if self.shuffle_mode:
            if self._shuffle_history:
                new_pos = self._shuffle_history.pop()
                self.play_track(self.context_list[new_pos])
            return

        pos = self._current_pos_in_context()
        new_pos = (pos - 1) % len(self.context_list) if pos >= 0 else 0
        self.play_track(self.context_list[new_pos])

    def on_toggle_repeat(self):
        order = ["off", "context", "track"]
        idx = order.index(self.repeat_mode) if self.repeat_mode in order else 0
        self.repeat_mode = order[(idx + 1) % len(order)]
        self.settings["repeat_mode"] = self.repeat_mode
        save_settings(self.settings)
        self._update_repeat_btn()

    def _update_repeat_btn(self):
        if not hasattr(self, "repeat_btn"):
            return
        if self.repeat_mode == "off":
            self.repeat_btn.configure(text="🔁", text_color=TEXT_GRAY)
        elif self.repeat_mode == "context":
            self.repeat_btn.configure(text="🔁", text_color=ACCENT)
        else:
            self.repeat_btn.configure(text="🔂", text_color=ACCENT)

    def on_toggle_shuffle(self):
        self.shuffle_mode = not self.shuffle_mode
        self.settings["shuffle_mode"] = self.shuffle_mode
        save_settings(self.settings)
        self._reset_shuffle_state()
        self._update_shuffle_btn()

    def _update_shuffle_btn(self):
        if not hasattr(self, "shuffle_btn"):
            return
        self.shuffle_btn.configure(text_color=ACCENT if self.shuffle_mode else TEXT_GRAY)

    def on_toggle_agc_quick(self):
        enabled = self.agc_var.get()
        self.player.agc_enabled = enabled
        self.settings["agc_enabled"] = enabled
        save_settings(self.settings)
        self.player.set_volume(self.player.volume)
        self.update_agc_label()

    def _on_seek_drag(self, value):
        if not hasattr(self, "elapsed_label"):
            return
        self.elapsed_label.configure(text=format_time(float(value)))

    def on_seek_release(self, _event):
        self._user_seeking = False
        if self.player.current_track:
            self.player.seek(self.seek_var.get())
            self.play_btn.configure(text="⏸" if self.player.is_playing else "▶")

    def update_agc_label(self):
        if not hasattr(self, "agc_status_label"):
            return
        if not self.player.agc_enabled:
            self.agc_status_label.configure(text="")
        elif self.player.last_measured_db is not None:
            self.agc_status_label.configure(
                text=f"AGC: Ziel {self.player.agc_target_db:.0f} dB · gemessen {self.player.last_measured_db:.1f} dB")
        else:
            self.agc_status_label.configure(text=f"AGC: Ziel {self.player.agc_target_db:.0f} dB")

    # ---------- Update-Schleife ----------

    def _tick(self):
        if self.player.current_track and hasattr(self, "seek_var"):
            pos = self.player.get_position()
            if not self._user_seeking:
                self.seek_var.set(pos)
                self.elapsed_label.configure(text=format_time(pos))

            self.player.update_agc()
            self.update_agc_label()

            if self.player.is_finished():
                if self.repeat_mode == "track":
                    self.play_track(self.player.current_track)
                elif self.settings.get("autoplay_next", True):
                    self.on_next()
                else:
                    self.player.is_playing = False
                    self.play_btn.configure(text="▶")

        self.root.after(400, self._tick)


if __name__ == "__main__":
    log("Nova gestartet")
    root = ctk.CTk()
    app = App(root)
    root.mainloop()
