import json
import os

os.environ.setdefault('HF_ENDPOINT', 'https://hf-mirror.com')

from pathlib import Path
from typing import List, Dict, Any, Optional
from dataclasses import dataclass, asdict
from faster_whisper import WhisperModel
from src.config import WHISPER_CONFIG, TEMP_DIR


@dataclass
class SubtitleSegment:
    id: int
    start_time: float
    end_time: float
    japanese_sentence: str
    chinese_translation: str = ""
    vocabulary: List[Dict[str, str]] = None
    grammar: List[Dict[str, str]] = None

    def __post_init__(self):
        if self.vocabulary is None:
            self.vocabulary = []
        if self.grammar is None:
            self.grammar = []

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class STTProcessor:
    def __init__(self, model_size: Optional[str] = None, device: str = "cuda",
                 compute_type: str = None, output_dir: Optional[Path] = None):
        self.model_size = model_size or WHISPER_CONFIG["model_size"]
        self.device = device
        if compute_type is None:
            self.compute_type = "int8" if device == "cpu" else "float16"
        else:
            self.compute_type = compute_type
        self.output_dir = output_dir or TEMP_DIR
        self.output_dir.mkdir(exist_ok=True, parents=True)
        self.model = None

    def load_model(self):
        if self.model is None:
            self.model = WhisperModel(
                self.model_size,
                device=self.device,
                compute_type=self.compute_type
            )

    def transcribe(self, audio_path: Path, output_json: Optional[Path] = None) -> List[SubtitleSegment]:
        audio_path = Path(audio_path)
        self.load_model()

        segments, info = self.model.transcribe(
            str(audio_path),
            language=WHISPER_CONFIG["language"],
            beam_size=WHISPER_CONFIG["beam_size"],
            vad_filter=WHISPER_CONFIG["vad_filter"]
        )

        subtitle_segments = []
        for idx, segment in enumerate(segments, start=1):
            subtitle_segments.append(SubtitleSegment(
                id=idx,
                start_time=round(segment.start, 3),
                end_time=round(segment.end, 3),
                japanese_sentence=segment.text.strip()
            ))

        if output_json is None:
            output_json = self.output_dir / f"{audio_path.stem}_timeline.json"

        self.save_timeline(subtitle_segments, output_json)

        return subtitle_segments

    def save_timeline(self, segments: List[SubtitleSegment], output_path: Path):
        output_path = Path(output_path)
        data = [seg.to_dict() for seg in segments]

        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def load_timeline(self, input_path: Path) -> List[SubtitleSegment]:
        input_path = Path(input_path)

        with open(input_path, 'r', encoding='utf-8') as f:
            data = json.load(f)

        return [SubtitleSegment(**item) for item in data]
