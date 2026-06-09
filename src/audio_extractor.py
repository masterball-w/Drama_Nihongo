import json
import os
import subprocess
from pathlib import Path
from typing import Optional
from moviepy.editor import VideoFileClip
from src.config import VIDEO_CONFIG, TEMP_DIR
from src.video_utils import probe_video


class AudioExtractor:
    def __init__(self, output_dir: Optional[Path] = None):
        self.output_dir = output_dir or TEMP_DIR
        self.output_dir.mkdir(exist_ok=True, parents=True)

    def extract_audio_ffmpeg(self, video_path: Path, output_path: Optional[Path] = None) -> Path:
        video_path = Path(video_path)
        if output_path is None:
            output_path = self.output_dir / f"{video_path.stem}.wav"

        cmd = [
            "ffmpeg",
            "-i", str(video_path),
            "-vn",
            "-acodec", "pcm_s16le",
            "-ar", str(VIDEO_CONFIG["audio_sample_rate"]),
            "-ac", str(VIDEO_CONFIG["audio_channels"]),
            "-y",
            str(output_path)
        ]

        subprocess.run(cmd, check=True, capture_output=True)
        return output_path

    def extract_audio_moviepy(self, video_path: Path, output_path: Optional[Path] = None) -> Path:
        video_path = Path(video_path)
        if output_path is None:
            output_path = self.output_dir / f"{video_path.stem}.wav"

        video = VideoFileClip(str(video_path))
        audio = video.audio
        audio.write_audiofile(
            str(output_path),
            fps=VIDEO_CONFIG["audio_sample_rate"],
            nbytes=2,
            codec='pcm_s16le',
            verbose=False,
            logger=None
        )
        audio.close()
        video.close()

        return output_path

    def get_video_info(self, video_path: Path) -> dict:
        video_path = Path(video_path)
        probe_error = None
        try:
            return probe_video(video_path)
        except Exception as e:
            probe_error = e

        try:
            video = VideoFileClip(str(video_path))
            try:
                info = {
                    "duration": video.duration,
                    "fps": video.fps,
                    "width": video.w,
                    "height": video.h,
                    "has_audio": video.audio is not None,
                }
                if info["duration"] and info["duration"] > 0:
                    return info
            finally:
                video.close()
        except Exception as moviepy_error:
            if probe_error:
                raise RuntimeError(f"FFprobe: {probe_error} | MoviePy: {moviepy_error}") from probe_error
            raise

        if probe_error:
            raise RuntimeError(str(probe_error))
        raise RuntimeError("无法读取视频信息")

    def compress_video(self, video_path: Path, output_path: Optional[Path] = None,
                       crf: int = 28, preset: str = "medium") -> Path:
        video_path = Path(video_path)
        if output_path is None:
            output_path = self.output_dir / f"{video_path.stem}_compressed.mp4"

        cmd = [
            "ffmpeg",
            "-i", str(video_path),
            "-c:v", "libx264",
            "-crf", str(crf),
            "-preset", preset,
            "-c:a", "copy",
            "-y",
            str(output_path)
        ]

        subprocess.run(cmd, check=True, capture_output=True)
        return output_path
