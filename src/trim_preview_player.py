import time
import tkinter as tk
from tkinter import ttk
from pathlib import Path
from typing import Optional

from PIL import ImageTk

from src.preview_audio import SyncedPreviewAudio
from src.video_utils import probe_video, VideoFrameReader


class TrimPreviewPanel:
    """嵌入式裁剪预览面板（常驻显示 + 可拖拽播放进度条）。"""

    PLACEHOLDER = "导入视频后，此处将实时预览裁剪片段"

    def __init__(self, parent: tk.Widget):
        self.parent = parent
        self.video_path: Optional[Path] = None
        self.trim_start = 0.0
        self.trim_end = 0.0
        self.trim_duration = 0.0
        self.current_time = 0.0
        self.playing = False
        self._after_id = None
        self._fps = 24.0
        self._photo = None
        self._internal_scale_update = False
        self._frame_reader: Optional[VideoFrameReader] = None
        self._audio_player = SyncedPreviewAudio()
        self._play_wall_start = 0.0
        self._play_video_start = 0.0
        self._had_audio = False
        self._last_frame_index = -1

        self.frame = ttk.LabelFrame(parent, text="裁剪片段预览", padding=6)
        self.frame.pack(fill=tk.X, pady=(0, 8))

        self._build_ui()
        self._show_placeholder()

    def _build_ui(self):
        video_wrap = ttk.Frame(self.frame, relief="sunken", borderwidth=1)
        video_wrap.pack(fill=tk.X)

        self.video_label = ttk.Label(
            video_wrap, text=self.PLACEHOLDER, anchor=tk.CENTER,
            font=('Microsoft YaHei', 9), foreground='#888'
        )
        self.video_label.pack(fill=tk.X, ipady=90)

        progress_frame = ttk.Frame(self.frame)
        progress_frame.pack(fill=tk.X, pady=(8, 4))

        self.current_time_label = ttk.Label(progress_frame, text="00:00", width=8)
        self.current_time_label.pack(side=tk.LEFT)

        self.progress_var = tk.DoubleVar(value=0)
        self.progress_scale = ttk.Scale(
            progress_frame,
            from_=0,
            to=0.1,
            variable=self.progress_var,
            orient=tk.HORIZONTAL,
            command=self._on_progress_drag,
        )
        self.progress_scale.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=6)
        self.progress_scale.bind("<ButtonPress-1>", lambda _e: self._stop_playback())

        self.total_time_label = ttk.Label(progress_frame, text="00:00", width=8)
        self.total_time_label.pack(side=tk.LEFT)

        btn_row = ttk.Frame(self.frame)
        btn_row.pack(fill=tk.X)

        self.play_btn = ttk.Button(btn_row, text="播放", command=self._toggle_play, width=10)
        self.play_btn.pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(btn_row, text="回到起点", command=self._restart, width=10).pack(side=tk.LEFT, padx=(0, 6))
        self.mute_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(btn_row, text="静音", variable=self.mute_var,
                        command=self._on_mute_toggle).pack(side=tk.LEFT)

        self.status_label = ttk.Label(
            btn_row, text="", foreground='#666', font=('Microsoft YaHei', 8)
        )
        self.status_label.pack(side=tk.LEFT, padx=(8, 0))

    def _close_reader(self):
        if self._frame_reader is not None:
            self._frame_reader.close()
            self._frame_reader = None
        self._last_frame_index = -1

    def _ensure_reader(self):
        if not self.video_path:
            return
        if self._frame_reader is None:
            self._frame_reader = VideoFrameReader(self.video_path)
            self._frame_reader.open()
            if self._frame_reader.fps > 0:
                self._fps = self._frame_reader.fps

    def _reset_play_clock(self):
        self._play_wall_start = time.perf_counter()
        self._play_video_start = self.current_time

    def _on_mute_toggle(self):
        if not self.playing:
            return
        if self.mute_var.get():
            self._audio_player.stop()
            self._had_audio = False
            self._play_video_start = self.current_time
            self._reset_play_clock()
        else:
            self._play_video_start = self.current_time
            self._had_audio = self._start_audio()

    def _start_audio(self):
        if not self.video_path or self.mute_var.get():
            self._had_audio = False
            return False
        abs_start = self.trim_start + self.current_time
        remaining = max(0.0, self.trim_duration - self.current_time)
        ok = self._audio_player.start(self.video_path, abs_start, remaining)
        self._had_audio = ok
        return ok

    def load_video(self, video_path: Path):
        self._stop_playback()
        self._close_reader()
        self.video_path = Path(video_path)
        self.trim_start = 0.0
        self.trim_end = 0.0
        self.trim_duration = 0.0
        self.current_time = 0.0

        try:
            info = probe_video(self.video_path)
            self._fps = float(info.get("fps") or 24.0)
            if self._fps <= 0:
                self._fps = 24.0
            self.status_label.config(
                text=f"已加载: {self.video_path.name} | FPS: {self._fps:.2f}",
                foreground='#666',
            )
        except Exception as e:
            self.video_path = None
            self.video_label.config(image="", text=f"无法读取视频:\n{e}")
            self.status_label.config(text="视频加载失败", foreground="red")
            return

    def clear(self):
        self._stop_playback()
        self._close_reader()
        self.video_path = None
        self._show_placeholder()
        self.status_label.config(text="")

    def set_trim_range(self, start: float, end: float, active_handle: str = "start"):
        if not self.video_path:
            return

        was_playing = self.playing
        if was_playing:
            self._stop_playback()

        self.trim_start = max(0.0, float(start))
        self.trim_end = max(self.trim_start, float(end))
        self.trim_duration = max(0.0, self.trim_end - self.trim_start)

        self.total_time_label.config(text=self._format_time(self.trim_duration))
        max_val = max(0.1, self.trim_duration)
        self.progress_scale.config(to=max_val)

        if active_handle == "end":
            preview_rel = max(0.0, self.trim_duration - 0.05)
        else:
            preview_rel = 0.0

        self.current_time = min(self.current_time, max(0.0, self.trim_duration - 0.05))
        if active_handle in ("start", "end"):
            self.current_time = preview_rel

        self._show_frame_at(self.current_time)

        if was_playing and self.trim_duration > 0:
            self._start_playback()

    def _show_placeholder(self):
        self.video_label.config(image="", text=self.PLACEHOLDER)
        self._photo = None
        self.current_time_label.config(text="00:00")
        self.total_time_label.config(text="00:00")
        self._set_progress_value(0)

    @staticmethod
    def _format_time(seconds: float) -> str:
        seconds = max(0.0, seconds)
        mins = int(seconds // 60)
        secs = int(seconds % 60)
        return f"{mins:02d}:{secs:02d}"

    def _set_progress_value(self, value: float):
        self._internal_scale_update = True
        self.progress_var.set(value)
        self._internal_scale_update = False

    def _show_frame_at(self, rel_time: float, *, use_reader: bool = True, force: bool = False):
        if not self.video_path:
            return

        rel_time = max(0.0, min(rel_time, max(0.0, self.trim_duration)))
        abs_time = self.trim_start + rel_time
        frame_index = max(0, int(abs_time * self._fps))

        if not force and frame_index == self._last_frame_index:
            self.current_time = rel_time
            self.current_time_label.config(text=self._format_time(rel_time))
            self._set_progress_value(rel_time)
            return

        self.current_time = rel_time
        img = None
        if use_reader:
            self._ensure_reader()
            if self._frame_reader:
                img = self._frame_reader.get_frame_at_time(abs_time)

        if img is None:
            from src.video_utils import extract_frame_image
            img = extract_frame_image(self.video_path, abs_time)

        if img is None:
            self.status_label.config(text="帧读取失败，请检查视频格式或 FFmpeg", foreground="red")
            return

        self._last_frame_index = frame_index
        self._photo = ImageTk.PhotoImage(img)
        self.video_label.config(image=self._photo, text="")
        self.current_time_label.config(text=self._format_time(rel_time))
        self._set_progress_value(rel_time)

    def _on_progress_drag(self, value):
        if self._internal_scale_update:
            return
        self._stop_playback()
        self._last_frame_index = -1
        self._show_frame_at(float(value), force=True)

    def _toggle_play(self):
        if self.playing:
            self._stop_playback()
        else:
            self._start_playback()

    def _restart(self):
        self._stop_playback()
        self._last_frame_index = -1
        self._show_frame_at(0.0, force=True)

    def _start_playback(self):
        if not self.video_path or self.trim_duration <= 0:
            return
        if self.current_time >= self.trim_duration - (1.0 / self._fps):
            self.current_time = 0.0

        self._ensure_reader()
        self._reset_play_clock()
        self._last_frame_index = -1
        self.playing = True
        self.play_btn.config(text="暂停")

        has_audio = self._start_audio()
        if has_audio:
            self.status_label.config(text="播放中（音画同步）...")
        elif self.mute_var.get():
            self.status_label.config(text="播放中（静音）...")
        else:
            self.status_label.config(text="播放中（无音频）...")

        self._play_step()

    def _stop_playback(self):
        self.playing = False
        self._had_audio = False
        self._audio_player.stop()
        self.play_btn.config(text="播放")
        if self._after_id is not None:
            try:
                self.frame.winfo_toplevel().after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None

    def _get_playback_time(self) -> float:
        if self._had_audio and not self.mute_var.get():
            audio_t = self._audio_player.get_playback_time()
            if audio_t is not None:
                return self._play_video_start + audio_t
            if not self._audio_player.is_playing():
                return self.trim_duration
        elapsed = time.perf_counter() - self._play_wall_start
        return self._play_video_start + elapsed

    def _ms_until_next_frame(self, rel_time: float) -> int:
        abs_time = self.trim_start + rel_time
        frame_index = max(0, int(abs_time * self._fps))
        next_rel = ((frame_index + 1) / self._fps) - self.trim_start
        delta = max(next_rel - rel_time, 1.0 / self._fps)
        return max(1, int(delta * 1000))

    def _play_step(self):
        if not self.playing:
            return

        self.current_time = self._get_playback_time()

        if self.current_time >= self.trim_duration:
            self._stop_playback()
            self.current_time = max(0.0, self.trim_duration)
            self._show_frame_at(self.current_time, force=True)
            self.status_label.config(text="播放结束")
            return

        self._show_frame_at(self.current_time)

        interval = self._ms_until_next_frame(self.current_time)
        self._after_id = self.frame.winfo_toplevel().after(interval, self._play_step)

    def destroy(self):
        self._stop_playback()
        self._audio_player.stop()
        self._close_reader()
        self.frame.destroy()
