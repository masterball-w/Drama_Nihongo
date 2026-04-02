import json
from pathlib import Path
from typing import List, Dict, Any
from datetime import datetime


def save_json(data: Any, output_path: Path, ensure_ascii: bool = False):
    output_path = Path(output_path)
    output_path.parent.mkdir(exist_ok=True, parents=True)

    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=ensure_ascii, indent=2)


def load_json(input_path: Path) -> Any:
    input_path = Path(input_path)

    with open(input_path, 'r', encoding='utf-8') as f:
        return json.load(f)


def format_timestamp(seconds: float) -> str:
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = seconds % 60

    if hours > 0:
        return f"{hours:02d}:{minutes:02d}:{secs:06.3f}"
    else:
        return f"{minutes:02d}:{secs:06.3f}"


def parse_timestamp(timestamp: str) -> float:
    parts = timestamp.split(':')

    if len(parts) == 3:
        hours, minutes, seconds = parts
        return int(hours) * 3600 + int(minutes) * 60 + float(seconds)
    elif len(parts) == 2:
        minutes, seconds = parts
        return int(minutes) * 60 + float(seconds)
    else:
        return float(timestamp)


def calculate_text_width(text: str, font_size: int) -> int:
    return len(text) * font_size


def truncate_text(text: str, max_chars: int, suffix: str = "...") -> str:
    if len(text) <= max_chars:
        return text
    return text[:max_chars - len(suffix)] + suffix


def get_timestamp_str() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def ensure_dir(path: Path) -> Path:
    path = Path(path)
    path.mkdir(exist_ok=True, parents=True)
    return path
