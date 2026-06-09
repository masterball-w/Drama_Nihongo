import os
import subprocess
import threading
from pathlib import Path
from typing import Optional

from src.config import TEMP_DIR
from src.video_utils import resolve_ffmpeg_tool

_AUDIO_DIR = TEMP_DIR / "_preview_audio"


class SyncedPreviewAudio:
    """与画面同步的预览音频（sounddevice 流式播放，可查询精确播放位置）。"""

    def __init__(self):
        self._wav_path: Optional[Path] = None
        self._stream = None
        self._sf = None
        self._samplerate = 48000
        self._channels = 2
        self._playhead = 0
        self._total_frames = 0
        self._lock = threading.Lock()
        self._playing = False

    def _extract_wav(self, video_path: Path, abs_start: float, duration: float,
                     output_path: Path) -> bool:
        ffmpeg = resolve_ffmpeg_tool("ffmpeg")
        cmd = [
            ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-ss", str(max(0.0, abs_start)),
            "-i", str(video_path),
            "-t", str(duration),
            "-vn", "-acodec", "pcm_s16le", "-ar", "48000", "-ac", "2",
            str(output_path),
        ]
        popen_kwargs = {
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
        }
        if os.name == "nt":
            popen_kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        try:
            result = subprocess.run(cmd, **popen_kwargs)
            return result.returncode == 0 and output_path.exists() and output_path.stat().st_size > 0
        except OSError:
            return False

    def start(self, video_path: Path, abs_start: float, duration: float) -> bool:
        self.stop()
        if duration <= 0:
            return False

        try:
            import sounddevice as sd
            import soundfile as sf
        except ImportError:
            return False

        _AUDIO_DIR.mkdir(parents=True, exist_ok=True)
        wav_path = _AUDIO_DIR / (
            f"{video_path.stem}_{int(abs_start * 1000)}_{int(duration * 1000)}.wav"
        )

        if not wav_path.exists():
            if not self._extract_wav(video_path, abs_start, duration, wav_path):
                return False

        try:
            sf_file = sf.SoundFile(str(wav_path))
            self._sf = sf_file
            self._samplerate = sf_file.samplerate
            self._channels = sf_file.channels
            self._total_frames = sf_file.frames
            self._wav_path = wav_path
            self._playhead = 0
            self._playing = True

            def _callback(outdata, frames, _time, status):
                del _time, status
                with self._lock:
                    if self._sf is None:
                        outdata.fill(0)
                        raise sd.CallbackStop()

                    chunk = self._sf.read(frames, dtype="float32", always_2d=True)
                    got = len(chunk)
                    if got == 0:
                        outdata.fill(0)
                        self._playing = False
                        raise sd.CallbackStop()

                    if got < frames:
                        outdata[:got] = chunk
                        outdata[got:] = 0
                        self._playhead += got
                        self._playing = False
                        raise sd.CallbackStop()

                    outdata[:] = chunk
                    self._playhead += got

            self._stream = sd.OutputStream(
                samplerate=self._samplerate,
                channels=self._channels,
                callback=_callback,
                finished_callback=lambda: setattr(self, "_playing", False),
            )
            self._stream.start()
            return True
        except Exception:
            self.stop()
            return False

    def get_playback_time(self) -> Optional[float]:
        if not self._playing or self._samplerate <= 0:
            return None
        with self._lock:
            return self._playhead / self._samplerate

    def is_playing(self) -> bool:
        if not self._playing:
            return False
        if self._stream is not None:
            return self._stream.active
        return self._playing

    def stop(self):
        self._playing = False
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None
        if self._sf is not None:
            try:
                self._sf.close()
            except Exception:
                pass
            self._sf = None
        self._playhead = 0
        self._total_frames = 0
        self._wav_path = None
