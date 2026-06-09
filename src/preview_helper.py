import subprocess
from pathlib import Path
from typing import Optional, Tuple

from PIL import Image

from src.config import OUTPUT_CONFIG


def extract_video_frame(
    video_path: Path,
    timestamp: float,
    output_path: Path,
    width: int,
    height: int,
) -> Optional[Path]:
    video_path = Path(video_path)
    output_path = Path(output_path)
    output_path.parent.mkdir(exist_ok=True, parents=True)

    cmd = [
        "ffmpeg", "-y",
        "-ss", str(max(0, timestamp)),
        "-i", str(video_path),
        "-frames:v", "1",
        "-vf", f"scale={width}:{height}:force_original_aspect_ratio=increase,"
               f"crop={width}:{height}",
        str(output_path),
    ]
    try:
        subprocess.run(cmd, check=True, capture_output=True)
        return output_path if output_path.exists() else None
    except subprocess.CalledProcessError:
        return None


def compose_vertical_preview(
    video_frame_path: Path,
    explanation_frame_path: Path,
    output_path: Optional[Path] = None,
    preview_width: int = 480,
) -> Image.Image:
    output_width = OUTPUT_CONFIG["width"]
    output_height = OUTPUT_CONFIG["height"]
    video_height = int(output_height * OUTPUT_CONFIG["video_ratio"])
    explanation_height = int(output_height * OUTPUT_CONFIG["explanation_ratio"])

    scale = preview_width / output_width
    pv_w = preview_width
    pv_video_h = int(video_height * scale)
    pv_exp_h = int(explanation_height * scale)
    pv_total_h = pv_video_h + pv_exp_h

    video_img = Image.open(video_frame_path).convert("RGB").resize(
        (pv_w, pv_video_h), Image.LANCZOS
    )
    exp_img = Image.open(explanation_frame_path).convert("RGB").resize(
        (pv_w, pv_exp_h), Image.LANCZOS
    )

    composite = Image.new("RGB", (pv_w, pv_total_h), "#000000")
    composite.paste(video_img, (0, 0))
    composite.paste(exp_img, (0, pv_video_h))

    overlay = Image.new("RGBA", (pv_w, 4), (255, 255, 255, 40))
    composite.paste(overlay.convert("RGB"), (0, pv_video_h - 2))

    if output_path:
        composite.save(output_path, "PNG")
    return composite


def resolve_preview_video_path(
    video_path: Optional[Path],
    clipped_video_path: Optional[Path],
    work_dir: Optional[Path],
    video_stem: Optional[str] = None,
) -> Optional[Path]:
    if clipped_video_path and Path(clipped_video_path).exists():
        return Path(clipped_video_path)
    if work_dir and video_stem:
        clip_mp4 = work_dir / f"{video_stem}_clip.mp4"
        if clip_mp4.exists():
            return clip_mp4
    if video_path and Path(video_path).exists():
        return Path(video_path)
    if work_dir:
        for candidate in work_dir.glob("*_clip.mp4"):
            return candidate
    return None
