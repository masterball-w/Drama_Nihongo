import json
import platform
from pathlib import Path
from typing import Dict, List, Optional, Any

from src.config import BASE_DIR, RENDER_CONFIG

THEMES_DIR = BASE_DIR / "themes"
DEFAULT_THEME_ID = "theater_black"


def _font_candidates() -> Dict[str, List[str]]:
    system = platform.system()
    if system == "Windows":
        return {
            "japanese": [
                "C:/Windows/Fonts/msgothic.ttc",
                "C:/Windows/Fonts/meiryo.ttc",
                "C:/Windows/Fonts/YuGothM.ttc",
            ],
            "chinese": [
                "C:/Windows/Fonts/msyh.ttc",
                "C:/Windows/Fonts/simhei.ttf",
                "C:/Windows/Fonts/simsun.ttc",
            ],
        }
    if system == "Darwin":
        return {
            "japanese": [
                "/System/Library/Fonts/ヒラギノ角ゴシック W3.ttc",
                "/Library/Fonts/Arial Unicode.ttf",
            ],
            "chinese": [
                "/System/Library/Fonts/PingFang.ttc",
                "/Library/Fonts/Arial Unicode.ttf",
            ],
        }
    return {
        "japanese": [
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        ],
        "chinese": [
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        ],
    }


def resolve_font_path(kind: str, configured: Optional[str] = None) -> Optional[str]:
    if configured and Path(configured).exists():
        return configured
    for path in _font_candidates().get(kind, []):
        if Path(path).exists():
            return path
    return None


def list_themes() -> List[Dict[str, str]]:
    themes = []
    if not THEMES_DIR.exists():
        return themes
    for path in sorted(THEMES_DIR.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            themes.append({
                "id": data.get("id", path.stem),
                "name": data.get("name", path.stem),
                "description": data.get("description", ""),
                "path": str(path),
            })
        except Exception:
            continue
    return themes


def load_theme(theme_id: str) -> Dict[str, Any]:
    theme_path = THEMES_DIR / f"{theme_id}.json"
    if not theme_path.exists():
        for path in THEMES_DIR.glob("*.json"):
            data = json.loads(path.read_text(encoding="utf-8"))
            if data.get("id") == theme_id:
                theme_path = path
                break
        else:
            raise FileNotFoundError(f"Theme not found: {theme_id}")

    theme = json.loads(theme_path.read_text(encoding="utf-8"))
    render = {**RENDER_CONFIG, **theme.get("render", {})}

    render["font_path_japanese"] = resolve_font_path(
        "japanese", render.get("font_path_japanese")
    )
    render["font_path_chinese"] = resolve_font_path(
        "chinese", render.get("font_path_chinese")
    )
    theme["render"] = render
    return theme


def get_render_config(theme_id: Optional[str] = None,
                      overrides: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    tid = theme_id or DEFAULT_THEME_ID
    try:
        theme = load_theme(tid)
        config = dict(theme["render"])
    except FileNotFoundError:
        config = dict(RENDER_CONFIG)

    if overrides:
        config.update(overrides)
    return config
