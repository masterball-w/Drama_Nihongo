import io
import json
import os
import re
import shutil
import subprocess
from fractions import Fraction
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from PIL import Image

_SUBPROCESS_TEXT_KWARGS = {
    "text": True,
    "encoding": "utf-8",
    "errors": "replace",
}


def _run_subprocess(cmd: List[str], *, check: bool = False) -> subprocess.CompletedProcess:
    """统一 subprocess 调用，避免 Windows GBK 解码导致 stdout 为 None。"""
    return subprocess.run(cmd, capture_output=True, check=check, **_SUBPROCESS_TEXT_KWARGS)


def _candidate_bin_dirs() -> List[Path]:
    dirs: List[Path] = []
    for key in ("FFMPEG_PATH", "PATH"):
        if key == "FFMPEG_PATH":
            from src.config import FFMPEG_PATH
            if FFMPEG_PATH:
                dirs.append(Path(FFMPEG_PATH))
            continue
        path_val = os.environ.get("PATH", "")
        for part in path_val.split(os.pathsep):
            if part:
                dirs.append(Path(part))

    local_app = os.environ.get("LOCALAPPDATA", "")
    if local_app:
        dirs.append(Path(local_app) / "Microsoft" / "WinGet" / "Links")

    program_files = os.environ.get("ProgramFiles", "")
    if program_files:
        dirs.extend([
            Path(program_files) / "ffmpeg" / "bin",
            Path(program_files) / "FFmpeg" / "bin",
        ])

    seen = set()
    unique: List[Path] = []
    for d in dirs:
        key = str(d).lower()
        if key not in seen:
            seen.add(key)
            unique.append(d)
    return unique


def resolve_ffmpeg_tool(name: str) -> str:
    """解析 ffmpeg/ffprobe 可执行文件绝对路径。"""
    exe_name = f"{name}.exe" if os.name == "nt" else name

    found = shutil.which(name)
    if found:
        return found

    for directory in _candidate_bin_dirs():
        candidate = directory / exe_name
        if candidate.exists():
            return str(candidate)

    raise FileNotFoundError(
        f"未找到 {name}。请安装 FFmpeg 并将其 bin 目录加入系统 PATH。"
    )


def _run_probe_json(video_path: Path, ffprobe: str) -> Dict[str, Any]:
    cmd = [
        ffprobe, "-v", "quiet",
        "-print_format", "json",
        "-show_format", "-show_streams",
        str(video_path),
    ]
    result = _run_subprocess(cmd)
    if result.returncode != 0:
        err = (result.stderr or result.stdout or "").strip()
        raise RuntimeError(err or f"ffprobe 返回码 {result.returncode}")

    stdout = result.stdout or ""
    if not stdout.strip():
        raise RuntimeError("ffprobe 未返回任何数据")
    return json.loads(stdout)


def _parse_fraction_rate(rate: Any) -> float:
    try:
        if rate is None:
            return 24.0
        text = str(rate)
        if "/" in text:
            value = float(Fraction(text))
        else:
            value = float(text)
        return value if value > 0 else 24.0
    except (ValueError, ZeroDivisionError):
        return 24.0


def _parse_duration_value(raw: Any) -> Optional[float]:
    if raw is None:
        return None
    try:
        if isinstance(raw, str) and ":" in raw:
            parts = raw.split(":")
            if len(parts) == 3:
                h, m, s = parts
                value = int(h) * 3600 + int(m) * 60 + float(s)
            else:
                return None
        else:
            value = float(raw)
        return value if value > 0 else None
    except (TypeError, ValueError):
        return None


def _duration_from_ffmpeg_stderr(video_path: Path, ffmpeg: str) -> float:
    cmd = [ffmpeg, "-hide_banner", "-i", str(video_path), "-f", "null", "-"]
    result = _run_subprocess(cmd)
    stderr = result.stderr or ""
    match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", stderr)
    if not match:
        return 0.0
    hours, minutes, seconds = match.groups()
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def _extract_duration(data: Dict[str, Any], video_path: Path, ffmpeg: str) -> float:
    fmt = data.get("format", {})
    candidates: List[Any] = []

    for key in ("duration",):
        if fmt.get(key):
            candidates.append(fmt.get(key))

    fmt_tags = fmt.get("tags") or {}
    for key in ("DURATION", "DURATION-eng"):
        if fmt_tags.get(key):
            candidates.append(fmt_tags[key])

    for stream in data.get("streams", []):
        if stream.get("duration"):
            candidates.append(stream["duration"])
        tags = stream.get("tags") or {}
        for key in ("DURATION", "DURATION-eng"):
            if tags.get(key):
                candidates.append(tags[key])

    for raw in candidates:
        value = _parse_duration_value(raw)
        if value:
            return value

    return _duration_from_ffmpeg_stderr(video_path, ffmpeg)


def probe_video(video_path: Path) -> Dict[str, Any]:
    """使用 ffprobe 读取视频信息，兼容 mkv/mp4/avi 等格式。"""
    video_path = Path(video_path)
    if not video_path.exists():
        raise FileNotFoundError(f"视频文件不存在: {video_path}")

    ffprobe = resolve_ffmpeg_tool("ffprobe")
    ffmpeg = resolve_ffmpeg_tool("ffmpeg")
    data = _run_probe_json(video_path, ffprobe)

    duration = _extract_duration(data, video_path, ffmpeg)
    width = 0
    height = 0
    fps = 24.0
    has_audio = False

    for stream in data.get("streams", []):
        codec_type = stream.get("codec_type")
        if codec_type == "audio":
            has_audio = True
        if codec_type == "video" and width == 0:
            width = int(stream.get("width") or 0)
            height = int(stream.get("height") or 0)
            rate = stream.get("avg_frame_rate") or stream.get("r_frame_rate") or "24/1"
            fps = _parse_fraction_rate(rate)

    if duration <= 0:
        raise ValueError(
            "无法获取视频时长。文件可能损坏，或 FFmpeg 无法解析该 MKV 容器。"
        )

    return {
        "duration": duration,
        "fps": fps,
        "width": width,
        "height": height,
        "has_audio": has_audio,
    }


class VideoFrameReader:
    """视频帧读取器：播放时顺序读帧，拖动时单帧定位。"""

    def __init__(self, video_path: Path):
        self.video_path = Path(video_path)
        self._reader: Any = None
        self.fps = 24.0
        self._last_index = -1

    def open(self):
        self.close()
        try:
            import imageio.v2 as imageio
            self._reader = imageio.get_reader(str(self.video_path), "ffmpeg")
            meta = self._reader.get_meta_data()
            self.fps = _parse_fraction_rate(meta.get("fps"))
        except Exception:
            self._reader = None
            info = probe_video(self.video_path)
            self.fps = float(info.get("fps") or 24.0)

    def close(self):
        if self._reader is not None:
            try:
                self._reader.close()
            except Exception:
                pass
            self._reader = None
        self._last_index = -1

    def get_frame_at_time(
        self,
        abs_time: float,
        max_width: int = 640,
        max_height: int = 280,
    ) -> Optional[Image.Image]:
        frame_index = max(0, int(abs_time * self.fps))

        if self._reader is not None:
            try:
                frame = self._reader.get_data(frame_index)
                self._last_index = frame_index
                img = Image.fromarray(frame).convert("RGB")
                img.thumbnail((max_width, max_height), Image.LANCZOS)
                return img
            except Exception:
                self._last_index = -1

        return extract_frame_image(self.video_path, abs_time, max_width, max_height)


def extract_frame_image(
    video_path: Path,
    timestamp: float,
    max_width: int = 640,
    max_height: int = 280,
) -> Optional[Image.Image]:
    """使用 ffmpeg 抽取指定时间点的画面，兼容 mkv 等容器格式。"""
    video_path = Path(video_path)
    timestamp = max(0.0, timestamp)
    ffmpeg = resolve_ffmpeg_tool("ffmpeg")

    cmd = [
        ffmpeg, "-hide_banner", "-loglevel", "error",
        "-ss", str(timestamp),
        "-i", str(video_path),
        "-frames:v", "1",
        "-vf", (
            f"scale={max_width}:{max_height}:"
            "force_original_aspect_ratio=decrease"
        ),
        "-f", "image2pipe",
        "-vcodec", "png",
        "pipe:1",
    ]

    try:
        result = subprocess.run(cmd, capture_output=True, check=True)
        if not result.stdout:
            return None
        return Image.open(io.BytesIO(result.stdout)).convert("RGB")
    except (subprocess.CalledProcessError, OSError, ValueError):
        return None

