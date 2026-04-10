import json
from pathlib import Path
from typing import List, Optional, Dict, Any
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

        self._init_fonts()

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

    def _init_fonts(self, scale_factor: float = 1.0):
        font_size_large = int(self.height * 0.07 * scale_factor)
        font_size_medium = int(self.height * 0.05 * scale_factor)
        font_size_small = int(self.height * 0.035 * scale_factor)

        try:
            if self.config.get("font_path_japanese"):
                self.font_japanese = ImageFont.truetype(
                    self.config["font_path_japanese"], max(10, font_size_large)
                )
            else:
                self.font_japanese = ImageFont.truetype(
                    "C:/Windows/Fonts/msgothic.ttc", max(10, font_size_large)
                )
        except:
            self.font_japanese = ImageFont.load_default()

        try:
            if self.config.get("font_path_chinese"):
                self.font_chinese = ImageFont.truetype(
                    self.config["font_path_chinese"], max(10, font_size_medium)
                )
            else:
                self.font_chinese = ImageFont.truetype(
                    "C:/Windows/Fonts/msyh.ttc", max(10, font_size_medium)
                )
        except:
            self.font_chinese = ImageFont.load_default()

        try:
            font_path = self.config.get("font_path_chinese") or "C:/Windows/Fonts/msyh.ttc"
            self.font_small = ImageFont.truetype(font_path, max(10, font_size_small))
        except:
            self.font_small = ImageFont.load_default()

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

    def _calculate_content_height(self, segment: SubtitleSegment, scale_factor: float, margin: int, content_width: int, col_width: int) -> float:
        # Dummy draw just to compute bbox
        img = Image.new('RGB', (1, 1))
        draw = ImageDraw.Draw(img)
        
        self._init_fonts(scale_factor)
        
        y = self.height * 0.05 * scale_factor
        y = self._draw_text_block(draw, segment.japanese_sentence, self.font_japanese, margin, y, content_width, "red")
        
        y += self.height * 0.02 * scale_factor
        y = self._draw_text_block(draw, segment.chinese_translation, self.font_chinese, margin, y, content_width, "red")
        
        y += self.height * 0.03 * scale_factor
        
        # Word column height
        vocab_y = y
        vocab_y += self.height * 0.04 * scale_factor # 【单词】 header
        for vocab in segment.vocabulary[:4]:
            word_text = f"• {vocab.get('word', '')} ({vocab.get('kana', '')})"
            word_lines = self._wrap_text(word_text, self.font_small, col_width - 10)
            for _ in word_lines[:2]:
                vocab_y += self.height * 0.04 * scale_factor
            
            meaning_text = vocab.get('meaning', '')
            if meaning_text:
                meaning_lines = self._wrap_text(meaning_text, self.font_small, col_width - 20)
                for _ in meaning_lines[:2]:
                    vocab_y += self.height * 0.035 * scale_factor
            vocab_y += self.height * 0.02 * scale_factor

        # Grammar column height
        grammar_y = y
        grammar_y += self.height * 0.04 * scale_factor # 【语法】 header
        for gram in segment.grammar[:2]:
            pattern_text = f"• {gram.get('pattern', '')}"
            pattern_lines = self._wrap_text(pattern_text, self.font_small, col_width - 10)
            for _ in pattern_lines[:2]:
                grammar_y += self.height * 0.04 * scale_factor
            
            explanation = gram.get('explanation', '')
            if explanation:
                exp_lines = self._wrap_text(explanation, self.font_small, col_width - 20)
                for _ in exp_lines[:3]:
                    grammar_y += self.height * 0.035 * scale_factor
            grammar_y += self.height * 0.02 * scale_factor
            
        return max(vocab_y, grammar_y) + margin

    def render_frame(self, segment: SubtitleSegment, output_path: Optional[Path] = None) -> Path:
        margin = int(self.width * 0.04)
        content_width = self.width - 2 * margin
        col_gap = int(self.width * 0.03)
        col_width = (content_width - col_gap) // 2

        scale_factor = 1.0
        # Auto-adjust scale down if content exceeds height
        max_allowed_height = self.height
        while scale_factor > 0.4:
            needed_height = self._calculate_content_height(segment, scale_factor, margin, content_width, col_width)
            if needed_height <= max_allowed_height:
                break
            scale_factor -= 0.05
            
        # Re-init fonts with the final decided scale factor
        self._init_fonts(scale_factor)

        if self.bg_image:
            img = self.bg_image.copy()
        else:
            img = Image.new('RGB', (self.width, self.height), self.config["bg_color"])
        draw = ImageDraw.Draw(img)

        # Scale vertical spacings down using the calculated scale factor
        y = int(self.height * 0.05 * scale_factor)

        y = self._draw_text_block(
            draw, segment.japanese_sentence, self.font_japanese,
            margin, y, content_width, self.config["text_color_japanese"]
        )

        y += int(self.height * 0.02 * scale_factor)

        y = self._draw_text_block(
            draw, segment.chinese_translation, self.font_chinese,
            margin, y, content_width, self.config["text_color_chinese"]
        )

        y += int(self.height * 0.03 * scale_factor)

        vocab_x = margin
        vocab_y = y
        vocab_max_y = self.height - margin

        draw.text(
            (vocab_x, vocab_y),
            "【单词】",
            font=self.font_small,
            fill=self.config["text_color_vocabulary"]
        )
        vocab_y += int(self.height * 0.04 * scale_factor)

        vocab_content_color = self.config.get("text_color_vocabulary_content", 
                                               self.config.get("text_color_vocabulary", "#ffffff"))

        for vocab in segment.vocabulary[:4]:
            if vocab_y >= vocab_max_y - int(self.height * 0.06 * scale_factor):
                break

            word_text = f"• {vocab.get('word', '')} ({vocab.get('kana', '')})"
            word_lines = self._wrap_text(word_text, self.font_small, col_width - 10)
            for line in word_lines[:2]:
                if vocab_y >= vocab_max_y:
                    break
                draw.text((vocab_x, vocab_y), line, font=self.font_small, fill=vocab_content_color)
                vocab_y += int(self.height * 0.04 * scale_factor)

            meaning_text = vocab.get('meaning', '')
            if meaning_text and vocab_y < vocab_max_y:
                meaning_lines = self._wrap_text(meaning_text, self.font_small, col_width - 20)
                for line in meaning_lines[:2]:
                    if vocab_y >= vocab_max_y:
                        break
                    draw.text((vocab_x + 10, vocab_y), line, font=self.font_small, fill=vocab_content_color)
                    vocab_y += int(self.height * 0.035 * scale_factor)

            vocab_y += int(self.height * 0.02 * scale_factor)

        grammar_x = margin + col_width + col_gap
        grammar_y = y
        grammar_max_y = self.height - margin

        draw.text(
            (grammar_x, grammar_y),
            "【语法】",
            font=self.font_small,
            fill=self.config["text_color_grammar"]
        )
        grammar_y += int(self.height * 0.04 * scale_factor)

        grammar_content_color = self.config.get("text_color_grammar_content",
                                                self.config.get("text_color_grammar", "#ffffff"))

        for gram in segment.grammar[:2]:
            if grammar_y >= grammar_max_y - int(self.height * 0.06 * scale_factor):
                break

            pattern_text = f"• {gram.get('pattern', '')}"
            pattern_lines = self._wrap_text(pattern_text, self.font_small, col_width - 10)
            for line in pattern_lines[:2]:
                if grammar_y >= grammar_max_y:
                    break
                draw.text((grammar_x, grammar_y), line, font=self.font_small, fill=grammar_content_color)
                grammar_y += int(self.height * 0.04 * scale_factor)

            explanation = gram.get('explanation', '')
            if explanation and grammar_y < grammar_max_y:
                exp_lines = self._wrap_text(explanation, self.font_small, col_width - 20)
                for line in exp_lines[:3]:
                    if grammar_y >= grammar_max_y:
                        break
                    draw.text((grammar_x + 10, grammar_y), line, font=self.font_small, fill=grammar_content_color)
                    grammar_y += int(self.height * 0.035 * scale_factor)

            grammar_y += int(self.height * 0.02 * scale_factor)

        if output_path is None:
            output_path = self.output_dir / f"frame_{segment.id:04d}.png"

        img.save(output_path, 'PNG')

        return output_path

    def render_silent_frame(self, output_path: Optional[Path] = None) -> Path:
        if self.bg_image:
            img = self.bg_image.copy()
        else:
            img = Image.new('RGB', (self.width, self.height), self.config["bg_color"])

        if output_path is None:
            output_path = self.output_dir / "frame_silent.png"

        img.save(output_path, 'PNG')

        return output_path

    def render_all_frames(self, segments: List[SubtitleSegment]) -> List[Path]:
        frame_paths = []

        for segment in segments:
            path = self.render_frame(segment)
            frame_paths.append(path)

        silent_path = self.render_silent_frame()

        return frame_paths, silent_path
