import json
from pathlib import Path
from typing import List, Optional, Tuple
from moviepy.editor import (
    VideoFileClip, ImageClip, CompositeVideoClip,
    concatenate_videoclips, clips_array
)
from src.config import VIDEO_CONFIG, OUTPUT_DIR, TEMP_DIR
from src.stt_processor import SubtitleSegment


class VideoComposer:
    def __init__(self, output_dir: Optional[Path] = None, temp_dir: Optional[Path] = None):
        self.output_dir = output_dir or OUTPUT_DIR
        self.temp_dir = temp_dir or TEMP_DIR
        self.output_dir.mkdir(exist_ok=True, parents=True)
        self.temp_dir.mkdir(exist_ok=True, parents=True)

    def _create_bottom_video(self, segments: List[SubtitleSegment],
                             frame_dir: Path, silent_frame_path: Path,
                             total_duration: float) -> VideoFileClip:
        clips = []
        current_time = 0.0

        frame_dir = Path(frame_dir)

        for segment in segments:
            if segment.start_time > current_time:
                silent_duration = segment.start_time - current_time
                silent_clip = ImageClip(str(silent_frame_path), duration=silent_duration)
                clips.append(silent_clip)
                current_time = segment.start_time

            frame_path = frame_dir / f"frame_{segment.id:04d}.png"

            if frame_path.exists():
                duration = segment.end_time - segment.start_time
                clip = ImageClip(str(frame_path), duration=duration)
                clips.append(clip)
                current_time = segment.end_time

        if current_time < total_duration:
            silent_duration = total_duration - current_time
            silent_clip = ImageClip(str(silent_frame_path), duration=silent_duration)
            clips.append(silent_clip)

        if not clips:
            return None

        bottom_video = concatenate_videoclips(clips, method="compose")

        return bottom_video

    def compose_vertical(self, original_video_path: Path,
                         segments: List[SubtitleSegment],
                         frame_dir: Path,
                         silent_frame_path: Path,
                         output_path: Optional[Path] = None,
                         bottom_height: Optional[int] = None) -> Path:
        original_video_path = Path(original_video_path)
        frame_dir = Path(frame_dir)
        silent_frame_path = Path(silent_frame_path)

        if output_path is None:
            output_path = self.output_dir / f"{original_video_path.stem}_output.mp4"

        original = VideoFileClip(str(original_video_path))

        bottom_video = self._create_bottom_video(
            segments, frame_dir, silent_frame_path, original.duration
        )

        if bottom_video is None:
            original.close()
            raise ValueError("Failed to create bottom video")

        if bottom_height:
            bottom_video = bottom_video.resize(height=bottom_height)

        final_height = original.h + bottom_video.h
        final_width = max(original.w, bottom_video.w)

        if original.w != bottom_video.w:
            original = original.resize(width=final_width)
            bottom_video = bottom_video.resize(width=final_width)

        final_video = clips_array([[original], [bottom_video]])

        final_video = final_video.set_audio(original.audio)

        final_video.write_videofile(
            str(output_path),
            fps=VIDEO_CONFIG["output_fps"],
            codec=VIDEO_CONFIG["output_codec"],
            audio_codec=VIDEO_CONFIG["audio_codec"],
            threads=4,
            preset='medium',
            verbose=False,
            logger=None
        )

        original.close()
        bottom_video.close()
        final_video.close()

        return output_path

    def compose_with_ffmpeg(self, original_video_path: Path,
                            segments: List[SubtitleSegment],
                            frame_dir: Path,
                            silent_frame_path: Path,
                            output_path: Optional[Path] = None) -> Path:
        import subprocess

        original_video_path = Path(original_video_path)
        frame_dir = Path(frame_dir)
        silent_frame_path = Path(silent_frame_path)

        if output_path is None:
            output_path = self.output_dir / f"{original_video_path.stem}_output.mp4"

        temp_bottom_video = self.temp_dir / "bottom_video.mp4"

        concat_list = self.temp_dir / "concat_list.txt"
        current_time = 0.0

        with open(concat_list, 'w', encoding='utf-8') as f:
            for segment in segments:
                if segment.start_time > current_time:
                    duration = segment.start_time - current_time
                    f.write(f"file '{silent_frame_path}'\n")
                    f.write(f"duration {duration}\n")
                    current_time = segment.start_time

                frame_path = frame_dir / f"frame_{segment.id:04d}.png"
                duration = segment.end_time - segment.start_time
                f.write(f"file '{frame_path}'\n")
                f.write(f"duration {duration}\n")
                current_time = segment.end_time

        cmd = [
            "ffmpeg",
            "-f", "concat",
            "-safe", "0",
            "-i", str(concat_list),
            "-vsync", "vfr",
            "-pix_fmt", "yuv420p",
            "-c:v", "libx264",
            "-preset", "medium",
            "-y",
            str(temp_bottom_video)
        ]

        subprocess.run(cmd, check=True, capture_output=True)

        cmd_stack = [
            "ffmpeg",
            "-i", str(original_video_path),
            "-i", str(temp_bottom_video),
            "-filter_complex", "[0:v][1:v]vstack=inputs=2[v]",
            "-map", "[v]",
            "-map", "0:a",
            "-c:v", "libx264",
            "-preset", "medium",
            "-c:a", "aac",
            "-y",
            str(output_path)
        ]

        subprocess.run(cmd_stack, check=True, capture_output=True)

        return output_path

    def get_video_duration(self, video_path: Path) -> float:
        video_path = Path(video_path)
        video = VideoFileClip(str(video_path))
        duration = video.duration
        video.close()
        return duration
