import json
import subprocess
from pathlib import Path
from typing import List, Optional, Tuple
from PIL import Image

if not hasattr(Image, 'ANTIALIAS'):
    Image.ANTIALIAS = Image.LANCZOS

from moviepy.editor import (
    VideoFileClip, ImageClip, CompositeVideoClip,
    concatenate_videoclips, clips_array
)
from src.config import VIDEO_CONFIG, OUTPUT_DIR, TEMP_DIR, OUTPUT_CONFIG, VIDEO_TRANSITION_CONFIG
from src.stt_processor import SubtitleSegment


class VideoComposer:
    def __init__(self, output_dir: Optional[Path] = None, temp_dir: Optional[Path] = None):
        self.output_dir = output_dir or OUTPUT_DIR
        self.temp_dir = temp_dir or TEMP_DIR
        self.output_dir.mkdir(exist_ok=True, parents=True)
        self.temp_dir.mkdir(exist_ok=True, parents=True)

    def _create_bottom_video(self, segments: List[SubtitleSegment],
                             frame_dir: Path, silent_frame_path: Path,
                             total_duration: float,
                             crossfade_duration: float = None) -> VideoFileClip:
        clips = []
        current_time = 0.0
        crossfade = crossfade_duration
        if crossfade is None:
            crossfade = VIDEO_TRANSITION_CONFIG.get("crossfade_duration", 0.0)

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
                if crossfade > 0 and len(clips) > 0 and duration > crossfade:
                    clip = clip.crossfadein(crossfade)
                clips.append(clip)
                current_time = segment.end_time

        if current_time < total_duration:
            silent_duration = total_duration - current_time
            silent_clip = ImageClip(str(silent_frame_path), duration=silent_duration)
            clips.append(silent_clip)

        if not clips:
            return None

        if crossfade > 0 and len(clips) > 1:
            bottom_video = concatenate_videoclips(clips, method="compose", padding=-crossfade)
        else:
            bottom_video = concatenate_videoclips(clips, method="compose")

        return bottom_video

    def _process_video_for_vertical(self, video: VideoFileClip, target_width: int, 
                                     target_height: int, crop_mode: str = "fit") -> VideoFileClip:
        target_ratio = target_height / target_width
        video_ratio = video.h / video.w
        
        if crop_mode == "fit":
            if video_ratio > target_ratio:
                new_width = int(target_height / video_ratio)
                resized = video.resize(height=target_height)
                if new_width < target_width:
                    from moviepy.editor import CompositeVideoClip, ColorClip
                    bg = ColorClip(size=(target_width, target_height), color=(0, 0, 0))
                    bg = bg.set_duration(video.duration)
                    x_offset = (target_width - new_width) // 2
                    result = CompositeVideoClip([bg, resized.set_position((x_offset, 0))])
                else:
                    x_offset = (resized.w - target_width) // 2
                    result = resized.crop(x1=x_offset, x2=x_offset + target_width)
            else:
                new_height = int(target_width * video_ratio)
                resized = video.resize(width=target_width)
                if new_height < target_height:
                    from moviepy.editor import CompositeVideoClip, ColorClip
                    bg = ColorClip(size=(target_width, target_height), color=(0, 0, 0))
                    bg = bg.set_duration(video.duration)
                    y_offset = (target_height - new_height) // 2
                    result = CompositeVideoClip([bg, resized.set_position((0, y_offset))])
                else:
                    y_offset = (resized.h - target_height) // 2
                    result = resized.crop(y1=y_offset, y2=y_offset + target_height)
            return result
        
        elif crop_mode == "crop_center":
            if video_ratio > target_ratio:
                new_height = int(target_width * video_ratio)
                scale = target_width / video.w
                resized = video.resize(width=target_width)
                y_center = resized.h / 2
                y1 = int(y_center - target_height / 2)
                y2 = int(y_center + target_height / 2)
                if y1 < 0:
                    from moviepy.editor import CompositeVideoClip, ColorClip
                    bg = ColorClip(size=(target_width, target_height), color=(0, 0, 0))
                    bg = bg.set_duration(video.duration)
                    y_offset = (target_height - resized.h) // 2
                    result = CompositeVideoClip([bg, resized.set_position((0, y_offset))])
                else:
                    result = resized.crop(y1=y1, y2=y2)
            else:
                resized = video.resize(height=target_height)
                x_center = resized.w / 2
                x1 = int(x_center - target_width / 2)
                x2 = int(x_center + target_width / 2)
                if x1 < 0:
                    from moviepy.editor import CompositeVideoClip, ColorClip
                    bg = ColorClip(size=(target_width, target_height), color=(0, 0, 0))
                    bg = bg.set_duration(video.duration)
                    x_offset = (target_width - resized.w) // 2
                    result = CompositeVideoClip([bg, resized.set_position((x_offset, 0))])
                else:
                    result = resized.crop(x1=x1, x2=x2)
            return result
        
        elif crop_mode == "crop_top":
            if video_ratio > target_ratio:
                resized = video.resize(width=target_width)
                result = resized.crop(y1=0, y2=target_height)
                if result.h < target_height:
                    from moviepy.editor import CompositeVideoClip, ColorClip
                    bg = ColorClip(size=(target_width, target_height), color=(0, 0, 0))
                    bg = bg.set_duration(video.duration)
                    y_offset = (target_height - resized.h) // 2
                    result = CompositeVideoClip([bg, resized.set_position((0, y_offset))])
            else:
                resized = video.resize(height=target_height)
                x_center = resized.w / 2
                x1 = int(x_center - target_width / 2)
                x2 = int(x_center + target_width / 2)
                if x1 < 0:
                    from moviepy.editor import CompositeVideoClip, ColorClip
                    bg = ColorClip(size=(target_width, target_height), color=(0, 0, 0))
                    bg = bg.set_duration(video.duration)
                    x_offset = (target_width - resized.w) // 2
                    result = CompositeVideoClip([bg, resized.set_position((x_offset, 0))])
                else:
                    result = resized.crop(x1=x1, x2=x2)
            return result
        
        elif crop_mode == "crop_bottom":
            if video_ratio > target_ratio:
                resized = video.resize(width=target_width)
                y1 = resized.h - target_height
                if y1 < 0:
                    from moviepy.editor import CompositeVideoClip, ColorClip
                    bg = ColorClip(size=(target_width, target_height), color=(0, 0, 0))
                    bg = bg.set_duration(video.duration)
                    y_offset = (target_height - resized.h) // 2
                    result = CompositeVideoClip([bg, resized.set_position((0, y_offset))])
                else:
                    result = resized.crop(y1=y1, y2=resized.h)
            else:
                resized = video.resize(height=target_height)
                x_center = resized.w / 2
                x1 = int(x_center - target_width / 2)
                x2 = int(x_center + target_width / 2)
                if x1 < 0:
                    from moviepy.editor import CompositeVideoClip, ColorClip
                    bg = ColorClip(size=(target_width, target_height), color=(0, 0, 0))
                    bg = bg.set_duration(video.duration)
                    x_offset = (target_width - resized.w) // 2
                    result = CompositeVideoClip([bg, resized.set_position((x_offset, 0))])
                else:
                    result = resized.crop(x1=x1, x2=x2)
            return result
        
        else:
            return video.resize(width=target_width)

    def compose(self, video_path: str, frames_dir: str, silent_frame: str,
                segments: List[SubtitleSegment], output_path: Optional[str] = None,
                vertical_mode: bool = True, crop_mode: str = "fit") -> Path:
        video_path = Path(video_path)
        frames_dir = Path(frames_dir)
        silent_frame = Path(silent_frame)

        if output_path is None:
            output_path = self.output_dir / f"{video_path.stem}_explained.mp4"
        else:
            output_path = Path(output_path)

        original = VideoFileClip(str(video_path))

        bottom_video = self._create_bottom_video(
            segments, frames_dir, silent_frame, original.duration
        )

        if bottom_video is None:
            original.close()
            raise ValueError("Failed to create bottom video")

        if vertical_mode:
            output_width = OUTPUT_CONFIG["width"]
            output_height = OUTPUT_CONFIG["height"]
            video_height = int(output_height * OUTPUT_CONFIG["video_ratio"])
            explanation_height = int(output_height * OUTPUT_CONFIG["explanation_ratio"])

            original = self._process_video_for_vertical(original, output_width, video_height, crop_mode)
            bottom_video = bottom_video.resize(width=output_width)
            
            if bottom_video.h != explanation_height:
                bottom_video = bottom_video.resize(height=explanation_height)

            final_video = clips_array([[original], [bottom_video]])
        else:
            if original.w != bottom_video.w:
                bottom_video = bottom_video.resize(width=original.w)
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

    def compose_vertical(self, original_video_path: Path,
                         segments: List[SubtitleSegment],
                         frame_dir: Path,
                         silent_frame_path: Path,
                         output_path: Optional[Path] = None,
                         bottom_height: Optional[int] = None) -> Path:
        return self.compose(
            video_path=str(original_video_path),
            frames_dir=str(frame_dir),
            silent_frame=str(silent_frame_path),
            segments=segments,
            output_path=str(output_path) if output_path else None,
            vertical_mode=True
        )

    def compose_with_ffmpeg(self, original_video_path: Path,
                            segments: List[SubtitleSegment],
                            frame_dir: Path,
                            silent_frame_path: Path,
                            output_path: Optional[Path] = None,
                            vertical_mode: bool = True) -> Path:
        original_video_path = Path(original_video_path)
        frame_dir = Path(frame_dir)
        silent_frame_path = Path(silent_frame_path)

        if output_path is None:
            output_path = self.output_dir / f"{original_video_path.stem}_output.mp4"

        output_width = OUTPUT_CONFIG["width"]
        output_height = OUTPUT_CONFIG["height"]
        video_height = int(output_height * OUTPUT_CONFIG["video_ratio"])
        explanation_height = int(output_height * OUTPUT_CONFIG["explanation_ratio"])

        temp_bottom_video = self.temp_dir / "bottom_video.mp4"
        temp_cropped_video = self.temp_dir / "cropped_video.mp4"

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
            "ffmpeg", "-y",
            "-f", "concat", "-safe", "0",
            "-i", str(concat_list),
            "-vf", f"scale={output_width}:{explanation_height}:force_original_aspect_ratio=decrease,pad={output_width}:{explanation_height}:(ow-iw)/2:(oh-ih)/2",
            "-c:v", "libx264", "-preset", "medium",
            "-pix_fmt", "yuv420p",
            str(temp_bottom_video)
        ]
        subprocess.run(cmd, check=True, capture_output=True)

        target_ratio = video_height / output_width
        
        cmd = [
            "ffmpeg", "-y",
            "-i", str(original_video_path),
            "-vf", f"scale={output_width}:{video_height}:force_original_aspect_ratio=increase,crop={output_width}:{video_height}",
            "-c:v", "libx264", "-preset", "medium",
            "-c:a", "aac",
            str(temp_cropped_video)
        ]
        subprocess.run(cmd, check=True, capture_output=True)

        cmd_stack = [
            "ffmpeg", "-y",
            "-i", str(temp_cropped_video),
            "-i", str(temp_bottom_video),
            "-filter_complex", "[0:v][1:v]vstack=inputs=2[v]",
            "-map", "[v]",
            "-map", "0:a",
            "-c:v", "libx264", "-preset", "medium",
            "-c:a", "aac",
            str(output_path)
        ]
        subprocess.run(cmd_stack, check=True, capture_output=True)

        return output_path

    def crop_video_clip(self, input_path: Path, output_path: Path,
                        start_time: float, end_time: float,
                        vertical_mode: bool = True) -> Path:
        input_path = Path(input_path)
        output_path = Path(output_path)

        output_width = OUTPUT_CONFIG["width"]
        output_height = OUTPUT_CONFIG["height"]
        video_height = int(output_height * OUTPUT_CONFIG["video_ratio"])

        if vertical_mode:
            target_ratio = video_height / output_width
            
            cmd = [
                "ffmpeg", "-y",
                "-ss", str(start_time),
                "-i", str(input_path),
                "-to", str(end_time - start_time),
                "-vf", f"scale={output_width}:{video_height}:force_original_aspect_ratio=increase,crop={output_width}:{video_height}",
                "-c:v", "libx264", "-preset", "medium",
                "-c:a", "aac",
                str(output_path)
            ]
        else:
            cmd = [
                "ffmpeg", "-y",
                "-ss", str(start_time),
                "-i", str(input_path),
                "-to", str(end_time - start_time),
                "-c:v", "libx264", "-preset", "medium",
                "-c:a", "aac",
                str(output_path)
            ]

        subprocess.run(cmd, check=True, capture_output=True)
        return output_path

    def get_video_duration(self, video_path: Path) -> float:
        video_path = Path(video_path)
        video = VideoFileClip(str(video_path))
        duration = video.duration
        video.close()
        return duration
