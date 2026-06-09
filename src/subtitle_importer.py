import re
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

from src.stt_processor import SubtitleSegment


@dataclass
class RawSubtitleCue:
    start_time: float
    end_time: float
    text: str
    chinese_text: str = ""


def _read_text_file(path: Path) -> str:
    for encoding in ("utf-8-sig", "utf-8", "gbk", "shift_jis", "cp932"):
        try:
            return path.read_text(encoding=encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return path.read_text(encoding="utf-8", errors="replace")


def _parse_timestamp(value: str) -> float:
    value = value.strip().replace(",", ".")
    parts = value.split(":")
    if len(parts) == 3:
        hours = int(parts[0])
        minutes = int(parts[1])
        seconds = float(parts[2])
        return hours * 3600 + minutes * 60 + seconds
    if len(parts) == 2:
        minutes = int(parts[0])
        seconds = float(parts[1])
        return minutes * 60 + seconds
    return float(value)


def _strip_ass_tags(text: str) -> str:
    text = re.sub(r"\{[^}]*\}", "", text)
    text = text.replace("\\N", "\n").replace("\\n", "\n")
    return text.strip()


def _split_bilingual_lines(lines: List[str]) -> Tuple[str, str]:
    cleaned = [line.strip() for line in lines if line.strip()]
    if not cleaned:
        return "", ""
    if len(cleaned) == 1:
        return cleaned[0], ""
    japanese_parts = []
    chinese_parts = []
    for line in cleaned:
        if _looks_japanese(line):
            japanese_parts.append(line)
        elif _looks_chinese(line):
            chinese_parts.append(line)
        else:
            japanese_parts.append(line)
    if japanese_parts and chinese_parts:
        return " ".join(japanese_parts), " ".join(chinese_parts)
    return cleaned[0], "\n".join(cleaned[1:])


def _looks_japanese(text: str) -> bool:
    if re.search(r"[\u3040-\u309f\u30a0-\u30ff]", text):
        return True
    if re.search(r"[\u4e00-\u9fff]", text) and not re.search(r"[\u3040-\u309f\u30a0-\u30ff]", text):
        return False
    return bool(re.search(r"[\u4e00-\u9fff\u3040-\u309f\u30a0-\u30ff]", text))


def _looks_chinese(text: str) -> bool:
    if re.search(r"[\u3040-\u309f\u30a0-\u30ff]", text):
        return False
    return bool(re.search(r"[\u4e00-\u9fff]", text))


def parse_srt(content: str) -> List[RawSubtitleCue]:
    content = content.replace("\r\n", "\n").replace("\r", "\n")
    blocks = re.split(r"\n\s*\n", content.strip())
    cues: List[RawSubtitleCue] = []

    for block in blocks:
        lines = [line.strip() for line in block.split("\n") if line.strip()]
        if len(lines) < 2:
            continue

        time_line_idx = 0
        if re.fullmatch(r"\d+", lines[0]):
            time_line_idx = 1
        if time_line_idx >= len(lines):
            continue

        match = re.match(
            r"(\d{1,2}:\d{2}:\d{2}[.,]\d{1,3})\s*-->\s*(\d{1,2}:\d{2}:\d{2}[.,]\d{1,3})",
            lines[time_line_idx],
        )
        if not match:
            continue

        start = _parse_timestamp(match.group(1))
        end = _parse_timestamp(match.group(2))
        text_lines = lines[time_line_idx + 1:]
        japanese, chinese = _split_bilingual_lines(text_lines)
        if not japanese:
            continue

        cues.append(RawSubtitleCue(
            start_time=round(start, 3),
            end_time=round(max(end, start + 0.1), 3),
            text=japanese,
            chinese_text=chinese,
        ))

    return cues


def parse_vtt(content: str) -> List[RawSubtitleCue]:
    content = content.replace("\r\n", "\n").replace("\r", "\n")
    lines = content.split("\n")
    cues: List[RawSubtitleCue] = []
    idx = 0

    while idx < len(lines):
        line = lines[idx].strip()
        if not line or line.upper() == "WEBVTT" or line.startswith("NOTE") or "-->" not in line:
            if "-->" in line:
                pass
            else:
                idx += 1
                continue

        if "-->" in line:
            parts = line.split("-->")
            if len(parts) != 2:
                idx += 1
                continue
            start = _parse_timestamp(parts[0].strip().split()[0])
            end = _parse_timestamp(parts[1].strip().split()[0])
            idx += 1
            text_lines = []
            while idx < len(lines) and lines[idx].strip():
                text_lines.append(lines[idx].strip())
                idx += 1
            japanese, chinese = _split_bilingual_lines(text_lines)
            if japanese:
                cues.append(RawSubtitleCue(
                    start_time=round(start, 3),
                    end_time=round(max(end, start + 0.1), 3),
                    text=japanese,
                    chinese_text=chinese,
                ))
            continue

        idx += 1

    return cues


def parse_ass(content: str) -> List[RawSubtitleCue]:
    content = content.replace("\r\n", "\n").replace("\r", "\n")
    cues: List[RawSubtitleCue] = []

    for line in content.split("\n"):
        if not line.startswith("Dialogue:"):
            continue
        payload = line.split(":", 1)[1]
        parts = payload.split(",", 9)
        if len(parts) < 10:
            continue
        start = _parse_timestamp(parts[1].strip())
        end = _parse_timestamp(parts[2].strip())
        text = _strip_ass_tags(parts[9])
        if not text:
            continue
        japanese, chinese = _split_bilingual_lines(text.split("\n"))
        cues.append(RawSubtitleCue(
            start_time=round(start, 3),
            end_time=round(max(end, start + 0.1), 3),
            text=japanese,
            chinese_text=chinese,
        ))

    return cues


def parse_subtitle_file(path: Path) -> List[RawSubtitleCue]:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"字幕文件不存在: {path}")

    content = _read_text_file(path)
    suffix = path.suffix.lower()

    if suffix == ".srt":
        cues = parse_srt(content)
    elif suffix in (".ass", ".ssa"):
        cues = parse_ass(content)
    elif suffix == ".vtt":
        cues = parse_vtt(content)
    else:
        cues = parse_srt(content)
        if not cues:
            cues = parse_ass(content)
        if not cues:
            cues = parse_vtt(content)

    if not cues:
        raise ValueError(f"未能从字幕文件中解析出有效内容: {path.name}")

    cues.sort(key=lambda c: c.start_time)
    return cues


def filter_cues_to_segments(
    cues: List[RawSubtitleCue],
    trim_start: float,
    trim_end: float,
    offset: float = 0.0,
    min_duration: float = 0.1,
) -> List[SubtitleSegment]:
    if trim_end <= trim_start:
        return []

    trim_duration = trim_end - trim_start
    segments: List[SubtitleSegment] = []
    seg_id = 1

    for cue in cues:
        adj_start = cue.start_time + offset
        adj_end = cue.end_time + offset

        if adj_end <= trim_start or adj_start >= trim_end:
            continue

        seg_start = max(0.0, adj_start - trim_start)
        seg_end = min(trim_duration, adj_end - trim_start)
        if seg_end - seg_start < min_duration:
            continue

        segments.append(SubtitleSegment(
            id=seg_id,
            start_time=round(seg_start, 3),
            end_time=round(seg_end, 3),
            japanese_sentence=cue.text.strip(),
            chinese_translation=cue.chinese_text.strip(),
        ))
        seg_id += 1

    return segments


def apply_subtitle_to_trim(
    subtitle_path: Path,
    trim_start: float,
    trim_end: float,
    offset: float = 0.0,
    cached_cues: Optional[List[RawSubtitleCue]] = None,
) -> Tuple[List[RawSubtitleCue], List[SubtitleSegment]]:
    cues = cached_cues if cached_cues is not None else parse_subtitle_file(subtitle_path)
    segments = filter_cues_to_segments(cues, trim_start, trim_end, offset=offset)
    return cues, segments
