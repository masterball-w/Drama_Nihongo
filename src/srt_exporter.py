from pathlib import Path
from typing import List, Literal

from src.stt_processor import SubtitleSegment


def _format_srt_time(seconds: float) -> str:
    if seconds < 0:
        seconds = 0
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    millis = int(round((seconds % 1) * 1000))
    if millis >= 1000:
        millis = 0
        secs += 1
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def export_srt(
    segments: List[SubtitleSegment],
    output_path: Path,
    mode: Literal["japanese", "chinese", "bilingual"] = "bilingual",
) -> Path:
    output_path = Path(output_path)
    lines = []

    for idx, seg in enumerate(segments, start=1):
        start = _format_srt_time(seg.start_time)
        end = _format_srt_time(seg.end_time)

        if mode == "japanese":
            text = seg.japanese_sentence
        elif mode == "chinese":
            text = seg.chinese_translation or seg.japanese_sentence
        else:
            translation = seg.chinese_translation or ""
            text = seg.japanese_sentence
            if translation:
                text = f"{seg.japanese_sentence}\n{translation}"

        lines.append(str(idx))
        lines.append(f"{start} --> {end}")
        lines.append(text)
        lines.append("")

    output_path.write_text("\n".join(lines), encoding="utf-8")
    return output_path
