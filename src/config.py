import os
import site
import json
from pathlib import Path

BASE_DIR = Path(__file__).parent.parent.absolute()
TEMP_DIR = BASE_DIR / "temp"
OUTPUT_DIR = BASE_DIR / "output"

TEMP_DIR.mkdir(exist_ok=True)
OUTPUT_DIR.mkdir(exist_ok=True)

FFMPEG_PATH = r"C:\Users\Administrator.DESKTOP-2L6B2TM\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-8.1-full_build\bin"
os.environ["PATH"] = FFMPEG_PATH + os.pathsep + os.environ.get("PATH", "")

CUDA_PATHS = []
for p in site.getsitepackages():
    cublas_bin = os.path.join(p, "nvidia", "cublas", "bin")
    cudnn_bin = os.path.join(p, "nvidia", "cudnn", "bin")
    if os.path.exists(cublas_bin):
        CUDA_PATHS.append(cublas_bin)
    if os.path.exists(cudnn_bin):
        CUDA_PATHS.append(cudnn_bin)

for cuda_path in CUDA_PATHS:
    os.environ["PATH"] = cuda_path + os.pathsep + os.environ.get("PATH", "")

SECRETS_FILE = BASE_DIR / "secrets.json"
DEFAULT_SECRETS = {
    "api_key": "",
    "api_url": "https://api.siliconflow.cn/v1/chat/completions",
    "model": "Pro/moonshotai/Kimi-K2.5"
}

def _load_secrets():
    if SECRETS_FILE.exists():
        try:
            with open(SECRETS_FILE, 'r', encoding='utf-8') as f:
                secrets = json.load(f)
                return {**DEFAULT_SECRETS, **secrets}
        except Exception as e:
            print(f"[WARN] Failed to load secrets.json: {e}")
    return DEFAULT_SECRETS

_secrets = _load_secrets()

LLM_CONFIG = {
    "api_key": _secrets["api_key"],
    "api_url": _secrets["api_url"],
    "model": _secrets["model"],
}

WHISPER_CONFIG = {
    "model_size": "large-v3",
    "language": "ja",
    "beam_size": 5,
    "vad_filter": True,
}

RENDER_CONFIG = {
    "bottom_height_ratio": 0.6,
    "font_path_japanese": None,
    "font_path_chinese": None,
    "bg_color": "#1a1a2e",
    "text_color_japanese": "#ffffff",
    "text_color_chinese": "#00d9ff",
    "text_color_vocabulary": "#ffd700",
    "text_color_grammar": "#98fb98",
}

OUTPUT_CONFIG = {
    "width": 1080,
    "height": 1440,
    "aspect_ratio": (3, 4),
    "video_ratio": 0.5,
    "explanation_ratio": 0.5,
    "panel_aspect_ratio": (3, 2),
}

VIDEO_CONFIG = {
    "audio_sample_rate": 16000,
    "audio_channels": 1,
    "output_fps": 24,
    "output_codec": "libx264",
    "audio_codec": "aac",
}

BATCH_SIZE = 20
MAX_RETRIES = 3
