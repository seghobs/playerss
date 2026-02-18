"""
Stream Player - Modern HLS/IPTV Player
Supports: HLS, RTMP, RTSP, HTTP, UDP, and all VLC-supported codecs
"""

import customtkinter as ctk
import vlc
import sqlite3
import ctypes
import os
import sys
from tkinter import messagebox, filedialog

# ──────────────────────────── Font Awesome ────────────────────────────

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
FA_FONT_PATH = os.path.join(SCRIPT_DIR, "fa-solid.otf")
FA_FAMILY = "Font Awesome 6 Free Solid"

# Windows API to load font at runtime
FR_PRIVATE = 0x10
try:
    ctypes.windll.gdi32.AddFontResourceExW(FA_FONT_PATH, FR_PRIVATE, 0)
except Exception:
    print("[WARN] FontAwesome yuklenemedi, emoji fallback kullanilacak.")


class Icons:
    """FontAwesome 6 Solid unicode codepoints."""
    PLAY        = "\uf04b"
    PAUSE       = "\uf04c"
    STOP        = "\uf04d"
    BACKWARD    = "\uf048"
    FORWARD     = "\uf051"
    VOLUME_HIGH = "\uf028"
    VOLUME_LOW  = "\uf027"
    VOLUME_OFF  = "\uf6a9"
    VOLUME_MUTE = "\uf6a9"
    SEARCH      = "\uf002"
    PLUS        = "\uf067"
    FOLDER_OPEN = "\uf07c"
    TRASH       = "\uf2ed"
    XMARK       = "\uf00d"
    EXPAND      = "\uf065"
    COMPRESS    = "\uf066"
    TV          = "\uf26c"
    SATELLITE   = "\uf7c0"
    BARS        = "\uf0c9"
    CIRCLE_PLAY = "\uf144"
    SIGNAL      = "\uf012"
    TOWER       = "\uf519"


# ──────────────────────────── Database ────────────────────────────

class ChannelDB:
    def __init__(self, db_path=os.path.join(SCRIPT_DIR, "channels.db")):
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self._create_table()

    def _create_table(self):
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS channels (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                url TEXT NOT NULL UNIQUE,
                category TEXT DEFAULT 'Genel',
                added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        self.conn.commit()

    def add_channel(self, name, url, category="Genel"):
        try:
            self.conn.execute(
                "INSERT INTO channels (name, url, category) VALUES (?, ?, ?)",
                (name, url, category or "Genel"),
            )
            self.conn.commit()
            return True
        except sqlite3.IntegrityError:
            return False

    def get_all_channels(self):
        return self.conn.execute(
            "SELECT id, name, url, category FROM channels ORDER BY category, name"
        ).fetchall()

    def delete_channel(self, channel_id):
        self.conn.execute("DELETE FROM channels WHERE id = ?", (channel_id,))
        self.conn.commit()

    def search_channels(self, query):
        return self.conn.execute(
            "SELECT id, name, url, category FROM channels WHERE name LIKE ? OR category LIKE ?",
            (f"%{query}%", f"%{query}%"),
        ).fetchall()

    def close(self):
        self.conn.close()


# ──────────────────────────── Theme ────────────────────────────

class Theme:
    BG           = "#0d1117"
    SURFACE      = "#161b22"
    CARD         = "#1c2333"
    BORDER       = "#30363d"
    ACCENT       = "#e6364e"
    ACCENT_HOVER = "#ff4757"
    BLUE         = "#1f6feb"
    BLUE_HOVER   = "#388bfd"
    GREEN        = "#3fb950"
    TEXT         = "#e6edf3"
    TEXT_SEC     = "#8b949e"
    TEXT_MUTED   = "#484f58"
    PLAYING_BG   = "#1a2332"
    CONTROL_BG   = "#10151c"


# ──────────────────────────── Main App ────────────────────────────

class StreamPlayer(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title("Stream Player")
        self.geometry("1280x720")
        self.minsize(960, 540)

        ctk.set_appearance_mode("dark")

        self.db = ChannelDB()
        self.vlc_instance = vlc.Instance(
            "--no-xlib",
            "--network-caching=2000",
            "--http-reconnect",
            "--adaptive-logic=highest",
        )
        self.player = self.vlc_instance.media_player_new()
        self.player.audio_set_volume(80)

        self.current_channel_id = None
        self.current_channel_name = ""
        self.is_fullscreen = False
        self.sidebar_visible = True
        self.channel_ids = []
        self._channel_map = {}

        self._build_ui()
        self._load_channels()
        self._start_status_updater()

        self.bind("<F11>", self._toggle_fullscreen)
        self.bind("<Escape>", self._exit_fullscreen)
        self.bind("<space>", lambda e: self._toggle_play())
        self.bind("<m>", lambda e: self._toggle_mute())
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ── Helpers ──

    def _fa(self, size=14):
        return ctk.CTkFont(family=FA_FAMILY, size=size)

    def _ui_font(self, size=13, weight="normal"):
        return ctk.CTkFont(family="Segoe UI", size=size, weight=weight)

    # ── UI ──

    def _build_ui(self):
        self.configure(fg_color=Theme.BG)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self._build_sidebar()
        self._build_content()

    # ────────── Sidebar ──────────

    def _build_sidebar(self):
        self.sidebar = ctk.CTkFrame(self, width=300, corner_radius=0,
                                     fg_color=Theme.BG, border_width=0)
        self.sidebar.grid(row=0, column=0, sticky="nswe")
        self.sidebar.grid_propagate(False)
        self.sidebar.grid_columnconfigure(0, weight=1)
        self.sidebar.grid_rowconfigure(5, weight=1)

        # Header
        header = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        header.grid(row=0, column=0, padx=16, pady=(16, 8), sticky="ew")

        ctk.CTkLabel(header, text=Icons.TOWER, font=self._fa(20),
                      text_color=Theme.ACCENT).pack(side="left", padx=(0, 8))
        ctk.CTkLabel(header, text="Stream Player",
                      font=self._ui_font(20, "bold"),
                      text_color=Theme.ACCENT).pack(side="left")

        # Search
        search_frame = ctk.CTkFrame(self.sidebar, fg_color=Theme.SURFACE,
                                     corner_radius=8, border_width=1,
                                     border_color=Theme.BORDER)
        search_frame.grid(row=1, column=0, padx=14, pady=(4, 8), sticky="ew")
        search_frame.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(search_frame, text=Icons.SEARCH, font=self._fa(12),
                      text_color=Theme.TEXT_MUTED).grid(row=0, column=0, padx=(10, 4), pady=6)

        self.search_var = ctk.StringVar()
        self.search_var.trace_add("write", self._on_search)
        ctk.CTkEntry(
            search_frame, textvariable=self.search_var,
            placeholder_text="Kanal ara...", height=32, corner_radius=0,
            border_width=0, fg_color="transparent", text_color=Theme.TEXT,
            placeholder_text_color=Theme.TEXT_MUTED,
        ).grid(row=0, column=1, sticky="ew", padx=(0, 8), pady=4)

        # Add Channel Panel
        add_frame = ctk.CTkFrame(self.sidebar, fg_color=Theme.SURFACE, corner_radius=10,
                                  border_width=1, border_color=Theme.BORDER)
        add_frame.grid(row=2, column=0, padx=12, pady=4, sticky="ew")
        add_frame.grid_columnconfigure(0, weight=1)

        title_row = ctk.CTkFrame(add_frame, fg_color="transparent")
        title_row.grid(row=0, column=0, padx=12, pady=(10, 4), sticky="w", columnspan=2)
        ctk.CTkLabel(title_row, text=Icons.PLUS, font=self._fa(11),
                      text_color=Theme.TEXT_SEC).pack(side="left", padx=(0, 6))
        ctk.CTkLabel(title_row, text="Kanal Ekle", font=self._ui_font(13, "bold"),
                      text_color=Theme.TEXT_SEC).pack(side="left")

        entry_kw = dict(height=32, corner_radius=6, fg_color=Theme.BG,
                        border_color=Theme.BORDER, border_width=1,
                        text_color=Theme.TEXT, placeholder_text_color=Theme.TEXT_MUTED)

        self.name_entry = ctk.CTkEntry(add_frame, placeholder_text="Kanal adi", **entry_kw)
        self.name_entry.grid(row=1, column=0, padx=10, pady=2, sticky="ew", columnspan=2)

        self.url_entry = ctk.CTkEntry(add_frame, placeholder_text="URL  (m3u8, rtmp, ...)", **entry_kw)
        self.url_entry.grid(row=2, column=0, padx=10, pady=2, sticky="ew", columnspan=2)

        self.cat_entry = ctk.CTkEntry(add_frame, placeholder_text="Kategori (opsiyonel)", **entry_kw)
        self.cat_entry.grid(row=3, column=0, padx=10, pady=2, sticky="ew", columnspan=2)

        btn_row = ctk.CTkFrame(add_frame, fg_color="transparent")
        btn_row.grid(row=4, column=0, padx=10, pady=(6, 10), sticky="ew", columnspan=2)
        btn_row.grid_columnconfigure((0, 1), weight=1)

        ctk.CTkButton(
            btn_row, text=f"{Icons.PLUS}  Ekle", font=self._fa(13),
            height=34, corner_radius=8,
            fg_color=Theme.ACCENT, hover_color=Theme.ACCENT_HOVER,
            command=self._add_channel,
        ).grid(row=0, column=0, sticky="ew", padx=(0, 3))

        ctk.CTkButton(
            btn_row, text=f"{Icons.FOLDER_OPEN}  M3U", font=self._fa(13),
            height=34, corner_radius=8,
            fg_color=Theme.BLUE, hover_color=Theme.BLUE_HOVER,
            command=self._import_m3u,
        ).grid(row=0, column=1, sticky="ew", padx=(3, 0))

        # Channel count
        count_frame = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        count_frame.grid(row=4, column=0, padx=18, pady=(8, 2), sticky="ew")
        ctk.CTkLabel(count_frame, text=Icons.SIGNAL, font=self._fa(10),
                      text_color=Theme.TEXT_MUTED).pack(side="left", padx=(0, 6))
        self.ch_count_label = ctk.CTkLabel(count_frame, text="0 kanal",
                                            font=self._ui_font(11),
                                            text_color=Theme.TEXT_MUTED)
        self.ch_count_label.pack(side="left")

        # Channel list
        self.ch_scroll = ctk.CTkScrollableFrame(
            self.sidebar, fg_color="transparent",
            scrollbar_button_color=Theme.BORDER,
            scrollbar_button_hover_color=Theme.ACCENT,
        )
        self.ch_scroll.grid(row=5, column=0, padx=8, pady=(0, 12), sticky="nsew")
        self.ch_scroll.grid_columnconfigure(0, weight=1)

    # ────────── Content ──────────

    def _build_content(self):
        self.content = ctk.CTkFrame(self, fg_color=Theme.BG, corner_radius=0)
        self.content.grid(row=0, column=1, sticky="nswe")
        self.content.grid_rowconfigure(0, weight=1)
        self.content.grid_columnconfigure(0, weight=1)

        # Video
        self.video_frame = ctk.CTkFrame(self.content, fg_color="#000000", corner_radius=0)
        self.video_frame.grid(row=0, column=0, sticky="nswe")

        self.placeholder = ctk.CTkLabel(self.video_frame, text=Icons.TV,
                                         font=self._fa(48), text_color="#1c2333")
        self.placeholder.place(relx=0.5, rely=0.42, anchor="center")

        self.placeholder_text = ctk.CTkLabel(
            self.video_frame, text="Kanal secin veya URL girin",
            font=self._ui_font(15), text_color="#2d333b")
        self.placeholder_text.place(relx=0.5, rely=0.55, anchor="center")

        self.placeholder_hint = ctk.CTkLabel(
            self.video_frame,
            text="F11 Tam Ekran   |   Space Oynat/Duraklat   |   M Sessiz",
            font=self._ui_font(11), text_color="#21262d")
        self.placeholder_hint.place(relx=0.5, rely=0.62, anchor="center")

        # ── Controls ──
        controls = ctk.CTkFrame(self.content, height=60, fg_color=Theme.CONTROL_BG,
                                 corner_radius=0)
        controls.grid(row=1, column=0, sticky="ew")
        controls.grid_columnconfigure(2, weight=1)

        # Sidebar toggle
        ctk.CTkButton(
            controls, text=Icons.BARS, font=self._fa(14),
            width=40, height=40, corner_radius=8,
            fg_color="transparent", hover_color=Theme.SURFACE,
            text_color=Theme.TEXT_SEC, command=self._toggle_sidebar,
        ).grid(row=0, column=0, padx=(10, 4), pady=10)

        # Playback buttons
        pbtn = ctk.CTkFrame(controls, fg_color="transparent")
        pbtn.grid(row=0, column=1, padx=4, pady=10)

        small_btn = dict(width=42, height=42, corner_radius=21,
                         fg_color="transparent", hover_color=Theme.SURFACE,
                         text_color=Theme.TEXT_SEC)

        ctk.CTkButton(pbtn, text=Icons.BACKWARD, font=self._fa(13),
                       command=self._prev_channel, **small_btn).pack(side="left", padx=2)

        ctk.CTkButton(pbtn, text=Icons.STOP, font=self._fa(13),
                       command=self._stop, **small_btn).pack(side="left", padx=2)

        self.play_btn = ctk.CTkButton(
            pbtn, text=Icons.PLAY, font=self._fa(16),
            fg_color=Theme.ACCENT, hover_color=Theme.ACCENT_HOVER,
            text_color="#ffffff", command=self._toggle_play,
            width=50, height=50, corner_radius=25,
        )
        self.play_btn.pack(side="left", padx=6)

        ctk.CTkButton(pbtn, text=Icons.FORWARD, font=self._fa(13),
                       command=self._next_channel, **small_btn).pack(side="left", padx=2)

        # Quick URL
        url_bar = ctk.CTkFrame(controls, fg_color="transparent")
        url_bar.grid(row=0, column=2, padx=8, pady=10, sticky="ew")
        url_bar.grid_columnconfigure(0, weight=1)

        self.quick_url = ctk.CTkEntry(
            url_bar, placeholder_text="URL yapistir ve Enter'a bas...",
            height=36, corner_radius=8,
            fg_color=Theme.SURFACE, border_color=Theme.BORDER, border_width=1,
            text_color=Theme.TEXT, placeholder_text_color=Theme.TEXT_MUTED,
        )
        self.quick_url.grid(row=0, column=0, sticky="ew", padx=(0, 6))
        self.quick_url.bind("<Return>", lambda e: self._play_quick_url())

        ctk.CTkButton(
            url_bar, text=f"{Icons.CIRCLE_PLAY}  Oynat", font=self._fa(13),
            width=100, height=36, corner_radius=8,
            fg_color=Theme.ACCENT, hover_color=Theme.ACCENT_HOVER,
            command=self._play_quick_url,
        ).grid(row=0, column=1)

        # Right: Volume + Fullscreen
        right = ctk.CTkFrame(controls, fg_color="transparent")
        right.grid(row=0, column=3, padx=(4, 14), pady=10)

        self.vol_icon = ctk.CTkButton(
            right, text=Icons.VOLUME_HIGH, font=self._fa(14),
            width=36, height=36, corner_radius=8,
            fg_color="transparent", hover_color=Theme.SURFACE,
            text_color=Theme.TEXT_SEC, command=self._toggle_mute,
        )
        self.vol_icon.pack(side="left", padx=(0, 4))

        self.volume_slider = ctk.CTkSlider(
            right, from_=0, to=100, width=110,
            button_color=Theme.ACCENT, button_hover_color=Theme.ACCENT_HOVER,
            progress_color=Theme.BLUE, fg_color=Theme.BORDER,
            command=self._set_volume,
        )
        self.volume_slider.set(80)
        self.volume_slider.pack(side="left", padx=(0, 8))

        ctk.CTkFrame(right, width=1, height=28, fg_color=Theme.BORDER).pack(side="left", padx=8)

        self.fs_btn = ctk.CTkButton(
            right, text=Icons.EXPAND, font=self._fa(15),
            width=42, height=42, corner_radius=8,
            fg_color="transparent", hover_color=Theme.SURFACE,
            text_color=Theme.TEXT_SEC, command=self._toggle_fullscreen,
        )
        self.fs_btn.pack(side="left")

        # Status bar
        status_frame = ctk.CTkFrame(self.content, height=26, fg_color=Theme.BG, corner_radius=0)
        status_frame.grid(row=2, column=0, sticky="ew")
        status_frame.grid_columnconfigure(1, weight=1)

        self.status_icon = ctk.CTkLabel(status_frame, text=Icons.SIGNAL,
                                         font=self._fa(9), text_color=Theme.TEXT_MUTED)
        self.status_icon.grid(row=0, column=0, padx=(12, 4), pady=4)

        self.status_bar = ctk.CTkLabel(status_frame, text="Hazir", anchor="w",
                                        font=self._ui_font(11),
                                        text_color=Theme.TEXT_MUTED)
        self.status_bar.grid(row=0, column=1, sticky="w", pady=4)

    # ────────── Channel List ──────────

    def _load_channels(self, channels=None):
        for w in self.ch_scroll.winfo_children():
            w.destroy()

        if channels is None:
            channels = self.db.get_all_channels()

        self.ch_count_label.configure(text=f"{len(channels)} kanal")
        self.channel_ids = [ch[0] for ch in channels]
        self._channel_map = {ch[0]: (ch[1], ch[2]) for ch in channels}

        current_cat = None
        for ch_id, name, url, category in channels:
            if category != current_cat:
                current_cat = category
                cat_row = ctk.CTkFrame(self.ch_scroll, fg_color="transparent")
                cat_row.grid(sticky="ew", padx=4, pady=(10, 3))
                ctk.CTkLabel(cat_row, text=Icons.BARS, font=self._fa(8),
                              text_color=Theme.TEXT_MUTED).pack(side="left", padx=(4, 6))
                ctk.CTkLabel(cat_row, text=category.upper(),
                              font=self._ui_font(10, "bold"),
                              text_color=Theme.TEXT_MUTED).pack(side="left")

            is_active = ch_id == self.current_channel_id
            item_bg = Theme.PLAYING_BG if is_active else "transparent"

            if is_active:
                item = ctk.CTkFrame(self.ch_scroll, fg_color=item_bg, corner_radius=8,
                                     height=40, border_width=1, border_color=Theme.ACCENT)
            else:
                item = ctk.CTkFrame(self.ch_scroll, fg_color=item_bg, corner_radius=8,
                                     height=40, border_width=0)
            item.grid(sticky="ew", padx=2, pady=1)
            item.grid_columnconfigure(1, weight=1)

            icon_text = Icons.PLAY if is_active else Icons.TV
            icon_color = Theme.ACCENT if is_active else Theme.TEXT_MUTED
            ctk.CTkLabel(item, text=icon_text, font=self._fa(10),
                          text_color=icon_color, width=24).grid(row=0, column=0, padx=(8, 2), pady=6)

            text_color = Theme.ACCENT if is_active else Theme.TEXT
            weight = "bold" if is_active else "normal"
            ctk.CTkButton(
                item, text=name, anchor="w",
                fg_color="transparent", hover_color=Theme.CARD,
                text_color=text_color, height=34,
                font=self._ui_font(13, weight),
                command=lambda u=url, n=name, cid=ch_id: self._play_channel(u, n, cid),
            ).grid(row=0, column=1, sticky="ew")

            ctk.CTkButton(
                item, text=Icons.XMARK, font=self._fa(10),
                width=30, height=30, corner_radius=6,
                fg_color="transparent", hover_color=Theme.ACCENT_HOVER,
                text_color=Theme.TEXT_MUTED,
                command=lambda cid=ch_id: self._delete_channel(cid),
            ).grid(row=0, column=2, padx=(0, 4))

    # ────────── Actions ──────────

    def _add_channel(self):
        name = self.name_entry.get().strip()
        url = self.url_entry.get().strip()
        cat = self.cat_entry.get().strip() or "Genel"

        if not name or not url:
            messagebox.showwarning("Uyari", "Kanal adi ve URL gerekli!")
            return

        if self.db.add_channel(name, url, cat):
            self.name_entry.delete(0, "end")
            self.url_entry.delete(0, "end")
            self.cat_entry.delete(0, "end")
            self._load_channels()
            self.status_bar.configure(text=f"'{name}' eklendi")
            self.status_icon.configure(text=Icons.PLUS, text_color=Theme.GREEN)
        else:
            messagebox.showinfo("Bilgi", "Bu URL zaten kayitli.")

    def _delete_channel(self, channel_id):
        if messagebox.askyesno("Sil", "Kanali silmek istediginize emin misiniz?"):
            self.db.delete_channel(channel_id)
            if self.current_channel_id == channel_id:
                self.current_channel_id = None
            self._load_channels()

    def _import_m3u(self):
        path = filedialog.askopenfilename(
            title="M3U / M3U8 Dosyasi Sec",
            filetypes=[("M3U Playlist", "*.m3u *.m3u8"), ("Tum Dosyalar", "*.*")],
        )
        if not path:
            return

        count = 0
        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                lines = f.readlines()

            name = None
            category = "Ice Aktarilan"

            for line in lines:
                line = line.strip()
                if line.startswith("#EXTINF:"):
                    if 'group-title="' in line:
                        try:
                            category = line.split('group-title="')[1].split('"')[0]
                        except (IndexError, ValueError):
                            category = "Ice Aktarilan"
                    if "," in line:
                        name = line.rsplit(",", 1)[-1].strip()
                elif line and not line.startswith("#") and name:
                    self.db.add_channel(name, line, category or "Ice Aktarilan")
                    count += 1
                    name = None
                    category = "Ice Aktarilan"

            self._load_channels()
            self.status_bar.configure(text=f"{count} kanal ice aktarildi")
            self.status_icon.configure(text=Icons.FOLDER_OPEN, text_color=Theme.GREEN)
            messagebox.showinfo("Basarili", f"{count} kanal ice aktarildi!")
        except Exception as e:
            messagebox.showerror("Hata", f"M3U okunamadi:\n{e}")

    def _play_channel(self, url, name="", channel_id=None):
        self.current_channel_id = channel_id
        self.current_channel_name = name

        self.placeholder.place_forget()
        self.placeholder_text.place_forget()
        self.placeholder_hint.place_forget()

        self.status_bar.configure(text=f"Baglaniyor: {name or url}")
        self.status_icon.configure(text=Icons.SIGNAL, text_color=Theme.BLUE)
        self.title(f"Stream Player  —  {name}" if name else "Stream Player")

        media = self.vlc_instance.media_new(url)
        self.player.set_media(media)
        self.player.set_hwnd(self.video_frame.winfo_id())

        self.player.play()
        self.play_btn.configure(text=Icons.PAUSE)
        self._load_channels()

    def _play_quick_url(self):
        url = self.quick_url.get().strip()
        if url:
            self._play_channel(url, "Hizli Oynatma")

    def _toggle_play(self):
        if self.player.is_playing():
            self.player.pause()
            self.play_btn.configure(text=Icons.PLAY)
            self.status_bar.configure(text="Duraklatildi")
            self.status_icon.configure(text=Icons.PAUSE, text_color=Theme.TEXT_SEC)
        elif self.player.get_media():
            self.player.play()
            self.play_btn.configure(text=Icons.PAUSE)

    def _stop(self):
        self.player.stop()
        self.play_btn.configure(text=Icons.PLAY)
        self.current_channel_id = None
        self.current_channel_name = ""
        self.title("Stream Player")
        self.status_bar.configure(text="Durduruldu")
        self.status_icon.configure(text=Icons.STOP, text_color=Theme.TEXT_MUTED)

        self.placeholder.place(relx=0.5, rely=0.42, anchor="center")
        self.placeholder_text.place(relx=0.5, rely=0.55, anchor="center")
        self.placeholder_hint.place(relx=0.5, rely=0.62, anchor="center")
        self._load_channels()

    def _prev_channel(self):
        if not self.channel_ids:
            return
        if self.current_channel_id in self.channel_ids:
            idx = self.channel_ids.index(self.current_channel_id)
            idx = (idx - 1) % len(self.channel_ids)
        else:
            idx = 0
        ch_id = self.channel_ids[idx]
        name, url = self._channel_map[ch_id]
        self._play_channel(url, name, ch_id)

    def _next_channel(self):
        if not self.channel_ids:
            return
        if self.current_channel_id in self.channel_ids:
            idx = self.channel_ids.index(self.current_channel_id)
            idx = (idx + 1) % len(self.channel_ids)
        else:
            idx = 0
        ch_id = self.channel_ids[idx]
        name, url = self._channel_map[ch_id]
        self._play_channel(url, name, ch_id)

    def _set_volume(self, val):
        vol = int(val)
        self.player.audio_set_volume(vol)
        if vol == 0:
            self.vol_icon.configure(text=Icons.VOLUME_OFF)
        elif vol < 40:
            self.vol_icon.configure(text=Icons.VOLUME_LOW)
        else:
            self.vol_icon.configure(text=Icons.VOLUME_HIGH)

    def _toggle_mute(self):
        self.player.audio_toggle_mute()
        if self.player.audio_get_mute():
            self.vol_icon.configure(text=Icons.VOLUME_MUTE)
        else:
            self._set_volume(self.volume_slider.get())

    def _toggle_sidebar(self):
        if self.sidebar_visible:
            self.sidebar.grid_forget()
            self.sidebar_visible = False
        else:
            self.sidebar.grid(row=0, column=0, sticky="nswe")
            self.sidebar_visible = True

    def _toggle_fullscreen(self, event=None):
        self.is_fullscreen = not self.is_fullscreen
        self.attributes("-fullscreen", self.is_fullscreen)
        if self.is_fullscreen:
            self.sidebar.grid_forget()
            self.sidebar_visible = False
            self.fs_btn.configure(text=Icons.COMPRESS)
        else:
            self.sidebar.grid(row=0, column=0, sticky="nswe")
            self.sidebar_visible = True
            self.fs_btn.configure(text=Icons.EXPAND)

    def _exit_fullscreen(self, event=None):
        if self.is_fullscreen:
            self.is_fullscreen = False
            self.attributes("-fullscreen", False)
            self.sidebar.grid(row=0, column=0, sticky="nswe")
            self.sidebar_visible = True
            self.fs_btn.configure(text=Icons.EXPAND)

    def _on_search(self, *args):
        query = self.search_var.get().strip()
        if query:
            self._load_channels(self.db.search_channels(query))
        else:
            self._load_channels()

    def _start_status_updater(self):
        try:
            state = self.player.get_state()
            if state == vlc.State.Playing:
                name = self.current_channel_name or "Bilinmeyen"
                self.status_bar.configure(text=f"Oynatiliyor: {name}")
                self.status_icon.configure(text=Icons.PLAY, text_color=Theme.GREEN)
            elif state == vlc.State.Buffering:
                self.status_bar.configure(text="Tamponlaniyor...")
                self.status_icon.configure(text=Icons.SIGNAL, text_color=Theme.BLUE)
            elif state == vlc.State.Error:
                self.status_bar.configure(text="Oynatma hatasi — URL'yi kontrol edin")
                self.status_icon.configure(text=Icons.XMARK, text_color=Theme.ACCENT)
        except Exception:
            pass

        self.after(2000, self._start_status_updater)

    def _on_close(self):
        self.player.stop()
        self.vlc_instance.release()
        self.db.close()
        self.destroy()


# ──────────────────────────── Entry ────────────────────────────

if __name__ == "__main__":
    app = StreamPlayer()
    app.mainloop()
