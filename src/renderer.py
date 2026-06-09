from pathlib import Path
from typing import List, Optional, Dict, Any, Tuple

from PIL import Image, ImageDraw, ImageFont

if not hasattr(Image, 'ANTIALIAS'):
    Image.ANTIALIAS = Image.LANCZOS

from src.config import RENDER_CONFIG, OUTPUT_CONFIG, TEMP_DIR
from src.stt_processor import SubtitleSegment


class Renderer:
    def __init__(self, width: int = None, height: int = None,
                 output_dir: Optional[Path] = None, config: Optional[Dict] = None,
                 vertical_mode: bool = True):
        if vertical_mode:
            self.width = width or OUTPUT_CONFIG["width"]
            self.height = height or int(self.width * OUTPUT_CONFIG["explanation_ratio"] *
                                        OUTPUT_CONFIG["aspect_ratio"][1] / OUTPUT_CONFIG["aspect_ratio"][0])
        else:
            self.width = width or 1280
            self.height = int(self.width * RENDER_CONFIG["bottom_height_ratio"])

        self.vertical_mode = vertical_mode
        self.output_dir = output_dir or TEMP_DIR / "frames"
        self.output_dir.mkdir(exist_ok=True, parents=True)
        self.config = {**RENDER_CONFIG, **(config or {})}
        self.bg_image = None
        self._init_fonts(1.0, 1.0, 1.0)

    def set_background_image(self, image_path: str):
        try:
            img = Image.open(image_path).convert('RGB')

            if self.vertical_mode:
                target_ratio = self.height / self.width
                img_ratio = img.height / img.width

                if img_ratio > target_ratio:
                    new_height = int(img.width * target_ratio)
                    top = (img.height - new_height) // 2
                    img = img.crop((0, top, img.width, top + new_height))
                elif img_ratio < target_ratio:
                    new_width = int(img.height / target_ratio)
                    left = (img.width - new_width) // 2
                    img = img.crop((left, 0, left + new_width, img.height))

            self.bg_image = img.resize((self.width, self.height), Image.LANCZOS)
            return True
        except Exception as e:
            print(f"Failed to load background image: {e}")
            return False

    def _init_fonts(self, jp_scale: float = 1.0, cn_scale: float = 1.0, detail_scale: float = 1.0):
        font_size_large = int(self.height * 0.07 * jp_scale)
        font_size_medium = int(self.height * 0.05 * cn_scale)
        font_size_small = int(self.height * 0.035 * detail_scale)

        jp_path = self.config.get("font_path_japanese")
        cn_path = self.config.get("font_path_chinese")

        try:
            if jp_path:
                self.font_japanese = ImageFont.truetype(jp_path, max(10, font_size_large))
            else:
                self.font_japanese = ImageFont.truetype(
                    "C:/Windows/Fonts/msgothic.ttc", max(10, font_size_large)
                )
        except OSError:
            self.font_japanese = ImageFont.load_default()

        try:
            if cn_path:
                self.font_chinese = ImageFont.truetype(cn_path, max(10, font_size_medium))
            else:
                self.font_chinese = ImageFont.truetype(
                    "C:/Windows/Fonts/msyh.ttc", max(10, font_size_medium)
                )
        except OSError:
            self.font_chinese = ImageFont.load_default()

        try:
            font_path = cn_path or "C:/Windows/Fonts/msyh.ttc"
            self.font_small = ImageFont.truetype(font_path, max(10, font_size_small))
        except OSError:
            self.font_small = ImageFont.load_default()

    @staticmethod
    def _hex_to_rgba(hex_color: str, alpha: int = 255) -> Tuple[int, int, int, int]:
        hex_color = hex_color.lstrip('#')
        if len(hex_color) == 3:
            hex_color = ''.join(c * 2 for c in hex_color)
        r = int(hex_color[0:2], 16)
        g = int(hex_color[2:4], 16)
        b = int(hex_color[4:6], 16)
        return r, g, b, alpha

    def _create_base_image(self) -> Image.Image:
        if self.bg_image:
            img = self.bg_image.copy().convert('RGBA')
            opacity = float(self.config.get("bg_overlay_opacity", 0.0))
            if opacity > 0:
                overlay_color = self._hex_to_rgba(
                    self.config.get("bg_color", "#000000"),
                    int(255 * min(1.0, opacity))
                )
                overlay = Image.new('RGBA', img.size, overlay_color)
                img = Image.alpha_composite(img, overlay)
        else:
            img = Image.new(
                'RGBA',
                (self.width, self.height),
                self._hex_to_rgba(self.config.get("bg_color", "#1a1a2e"))
            )
        return img

    def _draw_rounded_card(self, img: Image.Image, box: Tuple[int, int, int, int], radius: int = 12) -> Image.Image:
        card_color = self.config.get("card_bg_color", "#ffffff")
        opacity = float(self.config.get("card_opacity", 0.08))
        if opacity <= 0:
            return img

        overlay = Image.new('RGBA', img.size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        rgba = self._hex_to_rgba(card_color, int(255 * min(1.0, opacity)))
        draw.rounded_rectangle(box, radius=radius, fill=rgba)
        return Image.alpha_composite(img, overlay)

    def _draw_divider(self, img: Image.Image, y: int, margin: int) -> Image.Image:
        divider_color = self.config.get("divider_color", "#ffffff")
        opacity = float(self.config.get("divider_opacity", 0.15))
        if opacity <= 0:
            return img

        overlay = Image.new('RGBA', img.size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        rgba = self._hex_to_rgba(divider_color, int(255 * min(1.0, opacity)))
        draw.line([(margin, y), (self.width - margin, y)], fill=rgba, width=1)
        return Image.alpha_composite(img, overlay)

    def _wrap_text(self, text: str, font: ImageFont.FreeTypeFont, max_width: int) -> List[str]:
        lines = []
        current_line = ""

        for char in text:
            test_line = current_line + char
            bbox = font.getbbox(test_line)
            line_width = bbox[2] - bbox[0]

            if line_width <= max_width:
                current_line = test_line
            else:
                if current_line:
                    lines.append(current_line)
                current_line = char

        if current_line:
            lines.append(current_line)

        return lines

    def _draw_text_block(self, draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont,
                         x: int, y: int, max_width: int, color: str, line_spacing: float = 1.5) -> int:
        lines = self._wrap_text(text, font, max_width)

        for line in lines:
            draw.text((x, y), line, font=font, fill=color)
            bbox = font.getbbox(line)
            line_height = bbox[3] - bbox[1]
            if line_height < 10:
                line_height = int(font.size * 0.8)
            y += int(line_height * line_spacing) + 2

        return y

    def _get_highlight_words(self, segment: SubtitleSegment) -> List[str]:
        words = []
        for vocab in segment.vocabulary[:4]:
            word = vocab.get('word', '').strip()
            if word and word in segment.japanese_sentence:
                words.append(word)
        return words

    def _draw_japanese_with_highlights(self, draw: ImageDraw.ImageDraw, text: str,
                                       x: int, y: int, max_width: int,
                                       base_color: str, highlight_color: str,
                                       highlight_words: List[str]) -> int:
        if not highlight_words:
            return self._draw_text_block(draw, text, self.font_japanese, x, y, max_width, base_color)

        lines = self._wrap_text(text, self.font_japanese, max_width)
        current_y = y

        for line in lines:
            cursor_x = x
            remaining = line
            while remaining:
                match_word = None
                match_pos = len(remaining)
                for word in sorted(highlight_words, key=len, reverse=True):
                    pos = remaining.find(word)
                    if pos != -1 and pos < match_pos:
                        match_pos = pos
                        match_word = word

                if match_word is None:
                    draw.text((cursor_x, current_y), remaining, font=self.font_japanese, fill=base_color)
                    break

                if match_pos > 0:
                    prefix = remaining[:match_pos]
                    draw.text((cursor_x, current_y), prefix, font=self.font_japanese, fill=base_color)
                    bbox = self.font_japanese.getbbox(prefix)
                    cursor_x += bbox[2] - bbox[0]

                draw.text((cursor_x, current_y), match_word, font=self.font_japanese, fill=highlight_color)
                bbox = self.font_japanese.getbbox(match_word)
                word_width = bbox[2] - bbox[0]
                draw.line(
                    [(cursor_x, current_y + bbox[3] + 1), (cursor_x + word_width, current_y + bbox[3] + 1)],
                    fill=highlight_color, width=2
                )
                cursor_x += word_width
                remaining = remaining[match_pos + len(match_word):]

            bbox = self.font_japanese.getbbox(line)
            line_height = bbox[3] - bbox[1]
            if line_height < 10:
                line_height = int(self.font_japanese.size * 0.8)
            current_y += int(line_height * 1.5) + 2

        return current_y

    def _calculate_content_height(self, segment: SubtitleSegment,
                                  jp_scale: float, cn_scale: float, detail_scale: float,
                                  margin: int, content_width: int, col_width: int) -> float:
        img = Image.new('RGB', (1, 1))
        draw = ImageDraw.Draw(img)

        self._init_fonts(jp_scale, cn_scale, detail_scale)

        y = self.height * 0.05
        y = self._draw_japanese_with_highlights(
            draw, segment.japanese_sentence, margin, y, content_width,
            "red", "red", self._get_highlight_words(segment)
        )

        y += self.height * 0.02 * cn_scale
        y = self._draw_text_block(draw, segment.chinese_translation, self.font_chinese, margin, y, content_width, "red")

        y += self.height * 0.03 * detail_scale
        card_top = y - int(self.height * 0.01 * detail_scale)

        vocab_y = y + int(self.height * 0.04 * detail_scale)
        for vocab in segment.vocabulary[:4]:
            word_text = f"• {vocab.get('word', '')} ({vocab.get('kana', '')})"
            word_lines = self._wrap_text(word_text, self.font_small, col_width - 20)
            for _ in word_lines[:2]:
                vocab_y += self.height * 0.04 * detail_scale
            meaning_text = vocab.get('meaning', '')
            if meaning_text:
                meaning_lines = self._wrap_text(meaning_text, self.font_small, col_width - 30)
                for _ in meaning_lines[:2]:
                    vocab_y += self.height * 0.035 * detail_scale
            vocab_y += self.height * 0.02 * detail_scale

        grammar_y = y + int(self.height * 0.04 * detail_scale)
        for gram in segment.grammar[:2]:
            pattern_text = f"• {gram.get('pattern', '')}"
            pattern_lines = self._wrap_text(pattern_text, self.font_small, col_width - 20)
            for _ in pattern_lines[:2]:
                grammar_y += self.height * 0.04 * detail_scale
            explanation = gram.get('explanation', '')
            if explanation:
                exp_lines = self._wrap_text(explanation, self.font_small, col_width - 30)
                for _ in exp_lines[:3]:
                    grammar_y += self.height * 0.035 * detail_scale
            grammar_y += self.height * 0.02 * detail_scale

        return max(vocab_y, grammar_y, card_top + int(self.height * 0.08)) + margin

    def _compute_scales(self, segment: SubtitleSegment, margin: int,
                        content_width: int, col_width: int) -> Tuple[float, float, float]:
        jp_scale, cn_scale, detail_scale = 1.0, 1.0, 1.0
        max_allowed_height = self.height

        while detail_scale >= 0.5:
            needed = self._calculate_content_height(
                segment, jp_scale, cn_scale, detail_scale, margin, content_width, col_width
            )
            if needed <= max_allowed_height:
                return jp_scale, cn_scale, detail_scale
            detail_scale -= 0.05

        detail_scale = 0.5
        while cn_scale >= 0.75:
            needed = self._calculate_content_height(
                segment, jp_scale, cn_scale, detail_scale, margin, content_width, col_width
            )
            if needed <= max_allowed_height:
                return jp_scale, cn_scale, detail_scale
            cn_scale -= 0.05

        while jp_scale >= 0.85:
            needed = self._calculate_content_height(
                segment, jp_scale, cn_scale, detail_scale, margin, content_width, col_width
            )
            if needed <= max_allowed_height:
                return jp_scale, cn_scale, detail_scale
            jp_scale -= 0.05

        return max(jp_scale, 0.85), max(cn_scale, 0.75), max(detail_scale, 0.5)

    def render_frame(self, segment: SubtitleSegment, output_path: Optional[Path] = None,
                     segment_index: Optional[Tuple[int, int]] = None) -> Path:
        margin = int(self.width * 0.04)
        content_width = self.width - 2 * margin
        col_gap = int(self.width * 0.03)
        col_width = (content_width - col_gap) // 2

        jp_scale, cn_scale, detail_scale = self._compute_scales(segment, margin, content_width, col_width)
        self._init_fonts(jp_scale, cn_scale, detail_scale)

        img = self._create_base_image()
        highlight_words = self._get_highlight_words(segment)

        y = int(self.height * 0.05)
        draw = ImageDraw.Draw(img)

        y = self._draw_japanese_with_highlights(
            draw, segment.japanese_sentence, margin, y, content_width,
            self.config["text_color_japanese"],
            self.config.get("text_color_highlight", self.config["text_color_vocabulary"]),
            highlight_words
        )

        y += int(self.height * 0.02 * cn_scale)
        divider_y = y - int(self.height * 0.01)
        img = self._draw_divider(img, divider_y, margin)
        draw = ImageDraw.Draw(img)

        y = self._draw_text_block(
            draw, segment.chinese_translation, self.font_chinese,
            margin, y, content_width, self.config["text_color_chinese"]
        )

        y += int(self.height * 0.03 * detail_scale)
        cards_top = y - int(self.height * 0.01 * detail_scale)
        cards_bottom = self.height - margin
        vocab_box = (margin, cards_top, margin + col_width, cards_bottom)
        grammar_box = (margin + col_width + col_gap, cards_top,
                       margin + col_width + col_gap + col_width, cards_bottom)

        img = self._draw_rounded_card(img, vocab_box)
        img = self._draw_rounded_card(img, grammar_box)
        draw = ImageDraw.Draw(img)

        vocab_x = margin + 10
        vocab_y = y
        vocab_max_y = cards_bottom - 10

        draw.text((vocab_x, vocab_y), "【单词】", font=self.font_small,
                  fill=self.config["text_color_vocabulary"])
        vocab_y += int(self.height * 0.04 * detail_scale)

        vocab_content_color = self.config.get(
            "text_color_vocabulary_content",
            self.config.get("text_color_vocabulary", "#ffffff")
        )

        for vocab in segment.vocabulary[:4]:
            if vocab_y >= vocab_max_y - int(self.height * 0.06 * detail_scale):
                break
            word_text = f"• {vocab.get('word', '')} ({vocab.get('kana', '')})"
            for line in self._wrap_text(word_text, self.font_small, col_width - 20)[:2]:
                if vocab_y >= vocab_max_y:
                    break
                draw.text((vocab_x, vocab_y), line, font=self.font_small, fill=vocab_content_color)
                vocab_y += int(self.height * 0.04 * detail_scale)
            meaning_text = vocab.get('meaning', '')
            if meaning_text and vocab_y < vocab_max_y:
                for line in self._wrap_text(meaning_text, self.font_small, col_width - 30)[:2]:
                    if vocab_y >= vocab_max_y:
                        break
                    draw.text((vocab_x + 10, vocab_y), line, font=self.font_small, fill=vocab_content_color)
                    vocab_y += int(self.height * 0.035 * detail_scale)
            vocab_y += int(self.height * 0.02 * detail_scale)

        grammar_x = margin + col_width + col_gap + 10
        grammar_y = y
        grammar_max_y = cards_bottom - 10

        draw.text((grammar_x, grammar_y), "【语法】", font=self.font_small,
                  fill=self.config["text_color_grammar"])
        grammar_y += int(self.height * 0.04 * detail_scale)

        grammar_content_color = self.config.get(
            "text_color_grammar_content",
            self.config.get("text_color_grammar", "#ffffff")
        )

        for gram in segment.grammar[:2]:
            if grammar_y >= grammar_max_y - int(self.height * 0.06 * detail_scale):
                break
            pattern_text = f"• {gram.get('pattern', '')}"
            for line in self._wrap_text(pattern_text, self.font_small, col_width - 20)[:2]:
                if grammar_y >= grammar_max_y:
                    break
                draw.text((grammar_x, grammar_y), line, font=self.font_small, fill=grammar_content_color)
                grammar_y += int(self.height * 0.04 * detail_scale)
            explanation = gram.get('explanation', '')
            if explanation and grammar_y < grammar_max_y:
                for line in self._wrap_text(explanation, self.font_small, col_width - 30)[:3]:
                    if grammar_y >= grammar_max_y:
                        break
                    draw.text((grammar_x + 10, grammar_y), line, font=self.font_small, fill=grammar_content_color)
                    grammar_y += int(self.height * 0.035 * detail_scale)
            grammar_y += int(self.height * 0.02 * detail_scale)

        if segment_index:
            idx_text = f"{segment_index[0]}/{segment_index[1]}"
            idx_bbox = self.font_small.getbbox(idx_text)
            idx_w = idx_bbox[2] - idx_bbox[0]
            draw.text(
                (self.width - margin - idx_w, self.height - margin - int(self.height * 0.04)),
                idx_text, font=self.font_small,
                fill=self.config.get("silent_text_color", "#888888")
            )

        if output_path is None:
            output_path = self.output_dir / f"frame_{segment.id:04d}.png"

        img.convert('RGB').save(output_path, 'PNG')
        return output_path

    def render_silent_frame(self, output_path: Optional[Path] = None) -> Path:
        img = self._create_base_image()
        draw = ImageDraw.Draw(img)

        silent_text = self.config.get("silent_text", "···")
        silent_color = self.config.get("silent_text_color", "#666666")
        bbox = self.font_chinese.getbbox(silent_text)
        text_w = bbox[2] - bbox[0]
        text_h = bbox[3] - bbox[1]
        x = (self.width - text_w) // 2
        y = (self.height - text_h) // 2
        draw.text((x, y), silent_text, font=self.font_chinese, fill=silent_color)

        margin = int(self.width * 0.2)
        divider_y = y - int(self.height * 0.08)
        img = self._draw_divider(img, divider_y, margin)

        if output_path is None:
            output_path = self.output_dir / "frame_silent.png"

        img.convert('RGB').save(output_path, 'PNG')
        return output_path

    def render_all_frames(self, segments: List[SubtitleSegment]) -> Tuple[List[Path], Path]:
        frame_paths = []
        total = len(segments)

        for segment in segments:
            path = self.render_frame(segment, segment_index=(segment.id, total))
            frame_paths.append(path)

        silent_path = self.render_silent_frame()
        return frame_paths, silent_path
