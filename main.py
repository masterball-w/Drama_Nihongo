#!/usr/bin/env python3
import argparse
import sys
from pathlib import Path
from typing import Optional

from src.config import TEMP_DIR, OUTPUT_DIR
from src.audio_extractor import AudioExtractor
from src.stt_processor import STTProcessor
from src.llm_analyzer import LLMAnalyzer
from src.renderer import Renderer
from src.video_composer import VideoComposer
from src.utils import save_json, load_json, get_timestamp_str


def process_video(
    video_path: Path,
    output_path: Optional[Path] = None,
    skip_stt: bool = False,
    skip_llm: bool = False,
    timeline_path: Optional[Path] = None,
    use_ffmpeg: bool = True,
    whisper_model: str = "large-v3",
    device: str = "cuda"
) -> Path:
    video_path = Path(video_path)

    if not video_path.exists():
        raise FileNotFoundError(f"Video file not found: {video_path}")

    timestamp = get_timestamp_str()
    work_dir = TEMP_DIR / f"{video_path.stem}_{timestamp}"
    work_dir.mkdir(exist_ok=True, parents=True)

    print(f"Processing video: {video_path.name}")
    print(f"Work directory: {work_dir}")

    audio_extractor = AudioExtractor(output_dir=work_dir)

    print("\n[Step 1/6] Extracting audio...")
    audio_path = audio_extractor.extract_audio_ffmpeg(video_path)
    print(f"Audio saved to: {audio_path}")

    video_info = audio_extractor.get_video_info(video_path)
    print(f"Video info: {video_info}")

    stt_processor = STTProcessor(
        model_size=whisper_model,
        device=device,
        output_dir=work_dir
    )

    timeline_file = timeline_path or work_dir / "timeline.json"
    filled_timeline_file = work_dir / "timeline_filled.json"

    if skip_stt and timeline_file.exists():
        print("\n[Step 2/6] Loading existing timeline...")
        segments = stt_processor.load_timeline(timeline_file)
    else:
        print("\n[Step 2/6] Transcribing audio with Whisper...")
        segments = stt_processor.transcribe(audio_path, timeline_file)
    print(f"Found {len(segments)} segments")

    if skip_llm and filled_timeline_file.exists():
        print("\n[Step 3/6] Loading existing LLM analysis...")
        segments = stt_processor.load_timeline(filled_timeline_file)
    else:
        print("\n[Step 3/6] Analyzing with LLM...")
        llm_analyzer = LLMAnalyzer()
        segments = llm_analyzer.analyze_all(segments)
        stt_processor.save_timeline(segments, filled_timeline_file)
    print(f"Analyzed {len(segments)} segments")

    print("\n[Step 4/6] Rendering frames...")
    renderer = Renderer(width=video_info["width"], output_dir=work_dir / "frames")
    frame_paths, silent_frame_path = renderer.render_all_frames(segments)
    print(f"Rendered {len(frame_paths)} frames")

    print("\n[Step 5/6] Composing video...")
    composer = VideoComposer(output_dir=OUTPUT_DIR, temp_dir=work_dir)

    if output_path is None:
        output_path = OUTPUT_DIR / f"{video_path.stem}_explained.mp4"

    if use_ffmpeg:
        output_path = composer.compose_with_ffmpeg(
            video_path, segments, work_dir / "frames", silent_frame_path, output_path
        )
    else:
        output_path = composer.compose_vertical(
            video_path, segments, work_dir / "frames", silent_frame_path, output_path
        )

    print(f"\n[Step 6/6] Done!")
    print(f"Output video: {output_path}")

    return output_path


def main():
    parser = argparse.ArgumentParser(
        description="Japanese Drama/Video Automated Explanation Generator"
    )

    parser.add_argument(
        "video",
        type=str,
        help="Path to the input video file"
    )

    parser.add_argument(
        "-o", "--output",
        type=str,
        default=None,
        help="Path to the output video file (default: output/<input_name>_explained.mp4)"
    )

    parser.add_argument(
        "--skip-stt",
        action="store_true",
        help="Skip STT step and use existing timeline.json"
    )

    parser.add_argument(
        "--skip-llm",
        action="store_true",
        help="Skip LLM step and use existing timeline_filled.json"
    )

    parser.add_argument(
        "--timeline",
        type=str,
        default=None,
        help="Path to existing timeline.json file"
    )

    parser.add_argument(
        "--use-moviepy",
        action="store_true",
        help="Use MoviePy instead of FFmpeg for video composition"
    )

    parser.add_argument(
        "--whisper-model",
        type=str,
        default="large-v3",
        choices=["tiny", "base", "small", "medium", "large-v2", "large-v3"],
        help="Whisper model size (default: large-v3)"
    )

    parser.add_argument(
        "--device",
        type=str,
        default="cuda",
        choices=["cuda", "cpu"],
        help="Device for Whisper inference (default: cuda)"
    )

    args = parser.parse_args()

    video_path = Path(args.video)
    output_path = Path(args.output) if args.output else None
    timeline_path = Path(args.timeline) if args.timeline else None

    try:
        result = process_video(
            video_path=video_path,
            output_path=output_path,
            skip_stt=args.skip_stt,
            skip_llm=args.skip_llm,
            timeline_path=timeline_path,
            use_ffmpeg=not args.use_moviepy,
            whisper_model=args.whisper_model,
            device=args.device
        )

        print(f"\nSuccess! Output saved to: {result}")
        return 0

    except Exception as e:
        print(f"\nError: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
