import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext
from PIL import Image, ImageTk

if not hasattr(Image, 'ANTIALIAS'):
    Image.ANTIALIAS = Image.LANCZOS

import threading
import os
import json
import subprocess
from pathlib import Path

from src.config import WHISPER_CONFIG, LLM_CONFIG, TEMP_DIR, OUTPUT_DIR, OUTPUT_CONFIG
from src.audio_extractor import AudioExtractor
from src.stt_processor import STTProcessor, SubtitleSegment
from src.llm_analyzer import LLMAnalyzer
from src.theme import list_themes, load_theme, get_render_config, DEFAULT_THEME_ID
from src.srt_exporter import export_srt
from src.preview_helper import (
    extract_video_frame, compose_vertical_preview, resolve_preview_video_path
)
from src.trim_preview_player import TrimPreviewPanel
from src.range_slider import RangeSlider
from src.subtitle_importer import parse_subtitle_file, filter_cues_to_segments


DEFAULT_SYSTEM_PROMPT = """你是一个专业的日语教师。我将提供一组日语视频字幕，请结合上下文，为每一句提供精准的中文翻译、提取核心单词（给出假名和中文意思），并提取1-2个核心语法进行简要讲解。

分析要求：
1. 翻译要自然流畅，符合上下文语境
2. 单词选择要有教学价值（核心词汇、高频词）
3. 语法讲解要简洁明了，适合学习者理解
4. 注意识别口语表达和省略形式"""

PROMPT_SAVE_FILE = Path(__file__).parent / "custom_prompt.txt"


class DramaNihongoGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("日剧解说生成器 - Drama Nihongo Generator")
        self.root.geometry("1300x800")
        self.root.minsize(1000, 600)

        self.video_path = None
        self.clipped_video_path = None
        self.video_duration = 0
        self.trim_start = 0.0
        self.trim_end = 0.0
        self.timeline_segments = []
        self.analyzed_segments = []
        self.work_dir = None
        self.bg_image_path = None
        self.is_loaded_from_workdir = False
        self.trim_start_saved = 0.0
        self.trim_end_saved = 0.0
        self.original_video_path_saved = None
        self.current_theme_id = DEFAULT_THEME_ID
        self._theme_map = {}

        self.subtitle_file_path = None
        self.raw_subtitle_cues = []
        self.subtitle_time_offset = 0.0
        self.subtitle_applied = False

        self.api_url_var = tk.StringVar(value=LLM_CONFIG["api_url"])
        self.api_key_var = tk.StringVar(value=LLM_CONFIG["api_key"])
        self.api_model_var = tk.StringVar(value=LLM_CONFIG["model"])

        self.preview_window = None
        self.preview_canvas = None
        self.current_preview_idx = 0

        self._create_styles()
        self._create_widgets()
        self._bind_events()
        self._load_saved_prompt()
        self._apply_selected_theme()

    def _create_styles(self):
        style = ttk.Style()
        style.theme_use('clam')
        style.configure('Title.TLabel', font=('Microsoft YaHei', 11, 'bold'))
        style.configure('Info.TLabel', font=('Microsoft YaHei', 9))
        style.configure('Action.TButton', font=('Microsoft YaHei', 10), padding=8)
        style.configure('Small.TButton', font=('Microsoft YaHei', 9), padding=4)
        style.configure('TLabelframe.Label', font=('Microsoft YaHei', 10, 'bold'))
        style.configure('Status.TLabel', font=('Microsoft YaHei', 9))

    def _create_widgets(self):
        main_frame = ttk.Frame(self.root, padding="8")
        main_frame.pack(fill=tk.BOTH, expand=True)

        left_panel = ttk.Frame(main_frame)
        left_panel.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        right_container = ttk.Frame(main_frame, width=440)
        right_container.pack(side=tk.RIGHT, fill=tk.Y, padx=(8, 0))
        right_container.pack_propagate(False)

        right_canvas = tk.Canvas(right_container, highlightthickness=0)
        right_scrollbar = ttk.Scrollbar(right_container, orient="vertical", command=right_canvas.yview)
        right_panel = ttk.Frame(right_canvas)

        right_panel.bind("<Configure>", lambda e: right_canvas.configure(scrollregion=right_canvas.bbox("all")))

        right_canvas.create_window((0, 0), window=right_panel, anchor="nw", width=420)
        right_canvas.configure(yscrollcommand=right_scrollbar.set)

        right_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        right_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        def _on_mousewheel(event):
            right_canvas.yview_scroll(int(-1*(event.delta/120)), "units")
        right_canvas.bind_all("<MouseWheel>", _on_mousewheel)

        self._create_video_section(left_panel)
        self._create_subtitle_section(left_panel)
        self._create_timeline_section(left_panel)
        self._create_log_section(left_panel)
        self._create_api_config(right_panel)
        self._create_action_panel(right_panel)
        self._create_prompt_editor(right_panel)
        self._create_bg_section(right_panel)
        self._create_preview_btn_section(right_panel)

    def _create_video_section(self, parent):
        video_frame = ttk.LabelFrame(parent, text="视频导入 / 工作目录", padding="8")
        video_frame.pack(fill=tk.X, pady=(0, 8))

        btn_row = ttk.Frame(video_frame)
        btn_row.pack(fill=tk.X)

        ttk.Button(btn_row, text="[导入视频]", command=self.import_video,
                   style='Action.TButton').pack(side=tk.LEFT, padx=(0, 5))
        ttk.Button(btn_row, text="[选择工作目录]", command=self.select_work_dir,
                   style='Action.TButton').pack(side=tk.LEFT, padx=(0, 10))

        self.video_label = ttk.Label(btn_row, text="未选择视频文件", style='Info.TLabel')
        self.video_label.pack(side=tk.LEFT, fill=tk.X, expand=True)

        workdir_row = ttk.Frame(video_frame)
        workdir_row.pack(fill=tk.X, pady=(4, 0))

        ttk.Label(workdir_row, text="工作目录:", width=9).pack(side=tk.LEFT)
        self.workdir_label = ttk.Label(workdir_row, text="未选择", style='Info.TLabel',
                                        foreground='#888')
        self.workdir_label.pack(side=tk.LEFT, fill=tk.X, expand=True)

        info_row = ttk.Frame(video_frame)
        info_row.pack(fill=tk.X, pady=(4, 0))

        self.duration_label = ttk.Label(info_row, text="", style='Info.TLabel')
        self.duration_label.pack(side=tk.LEFT)

        self.trim_info_label = ttk.Label(info_row, text="", foreground='#0066cc',
                                         font=('Microsoft YaHei', 9, 'bold'))
        self.trim_info_label.pack(side=tk.RIGHT)

        status_row = ttk.Frame(video_frame)
        status_row.pack(fill=tk.X, pady=(4, 0))

        self.resource_status_label = ttk.Label(status_row, text="", style='Info.TLabel',
                                                foreground='#666')
        self.resource_status_label.pack(side=tk.LEFT)

    def _create_subtitle_section(self, parent):
        subtitle_frame = ttk.LabelFrame(parent, text="字幕导入 (可跳过 Whisper)", padding="8")
        subtitle_frame.pack(fill=tk.X, pady=(0, 8))

        row1 = ttk.Frame(subtitle_frame)
        row1.pack(fill=tk.X)

        ttk.Button(row1, text="[导入字幕]", command=self.import_subtitle_file,
                   style='Action.TButton').pack(side=tk.LEFT, padx=(0, 5))
        ttk.Button(row1, text="[应用字幕]", command=self.apply_subtitle_timeline,
                   style='Action.TButton').pack(side=tk.LEFT, padx=(0, 5))
        ttk.Button(row1, text="清除", command=self.clear_subtitle_file,
                   style='Small.TButton').pack(side=tk.LEFT)

        self.subtitle_label = ttk.Label(row1, text="未导入字幕", style='Info.TLabel')
        self.subtitle_label.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(8, 0))

        row2 = ttk.Frame(subtitle_frame)
        row2.pack(fill=tk.X, pady=(6, 0))

        ttk.Label(row2, text="时间轴偏移(秒):", width=14).pack(side=tk.LEFT)
        self.subtitle_offset_var = tk.DoubleVar(value=0.0)
        offset_spin = ttk.Spinbox(
            row2, from_=-30.0, to=30.0, increment=0.1,
            textvariable=self.subtitle_offset_var, width=8,
        )
        offset_spin.pack(side=tk.LEFT, padx=(4, 4))
        ttk.Button(row2, text="应用偏移", command=self.apply_subtitle_offset,
                   style='Small.TButton').pack(side=tk.LEFT, padx=(0, 8))

        self.subtitle_status_label = ttk.Label(
            row2, text="支持 SRT / ASS / VTT，导入后按裁剪范围自动提取",
            foreground='#666', font=('Microsoft YaHei', 8)
        )
        self.subtitle_status_label.pack(side=tk.LEFT, fill=tk.X, expand=True)

    def _create_timeline_section(self, parent):
        timeline_frame = ttk.LabelFrame(parent, text="时间轴剪切", padding="8")
        timeline_frame.pack(fill=tk.X, pady=(0, 8))

        self._trim_preview_panel = TrimPreviewPanel(timeline_frame)

        range_header = ttk.Frame(timeline_frame)
        range_header.pack(fill=tk.X, pady=(4, 2))
        ttk.Label(range_header, text="裁剪范围:", font=('Microsoft YaHei', 9, 'bold')).pack(side=tk.LEFT)

        self.range_slider = RangeSlider(
            timeline_frame,
            duration=100.0,
            min_gap=1.0,
            command=self._on_range_change,
        )
        self.range_slider.pack(fill=tk.X, pady=(0, 4))

        time_row = ttk.Frame(timeline_frame)
        time_row.pack(fill=tk.X, pady=(0, 6))
        self.start_time_label = ttk.Label(time_row, text="起点 00:00", width=14)
        self.start_time_label.pack(side=tk.LEFT)
        self.range_duration_label = ttk.Label(
            time_row, text="片段 00:00", foreground='#0066cc',
            font=('Microsoft YaHei', 9, 'bold'), anchor=tk.CENTER
        )
        self.range_duration_label.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.end_time_label = ttk.Label(time_row, text="终点 00:00", width=14, anchor=tk.E)
        self.end_time_label.pack(side=tk.RIGHT)

        action_frame = ttk.Frame(timeline_frame)
        action_frame.pack(fill=tk.X)
        self.btn_confirm_clip = ttk.Button(
            action_frame, text="[确认裁剪]", command=self.confirm_clip, style='Action.TButton'
        )
        self.btn_confirm_clip.pack(side=tk.LEFT)
        self.clip_status_label = ttk.Label(
            action_frame, text="", foreground='#27ae60', font=('Microsoft YaHei', 9)
        )
        self.clip_status_label.pack(side=tk.LEFT, padx=(8, 0))

    def _create_log_section(self, parent):
        log_frame = ttk.LabelFrame(parent, text="运行日志", padding="8")
        log_frame.pack(fill=tk.BOTH, expand=True)

        self.log_text = scrolledtext.ScrolledText(log_frame, height=12, wrap=tk.WORD,
                                                   font=('Consolas', 9))
        self.log_text.pack(fill=tk.BOTH, expand=True)

        clear_btn_frame = ttk.Frame(log_frame)
        clear_btn_frame.pack(fill=tk.X, pady=(4, 0))
        ttk.Button(clear_btn_frame, text="清除日志",
                   command=self.clear_log).pack(side=tk.RIGHT)

    def _create_api_config(self, parent):
        api_frame = ttk.LabelFrame(parent, text="API 配置", padding="8")
        api_frame.pack(fill=tk.X, pady=(0, 8))

        row1 = ttk.Frame(api_frame)
        row1.pack(fill=tk.X, pady=(0, 4))
        ttk.Label(row1, text="API URL:", width=10).pack(side=tk.LEFT)
        ttk.Entry(row1, textvariable=self.api_url_var, width=38).pack(side=tk.LEFT, fill=tk.X, expand=True)

        row2 = ttk.Frame(api_frame)
        row2.pack(fill=tk.X, pady=(0, 4))
        ttk.Label(row2, text="API Key:", width=10).pack(side=tk.LEFT)
        entry_key = ttk.Entry(row2, textvariable=self.api_key_var, width=38, show="*")
        entry_key.pack(side=tk.LEFT, fill=tk.X, expand=True)

        row3 = ttk.Frame(api_frame)
        row3.pack(fill=tk.X)
        ttk.Label(row3, text="模型:", width=10).pack(side=tk.LEFT)
        ttk.Entry(row3, textvariable=self.api_model_var, width=38).pack(side=tk.LEFT, fill=tk.X, expand=True)

        btn_row = ttk.Frame(api_frame)
        btn_row.pack(fill=tk.X, pady=(4, 0))
        ttk.Button(btn_row, text="测试连接", command=self.test_api_connection,
                   style='Small.TButton').pack(side=tk.LEFT, padx=(0, 5))
        ttk.Button(btn_row, text="恢复默认配置", command=self.reset_api_config,
                   style='Small.TButton').pack(side=tk.LEFT)

    def _create_action_panel(self, parent):
        action_frame = ttk.LabelFrame(parent, text="操作步骤", padding="8")
        action_frame.pack(fill=tk.X, pady=(0, 8))

        self.btn_whisper = ttk.Button(action_frame, text="[Step 1] Whisper 日语识别",
                                       command=self.run_whisper, style='Action.TButton')
        self.btn_whisper.pack(fill=tk.X, pady=(0, 3))
        self.whisper_status = ttk.Label(action_frame, text="-- 等待执行 --",
                                        style='Status.TLabel', foreground='gray')
        self.whisper_status.pack(anchor=tk.W, padx=(4, 0))

        self.skip_video_clip = tk.BooleanVar(value=True)
        skip_frame = ttk.Frame(action_frame)
        skip_frame.pack(fill=tk.X, pady=(4, 0))
        ttk.Checkbutton(skip_frame, text="跳过视频片段生成 (节省资源，推荐)", 
                       variable=self.skip_video_clip).pack(anchor=tk.W)
        skip_hint = ttk.Label(skip_frame, text="勾选后仅提取音频识别，视频在合成时处理",
                             foreground='#888', font=('Microsoft YaHei', 8))
        skip_hint.pack(anchor=tk.W, padx=(20, 0))

        sep = ttk.Separator(action_frame, orient='horizontal')
        sep.pack(fill=tk.X, pady=8)

        self.btn_api = ttk.Button(action_frame, text="[Step 2] API 知识点分析",
                                   command=self.run_api_analysis, style='Action.TButton')
        self.btn_api.pack(fill=tk.X, pady=(0, 3))
        self.api_status = ttk.Label(action_frame, text="-- 等待执行 --",
                                     style='Status.TLabel', foreground='gray')
        self.api_status.pack(anchor=tk.W, padx=(4, 0))

        sep2 = ttk.Separator(action_frame, orient='horizontal')
        sep2.pack(fill=tk.X, pady=8)

        self.btn_proofread = ttk.Button(action_frame, text="[Step 2.5] 人工校对修正",
                                         command=self.open_proofread_window, style='Action.TButton')
        self.btn_proofread.pack(fill=tk.X, pady=(0, 3))
        self.proofread_status = ttk.Label(action_frame, text="-- 可选步骤 --",
                                           style='Status.TLabel', foreground='gray')
        self.proofread_status.pack(anchor=tk.W, padx=(4, 0))

        sep3 = ttk.Separator(action_frame, orient='horizontal')
        sep3.pack(fill=tk.X, pady=8)

        self.btn_render = ttk.Button(action_frame, text="[Step 3] 渲染并合成视频",
                                      command=self.render_and_compose, style='Action.TButton')
        self.btn_render.pack(fill=tk.X, pady=(0, 3))
        self.render_status = ttk.Label(action_frame, text="-- 等待执行 --",
                                        style='Status.TLabel', foreground='gray')
        self.render_status.pack(anchor=tk.W, padx=(4, 0))

    def _create_prompt_editor(self, parent):
        prompt_frame = ttk.LabelFrame(parent, text="API 提示词编辑", padding="8")
        prompt_frame.pack(fill=tk.BOTH, expand=True, pady=(0, 8))

        header_row = ttk.Frame(prompt_frame)
        header_row.pack(fill=tk.X)

        ttk.Label(header_row, text="系统提示词:").pack(side=tk.LEFT)
        self.prompt_mode_label = ttk.Label(header_row, text="(默认)", foreground='#666',
                                           font=('Microsoft YaHei', 8))
        self.prompt_mode_label.pack(side=tk.RIGHT)

        self.prompt_text = scrolledtext.ScrolledText(prompt_frame, height=7, wrap=tk.WORD,
                                                      font=('Microsoft YaHei', 9))
        self.prompt_text.pack(fill=tk.BOTH, expand=True, pady=(4, 0))

        btn_row = ttk.Frame(prompt_frame)
        btn_row.pack(fill=tk.X, pady=(4, 0))

        ttk.Button(btn_row, text="保存当前", command=self.save_custom_prompt,
                   style='Small.TButton').pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(btn_row, text="恢复默认", command=self.load_default_prompt,
                   style='Small.TButton').pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(btn_row, text="加载已保存", command=self.load_saved_prompt,
                   style='Small.TButton').pack(side=tk.LEFT)

    def _create_bg_section(self, parent):
        theme_frame = ttk.LabelFrame(parent, text="视觉主题模板", padding="8")
        theme_frame.pack(fill=tk.X, pady=(0, 8))

        theme_row = ttk.Frame(theme_frame)
        theme_row.pack(fill=tk.X)

        ttk.Label(theme_row, text="主题:", width=8).pack(side=tk.LEFT)
        self.theme_var = tk.StringVar()
        self.theme_combo = ttk.Combobox(theme_row, textvariable=self.theme_var,
                                        state="readonly", width=28)
        self.theme_combo.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(4, 4))
        self.theme_combo.bind("<<ComboboxSelected>>", self._on_theme_selected)

        ttk.Button(theme_row, text="应用", command=self._apply_selected_theme,
                   style='Small.TButton').pack(side=tk.LEFT)

        self.theme_desc_label = ttk.Label(theme_frame, text="", foreground='#666',
                                          font=('Microsoft YaHei', 8))
        self.theme_desc_label.pack(fill=tk.X, pady=(4, 0))

        self._init_theme_selector()

        bg_frame = ttk.LabelFrame(parent, text="背景图片设置 (自动裁切为3:2)", padding="8")
        bg_frame.pack(fill=tk.X)

        self.bg_label = ttk.Label(bg_frame, text="未选择背景图片 (使用默认)", style='Info.TLabel')
        self.bg_label.pack(fill=tk.X)

        btn_row = ttk.Frame(bg_frame)
        btn_row.pack(fill=tk.X, pady=(4, 0))
        ttk.Button(btn_row, text="导入背景图", command=self.import_bg_image,
                   style='Small.TButton').pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(btn_row, text="清除", command=self.clear_bg_image,
                   style='Small.TButton').pack(side=tk.LEFT)
        ttk.Button(btn_row, text="预览裁切", command=self.preview_bg_crop,
                   style='Small.TButton').pack(side=tk.LEFT, padx=(4, 0))

        crop_info = ttk.Label(bg_frame, text="教学部分: 1080x720 (3:2横屏)", 
                              foreground='#666', font=('Microsoft YaHei', 8))
        crop_info.pack(fill=tk.X, pady=(4, 0))

        color_frame = ttk.LabelFrame(parent, text="字体颜色设置", padding="8")
        color_frame.pack(fill=tk.X, pady=(8, 0))

        self.text_colors = {
            "japanese": tk.StringVar(value="#ffffff"),
            "chinese": tk.StringVar(value="#00d9ff"),
            "vocabulary": tk.StringVar(value="#ffd700"),
            "grammar": tk.StringVar(value="#98fb98"),
        }

        self.color_labels = {}
        color_items = [
            ("japanese", "日语原文", "#ffffff"),
            ("chinese", "中文翻译", "#00d9ff"),
            ("vocabulary", "词汇解析", "#ffd700"),
            ("grammar", "语法讲解", "#98fb98"),
        ]

        for key, label, default_color in color_items:
            row = ttk.Frame(color_frame)
            row.pack(fill=tk.X, pady=2)
            
            ttk.Label(row, text=f"{label}:", width=10).pack(side=tk.LEFT)
            
            color_btn = tk.Label(row, bg=default_color, width=3, relief="solid", cursor="hand2")
            color_btn.pack(side=tk.LEFT, padx=(4, 8))
            color_btn.bind("<Button-1>", lambda e, k=key: self._choose_color(k))
            self.color_labels[key] = color_btn
            
            hex_label = ttk.Label(row, text=default_color, width=10)
            hex_label.pack(side=tk.LEFT)
            setattr(self, f"_{key}_hex_label", hex_label)
            
            ttk.Button(row, text="重置", command=lambda k=key, c=default_color: self._reset_color(k, c),
                      style='Small.TButton').pack(side=tk.LEFT, padx=(4, 0))

        preset_frame = ttk.Frame(color_frame)
        preset_frame.pack(fill=tk.X, pady=(8, 0))
        ttk.Label(preset_frame, text="预设方案:").pack(side=tk.LEFT)
        ttk.Button(preset_frame, text="深色背景", command=lambda: self._apply_color_preset("dark"),
                  style='Small.TButton').pack(side=tk.LEFT, padx=(4, 0))
        ttk.Button(preset_frame, text="浅色背景", command=lambda: self._apply_color_preset("light"),
                  style='Small.TButton').pack(side=tk.LEFT, padx=(4, 0))

        video_crop_frame = ttk.LabelFrame(parent, text="视频裁切模式 (目标: 1080x720 3:2横屏)", padding="8")
        video_crop_frame.pack(fill=tk.X, pady=(8, 0))

        self.video_crop_mode = tk.StringVar(value="fit")

        modes = [
            ("fit", "适应屏幕 (加黑边)", "保留完整画面，不足部分添加黑边"),
            ("crop_center", "居中裁切", "填满画面，裁切多余部分，居中"),
            ("crop_top", "顶部裁切", "填满画面，保留顶部区域"),
            ("crop_bottom", "底部裁切", "填满画面，保留底部区域"),
        ]

        for value, label, desc in modes:
            row = ttk.Frame(video_crop_frame)
            row.pack(fill=tk.X, pady=1)
            ttk.Radiobutton(row, text=label, value=value, 
                           variable=self.video_crop_mode).pack(side=tk.LEFT)
            ttk.Label(row, text=f"  {desc}", foreground='#888',
                     font=('Microsoft YaHei', 8)).pack(side=tk.LEFT)

    def _create_preview_btn_section(self, parent):
        preview_frame = ttk.LabelFrame(parent, text="解析结果预览", padding="8")
        preview_frame.pack(fill=tk.X, pady=(8, 0))

        info_row = ttk.Frame(preview_frame)
        info_row.pack(fill=tk.X)

        self.preview_info_label = ttk.Label(info_row, text="完成 Step 2 后可预览",
                                            style='Info.TLabel', foreground='#888')
        self.preview_info_label.pack(side=tk.LEFT)

        nav_row = ttk.Frame(preview_frame)
        nav_row.pack(fill=tk.X, pady=(4, 0))

        ttk.Button(nav_row, text="< 上一个", command=self.preview_prev,
                   style='Small.TButton').pack(side=tk.LEFT, padx=(0, 4))
        self.preview_idx_label = ttk.Label(nav_row, text="- / -", width=12,
                                           anchor=tk.CENTER)
        self.preview_idx_label.pack(side=tk.LEFT, fill=tk.X, expand=True)
        ttk.Button(nav_row, text="下一个 >", command=self.preview_next,
                   style='Small.TButton').pack(side=tk.RIGHT, padx=(4, 0))

        ttk.Button(preview_frame, text="打开预览窗口", command=self.open_preview_window,
                   style='Action.TButton').pack(fill=tk.X, pady=(4, 0))

        export_row = ttk.Frame(preview_frame)
        export_row.pack(fill=tk.X, pady=(4, 0))
        ttk.Button(export_row, text="导出 SRT 字幕", command=self.export_srt_file,
                   style='Small.TButton').pack(side=tk.LEFT)

    def _bind_events(self):
        self.prompt_text.bind('<KeyRelease>', self._on_prompt_change)

    def _on_prompt_change(self, event=None):
        current = self.prompt_text.get('1.0', tk.END).strip()
        if not current or current == DEFAULT_SYSTEM_PROMPT.strip():
            self.prompt_mode_label.config(text="(默认)", foreground='#666')
        else:
            self.prompt_mode_label.config(text="(自定义)", foreground='#d35400')

    def _init_theme_selector(self):
        themes = list_themes()
        display_names = []
        self._theme_map = {}
        for theme in themes:
            display = f"{theme['name']}"
            display_names.append(display)
            self._theme_map[display] = theme['id']
        if not display_names:
            display_names = ["默认"]
            self._theme_map["默认"] = DEFAULT_THEME_ID
        self.theme_combo['values'] = display_names
        default_display = next(
            (d for d, tid in self._theme_map.items() if tid == DEFAULT_THEME_ID),
            display_names[0]
        )
        self.theme_var.set(default_display)
        self._update_theme_description(self._theme_map.get(default_display, DEFAULT_THEME_ID))

    def _update_theme_description(self, theme_id: str):
        try:
            theme = load_theme(theme_id)
            self.theme_desc_label.config(text=theme.get("description", ""))
        except FileNotFoundError:
            self.theme_desc_label.config(text="")

    def _on_theme_selected(self, event=None):
        display = self.theme_var.get()
        theme_id = self._theme_map.get(display, DEFAULT_THEME_ID)
        self._update_theme_description(theme_id)

    def _apply_selected_theme(self):
        display = self.theme_var.get()
        theme_id = self._theme_map.get(display, DEFAULT_THEME_ID)
        try:
            theme = load_theme(theme_id)
            render = theme["render"]
            self.current_theme_id = theme_id

            color_map = {
                "japanese": "text_color_japanese",
                "chinese": "text_color_chinese",
                "vocabulary": "text_color_vocabulary",
                "grammar": "text_color_grammar",
            }
            for ui_key, render_key in color_map.items():
                if render_key in render:
                    self.text_colors[ui_key].set(render[render_key])
                    self.color_labels[ui_key].config(bg=render[render_key])
                    getattr(self, f"_{ui_key}_hex_label").config(text=render[render_key])

            self._log(f"[THEME] 已应用主题: {theme.get('name', theme_id)}")
            self._update_theme_description(theme_id)
        except Exception as e:
            messagebox.showerror("错误", f"应用主题失败: {e}")

    def _get_renderer_config(self) -> dict:
        overrides = {
            "text_color_japanese": self.text_colors["japanese"].get(),
            "text_color_chinese": self.text_colors["chinese"].get(),
            "text_color_vocabulary": self.text_colors["vocabulary"].get(),
            "text_color_grammar": self.text_colors["grammar"].get(),
        }
        return get_render_config(self.current_theme_id, overrides)

    def _create_renderer(self, output_dir: Path) -> "Renderer":
        from src.renderer import Renderer
        renderer = Renderer(vertical_mode=True, output_dir=output_dir, config=self._get_renderer_config())
        if self.bg_image_path:
            renderer.set_background_image(str(self.bg_image_path))
        return renderer

    def export_srt_file(self):
        segments = self.analyzed_segments or self.timeline_segments
        if not segments:
            messagebox.showwarning("提示", "请先完成语音识别或 API 分析")
            return

        default_name = "subtitles.srt"
        if self.work_dir:
            default_name = f"{self.work_dir.name}.srt"

        save_path = filedialog.asksaveasfilename(
            title="导出 SRT 字幕",
            defaultextension=".srt",
            initialfile=default_name,
            filetypes=[("SRT 字幕", "*.srt"), ("所有文件", "*.*")]
        )
        if not save_path:
            return

        try:
            export_srt(segments, Path(save_path), mode="bilingual")
            self._log(f"[EXPORT] SRT 字幕已导出: {Path(save_path).name}")
            messagebox.showinfo("成功", f"字幕已导出:\n{save_path}")
        except Exception as e:
            messagebox.showerror("错误", f"导出失败: {e}")

    def _load_saved_prompt(self):
        if PROMPT_SAVE_FILE.exists():
            try:
                content = PROMPT_SAVE_FILE.read_text(encoding='utf-8').strip()
                if content:
                    self.prompt_text.delete('1.0', tk.END)
                    self.prompt_text.insert('1.0', content)
                    self._log("[PROMPT] 已加载上次保存的自定义提示词")
            except Exception as e:
                self._log(f"[WARN] 加载提示词失败: {e}")
        else:
            self.prompt_text.insert('1.0', DEFAULT_SYSTEM_PROMPT)
        self._on_prompt_change()

    def save_custom_prompt(self):
        content = self.prompt_text.get('1.0', tk.END).strip()
        if not content:
            messagebox.showwarning("提示", "提示词内容为空")
            return
        try:
            PROMPT_SAVE_FILE.write_text(content, encoding='utf-8')
            messagebox.showinfo("成功", f"提示词已保存到:\n{PROMPT_SAVE_FILE.name}")
            self._log(f"[PROMPT] 提示词已保存 ({len(content)} 字符)")
            self._on_prompt_change()
        except Exception as e:
            messagebox.showerror("错误", f"保存失败: {e}")

    def load_default_prompt(self):
        self.prompt_text.delete('1.0', tk.END)
        self.prompt_text.insert('1.0', DEFAULT_SYSTEM_PROMPT)
        self._log("[PROMPT] 已恢复默认提示词")
        self._on_prompt_change()

    def load_saved_prompt(self):
        if PROMPT_SAVE_FILE.exists():
            try:
                content = PROMPT_SAVE_FILE.read_text(encoding='utf-8').strip()
                if content:
                    self.prompt_text.delete('1.0', tk.END)
                    self.prompt_text.insert('1.0', content)
                    self._log("[PROMPT] 已加载保存的提示词")
                    self._on_prompt_change()
                    return
            except Exception as e:
                messagebox.showerror("错误", f"加载失败: {e}")
        else:
            messagebox.showinfo("提示", "没有找到已保存的提示词")

    def reset_api_config(self):
        self.api_url_var.set(LLM_CONFIG["api_url"])
        self.api_key_var.set(LLM_CONFIG["api_key"])
        self.api_model_var.set(LLM_CONFIG["model"])
        self._log("[API] 配置已恢复默认")

    def test_api_connection(self):
        url = self.api_url_var.get().strip()
        key = self.api_key_var.get().strip()
        model = self.api_model_var.get().strip()

        if not all([url, key, model]):
            messagebox.showwarning("提示", "请填写完整的 API 配置")
            return

        self._log("[API] 测试连接中...")
        try:
            import requests
            headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
            payload = {
                "model": model,
                "messages": [{"role": "user", "content": "hi"}],
                "max_tokens": 5
            }
            resp = requests.post(url, headers=headers, json=payload, timeout=15)
            if resp.status_code == 200:
                messagebox.showinfo("成功", "API 连接成功!")
                self._log("[API] 连接测试成功")
            else:
                messagebox.showerror("失败", f"HTTP {resp.status_code}: {resp.text[:200]}")
                self._log(f"[API] 连接失败: HTTP {resp.status_code}")
        except Exception as e:
            messagebox.showerror("错误", str(e)[:200])
            self._log(f"[API] 连接异常: {e}")

    def _log(self, message):
        self.log_text.insert(tk.END, message + "\n")
        self.log_text.see(tk.END)
        self.root.update_idletasks()

    def clear_log(self):
        self.log_text.delete('1.0', tk.END)

    def import_subtitle_file(self):
        path = filedialog.askopenfilename(
            title="选择字幕文件",
            filetypes=[
                ("字幕文件", "*.srt *.ass *.ssa *.vtt"),
                ("SRT 字幕", "*.srt"),
                ("ASS/SSA 字幕", "*.ass *.ssa"),
                ("VTT 字幕", "*.vtt"),
                ("所有文件", "*.*"),
            ],
        )
        if not path:
            return

        try:
            self.subtitle_file_path = Path(path)
            self.raw_subtitle_cues = parse_subtitle_file(self.subtitle_file_path)
            self.subtitle_time_offset = float(self.subtitle_offset_var.get())
            self.subtitle_applied = False

            self.subtitle_label.config(
                text=f"[已导入] {self.subtitle_file_path.name} ({len(self.raw_subtitle_cues)} 条)",
                foreground='#27ae60',
            )
            self.subtitle_status_label.config(
                text=f"已解析 {len(self.raw_subtitle_cues)} 条字幕，请设置裁剪范围后点击「应用字幕」",
                foreground='#0066cc',
            )
            self._log(f"[SUB] 字幕已导入: {self.subtitle_file_path.name} ({len(self.raw_subtitle_cues)} 条)")

            if self.video_path and self.trim_end > self.trim_start:
                self.apply_subtitle_timeline()
        except Exception as e:
            self.subtitle_file_path = None
            self.raw_subtitle_cues = []
            self.subtitle_applied = False
            self.subtitle_label.config(text="导入失败", foreground='red')
            messagebox.showerror("字幕导入失败", str(e))
            self._log(f"[ERROR] 字幕导入失败: {e}")

    def clear_subtitle_file(self):
        self.subtitle_file_path = None
        self.raw_subtitle_cues = []
        self.subtitle_applied = False
        self.subtitle_time_offset = 0.0
        self.subtitle_offset_var.set(0.0)
        self.subtitle_label.config(text="未导入字幕", foreground='black')
        self.subtitle_status_label.config(
            text="支持 SRT / ASS / VTT，导入后按裁剪范围自动提取",
            foreground='#666',
        )
        self._log("[SUB] 已清除字幕")

    def apply_subtitle_offset(self):
        if not self.raw_subtitle_cues:
            messagebox.showwarning("提示", "请先导入字幕文件")
            return
        self.subtitle_time_offset = float(self.subtitle_offset_var.get())
        self._log(f"[SUB] 时间轴偏移已设为 {self.subtitle_time_offset:+.2f}s")
        if self.video_path and self.trim_end > self.trim_start:
            self.apply_subtitle_timeline()

    def _ensure_work_dir(self):
        if self.work_dir and self.work_dir.exists():
            return self.work_dir

        if not self.video_path:
            raise RuntimeError("请先导入视频")

        from datetime import datetime
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.work_dir = TEMP_DIR / f"{self.video_path.stem}_{timestamp}"
        self.work_dir.mkdir(exist_ok=True, parents=True)
        self.workdir_label.config(text=self.work_dir.name, foreground='#27ae60')
        self._log(f"[WORKDIR] 已创建工作目录: {self.work_dir}")
        return self.work_dir

    def apply_subtitle_timeline(self):
        if not self.raw_subtitle_cues:
            messagebox.showwarning("提示", "请先导入字幕文件")
            return
        if not self.video_path:
            messagebox.showwarning("提示", "请先导入视频")
            return
        if self.trim_end - self.trim_start < 0.1:
            messagebox.showwarning("提示", "请先设置有效的裁剪范围")
            return

        try:
            self.subtitle_time_offset = float(self.subtitle_offset_var.get())
            work_dir = self._ensure_work_dir()

            self.timeline_segments = filter_cues_to_segments(
                self.raw_subtitle_cues,
                self.trim_start,
                self.trim_end,
                offset=self.subtitle_time_offset,
            )

            if not self.timeline_segments:
                messagebox.showwarning(
                    "提示",
                    f"裁剪范围 {self._format_time(self.trim_start)} ~ {self._format_time(self.trim_end)} "
                    f"内未匹配到字幕。\n可尝试调整裁剪范围或时间轴偏移。"
                )
                self.subtitle_status_label.config(text="当前裁剪范围内无匹配字幕", foreground='orange')
                return

            stt = STTProcessor(output_dir=work_dir)
            timeline_json = work_dir / "timeline.json"
            stt.save_timeline(self.timeline_segments, timeline_json)

            meta = {
                "subtitle_file": str(self.subtitle_file_path),
                "trim_start": self.trim_start,
                "trim_end": self.trim_end,
                "offset": self.subtitle_time_offset,
                "segment_count": len(self.timeline_segments),
            }
            with open(work_dir / "subtitle_meta.json", "w", encoding="utf-8") as f:
                json.dump(meta, f, ensure_ascii=False, indent=2)

            self.trim_start_saved = self.trim_start
            self.trim_end_saved = self.trim_end
            self.original_video_path_saved = self.video_path
            self.subtitle_applied = True
            self.analyzed_segments = []

            has_prefilled = sum(1 for s in self.timeline_segments if s.chinese_translation)
            self._log(f"\n{'='*50}")
            self._log(f"[SUB] 字幕已应用到时间轴")
            self._log(f"裁剪范围: {self._format_time(self.trim_start)} ~ {self._format_time(self.trim_end)}")
            self._log(f"时间轴偏移: {self.subtitle_time_offset:+.2f}s")
            self._log(f"匹配片段: {len(self.timeline_segments)} 条")
            if has_prefilled:
                self._log(f"其中 {has_prefilled} 条已含中文字幕")

            self.whisper_status.config(
                text=f"<< 已跳过 ({len(self.timeline_segments)}段, 字幕)",
                foreground='green',
            )
            self.subtitle_status_label.config(
                text=f"已应用 {len(self.timeline_segments)} 条 (偏移 {self.subtitle_time_offset:+.1f}s)",
                foreground='#27ae60',
            )
            self.preview_info_label.config(
                text=f"字幕已就绪 ({len(self.timeline_segments)}段)，可执行 Step 2",
                foreground='#27ae60',
            )
            self.api_status.config(text="-- 等待执行 --", foreground='gray')
            messagebox.showinfo(
                "成功",
                f"已根据裁剪范围提取 {len(self.timeline_segments)} 条字幕。\n可直接执行 Step 2 API 分析。"
            )
        except Exception as e:
            messagebox.showerror("错误", f"应用字幕失败: {e}")
            self._log(f"[ERROR] 应用字幕失败: {e}")

    def _reapply_subtitle_if_loaded(self):
        if not self.raw_subtitle_cues or not self.video_path:
            return
        if self.trim_end - self.trim_start < 0.1:
            return

        prev_count = len(self.timeline_segments)
        self.timeline_segments = filter_cues_to_segments(
            self.raw_subtitle_cues,
            self.trim_start,
            self.trim_end,
            offset=self.subtitle_time_offset,
        )

        count = len(self.timeline_segments)
        if self.subtitle_applied:
            self.analyzed_segments = []
            if self.work_dir:
                stt = STTProcessor(output_dir=self.work_dir)
                stt.save_timeline(self.timeline_segments, self.work_dir / "timeline.json")

            self.whisper_status.config(
                text=f"<< 已跳过 ({count}段, 字幕)",
                foreground='green',
            )
            self.subtitle_status_label.config(
                text=f"已更新 {count} 条 (偏移 {self.subtitle_time_offset:+.1f}s)",
                foreground='#27ae60',
            )
            self._log(f"[SUB] 裁剪范围变化，字幕已重新匹配: {prev_count} -> {count} 条")
        else:
            self.subtitle_status_label.config(
                text=f"预览匹配 {count} 条 (偏移 {self.subtitle_time_offset:+.1f}s)，点击「应用字幕」确认",
                foreground='#0066cc',
            )

    def _format_time(self, seconds):
        mins = int(seconds // 60)
        secs = int(seconds % 60)
        return f"{mins:02d}:{secs:02d}"

    def import_video(self):
        path = filedialog.askopenfilename(
            title="选择视频文件",
            filetypes=[("Video files", "*.mp4 *.avi *.mkv *.mov *.wmv"), ("All files", "*.*")]
        )
        if not path:
            return

        self.video_path = Path(path)
        self.is_loaded_from_workdir = False
        self.clipped_video_path = None
        self.clear_subtitle_file()
        self.video_label.config(text=self.video_path.name)
        self.clip_status_label.config(text="")

        try:
            extractor = AudioExtractor()
            info = extractor.get_video_info(self.video_path)
            self.video_duration = info['duration']
            if self.video_duration <= 0:
                raise ValueError("无法获取有效视频时长")

            duration_str = self._format_time(self.video_duration)
            self.duration_label.config(text=f"时长: {duration_str}")

            self.trim_start = 0.0
            self.trim_end = self.video_duration
            self.range_slider.set_duration(self.video_duration)
            self.range_slider.set_values(0, self.video_duration)
            self._update_trim_labels()
            self._trim_preview_panel.load_video(self.video_path)
            self._trim_preview_panel.set_trim_range(self.trim_start, self.trim_end, "start")

            self._log(f"[INFO] 视频已加载: {self.video_path.name}")
            self._log(
                f"[INFO] 时长: {duration_str}, 分辨率: {info['width']}x{info['height']}, "
                f"FPS: {info['fps']:.2f}"
            )
        except Exception as e:
            err_text = str(e)
            hint = "请确认已安装 FFmpeg，且文件未损坏。"
            if "未找到 ffprobe" in err_text or "未找到 ffmpeg" in err_text:
                hint = (
                    "未检测到 FFmpeg。\n"
                    "请安装后重启程序，并确保 ffmpeg/ffprobe 在系统 PATH 中。"
                )
            messagebox.showerror(
                "视频读取失败",
                f"无法读取视频文件:\n{self.video_path.name}\n\n{err_text}\n\n{hint}"
            )
            self._log(f"[ERROR] 视频加载失败: {e}")
            self.video_path = None
            self._trim_preview_panel.clear()

    def select_work_dir(self):
        path = filedialog.askdirectory(title="选择工作目录")
        if not path:
            return

        self.work_dir = Path(path)
        self.workdir_label.config(text=self.work_dir.name, foreground='#27ae60')
        self._log(f"\n{'='*50}")
        self._log(f"[WORKDIR] 已选择工作目录: {self.work_dir}")

        self._scan_work_dir()

    def _scan_work_dir(self):
        if not self.work_dir:
            return

        found_resources = []

        clip_mp4 = None
        for f in self.work_dir.glob("*_clip.mp4"):
            clip_mp4 = f
            break

        if not clip_mp4:
            for f in self.work_dir.glob("*.mp4"):
                if "_explained" not in f.name:
                    clip_mp4 = f
                    break

        if clip_mp4:
            self.video_path = clip_mp4
            self.clipped_video_path = clip_mp4
            self.is_loaded_from_workdir = True
            self.video_label.config(text=f"[已裁剪] {clip_mp4.name}")
            self.clip_status_label.config(text="已加载", foreground='#27ae60')
            found_resources.append("视频片段")

            try:
                extractor = AudioExtractor()
                info = extractor.get_video_info(clip_mp4)
                self.video_duration = info['duration']
                self.duration_label.config(text=f"时长: {self._format_time(self.video_duration)}")
                self.trim_start = 0.0
                self.trim_end = self.video_duration
                self.range_slider.set_duration(self.video_duration)
                self.range_slider.set_values(0, self.video_duration)
                self._update_trim_labels()
                self._trim_preview_panel.load_video(clip_mp4)
                self._trim_preview_panel.set_trim_range(self.trim_start, self.trim_end, "start")
            except Exception as e:
                self._log(f"[WARN] 无法读取视频信息: {e}")

        timeline_json = self.work_dir / "timeline.json"
        if timeline_json.exists():
            found_resources.append("timeline.json")
            self._log(f"[FOUND] timeline.json 存在")

            try:
                stt = STTProcessor(output_dir=self.work_dir)
                self.timeline_segments = stt.load_timeline(timeline_json)
                self._log(f"[LOADED] 已加载 {len(self.timeline_segments)} 个时间轴片段")
                self.whisper_status.config(
                    text=f"<< 已加载 ({len(self.timeline_segments)}段)",
                    foreground='green'
                )
                self.preview_info_label.config(
                    text=f"已加载 timeline ({len(self.timeline_segments)}段)",
                    foreground='#27ae60'
                )
            except Exception as e:
                self._log(f"[ERROR] 加载 timeline.json 失败: {e}")
                self.timeline_segments = []

        timeline_filled_json = self.work_dir / "timeline_filled.json"
        progress_json = self.work_dir / "timeline_filled_progress.json"
        
        if timeline_filled_json.exists():
            found_resources.append("timeline_filled.json")
            self._log(f"[FOUND] timeline_filled.json 存在")

            try:
                with open(timeline_filled_json, 'r', encoding='utf-8') as f:
                    data = json.load(f)

                self.analyzed_segments = []
                for item in data:
                    seg = SubtitleSegment(
                        id=item['id'],
                        start_time=item['start_time'],
                        end_time=item['end_time'],
                        japanese_sentence=item['japanese_sentence'],
                        chinese_translation=item.get('chinese_translation', ''),
                        vocabulary=item.get('vocabulary', []),
                        grammar=item.get('grammar', [])
                    )
                    self.analyzed_segments.append(seg)

                self.timeline_segments = self.analyzed_segments
                self.current_preview_idx = 0

                self._log(f"[LOADED] 已加载 {len(self.analyzed_segments)} 个完整分析片段")
                self.api_status.config(
                    text=f"<< 已加载 ({len(self.analyzed_segments)}段)",
                    foreground='green'
                )
                self.proofread_status.config(
                    text="<< 可校对",
                    foreground='#0066cc'
                )
                self._update_preview_info()
            except Exception as e:
                self._log(f"[ERROR] 加载 timeline_filled.json 失败: {e}")
        
        elif progress_json.exists():
            found_resources.append("timeline_filled_progress.json (未完成)")
            self._log(f"[FOUND] timeline_filled_progress.json 存在 (未完成的分析)")
            
            try:
                with open(progress_json, 'r', encoding='utf-8') as f:
                    saved_results = json.load(f)
                progress_count = len(saved_results)
                total_count = len(self.timeline_segments) if self.timeline_segments else 0
                self._log(f"[INFO] 已处理 {progress_count}/{total_count} 个片段，可继续分析")
                self.api_status.config(
                    text=f"<< 进度: {progress_count}/{total_count} (可继续)",
                    foreground='orange'
                )
            except Exception as e:
                self._log(f"[ERROR] 读取进度文件失败: {e}")

        frames_dir = self.work_dir / "frames"
        if frames_dir.exists() and list(frames_dir.glob("*.png")):
            found_resources.append("frames/")
            self._log(f"[FOUND] frames/ 目录存在")

        if "视频片段" not in found_resources:
            self._log("[WARN] 未找到视频文件，渲染时需要视频片段")

        if found_resources:
            self.resource_status_label.config(
                text=f"已识别: {', '.join(found_resources)}",
                foreground='#27ae60'
            )
            self._log(f"[SCAN] 发现资源: {', '.join(found_resources)}")
        else:
            self.resource_status_label.config(
                text="未发现已有资源，将创建新项目",
                foreground='#e67e22'
            )
            self._log("[SCAN] 未发现已有资源")

    def _on_range_change(self, start: float, end: float, active_handle: str = "start"):
        if not self.video_duration:
            return
        self.trim_start = start
        self.trim_end = end
        self._update_trim_labels()
        if self._trim_preview_panel:
            self._trim_preview_panel.set_trim_range(start, end, active_handle)
        if self.raw_subtitle_cues:
            self._reapply_subtitle_if_loaded()

    def _update_trim_labels(self):
        duration = max(0.0, self.trim_end - self.trim_start)
        self.start_time_label.config(text=f"起点 {self._format_time(self.trim_start)}")
        self.end_time_label.config(text=f"终点 {self._format_time(self.trim_end)}")
        self.range_duration_label.config(text=f"片段 {self._format_time(duration)}")
        self.trim_info_label.config(
            text=f"选中: {self._format_time(self.trim_start)} ~ {self._format_time(self.trim_end)} "
                 f"(共{self._format_time(duration)})"
        )

    def confirm_clip(self):
        if not self.video_path:
            messagebox.showwarning("提示", "请先导入视频")
            return
        
        if not self.work_dir:
            messagebox.showwarning("提示", "请先选择工作目录")
            return

        duration = self.trim_end - self.trim_start
        if duration < 1:
            messagebox.showwarning("提示", "选中的片段太短（至少1秒）")
            return

        self.btn_confirm_clip.config(state=tk.DISABLED)
        self.clip_status_label.config(text="裁剪中...", foreground='orange')

        output_name = f"{self.video_path.stem}_clip.mp4"
        output_path = self.work_dir / output_name

        cmd = [
            "ffmpeg", "-y",
            "-ss", str(self.trim_start),
            "-i", str(self.video_path),
            "-to", str(duration),
            "-c:v", "libx264", "-preset", "medium",
            "-c:a", "aac",
            "-avoid_negative_ts", "1",
            str(output_path)
        ]

        self._log(f"[CLIP] 正在裁剪视频片段...")
        self._log(f"[CLIP] 时间范围: {self._format_time(self.trim_start)} ~ {self._format_time(self.trim_end)} ({duration:.1f}秒)")
        
        try:
            result = subprocess.run(
                cmd, capture_output=True, text=True, timeout=300,
                encoding="utf-8", errors="replace",
            )
            if result.returncode == 0:
                self.clipped_video_path = output_path
                self.video_label.config(text=f"[已裁剪] {output_name}")
                self.clip_status_label.config(text=f"OK ({duration:.1f}秒)", foreground='#27ae60')
                self._log(f"[CLIP] 裁剪完成: {output_path}")
                self._log(f"[CLIP] 文件大小: {output_path.stat().st_size / 1024 / 1024:.2f} MB")
                
                self.skip_video_clip.set(True)
                self._log("[CLIP] 已自动勾选'跳过视频片段生成'")
            else:
                self.clip_status_label.config(text="失败", foreground='red')
                self._log(f"[ERROR] 裁剪失败: {result.stderr[:300]}")
        except subprocess.TimeoutExpired:
            self.clip_status_label.config(text="超时", foreground='red')
            self._log(f"[ERROR] 裁剪超时（超过300秒）")
        except Exception as e:
            self.clip_status_label.config(text="异常", foreground='red')
            self._log(f"[ERROR] 裁剪异常: {e}")
        finally:
            self.btn_confirm_clip.config(state=tk.NORMAL)

    def import_bg_image(self):
        path = filedialog.askopenfilename(
            title="选择背景图片",
            filetypes=[("Image files", "*.png *.jpg *.jpeg *.bmp"), ("All files", "*.*")]
        )
        if path:
            self.bg_image_path = Path(path)
            self.bg_label.config(text=f"[OK] {self.bg_image_path.name}")
            self._log(f"[BG] 背景图片已加载: {self.bg_image_path.name}")

    def clear_bg_image(self):
        self.bg_image_path = None
        self.bg_label.config(text="未选择背景图片 (使用默认)")
        self._log("[BG] 背景图片已清除")

    def preview_bg_crop(self):
        if not self.bg_image_path:
            messagebox.showwarning("提示", "请先导入背景图片")
            return

        try:
            from src.config import OUTPUT_CONFIG
            img = Image.open(self.bg_image_path).convert('RGB')
            
            target_width = OUTPUT_CONFIG["width"]
            target_height = int(OUTPUT_CONFIG["height"] * OUTPUT_CONFIG["explanation_ratio"])
            target_ratio = target_height / target_width
            
            img_ratio = img.height / img.width
            
            if img_ratio > target_ratio:
                new_height = int(img.width * target_ratio)
                top = (img.height - new_height) // 2
                cropped = img.crop((0, top, img.width, top + new_height))
                crop_info = f"从顶部/底部裁切 (原比例 {img.width}:{img.height})"
            elif img_ratio < target_ratio:
                new_width = int(img.height / target_ratio)
                left = (img.width - new_width) // 2
                cropped = img.crop((left, 0, left + new_width, img.height))
                crop_info = f"从左侧/右侧裁切 (原比例 {img.width}:{img.height})"
            else:
                cropped = img
                crop_info = "无需裁切 (已是3:2比例)"
            
            cropped = cropped.resize((target_width, target_height), Image.LANCZOS)
            
            preview_window = tk.Toplevel(self.root)
            preview_window.title(f"背景图裁切预览 - {crop_info}")
            preview_window.geometry("600x500")
            
            display_img = cropped.copy()
            display_img.thumbnail((580, 450), Image.LANCZOS)
            photo = ImageTk.PhotoImage(display_img)
            
            canvas = tk.Canvas(preview_window, bg='#1a1a2e', highlightthickness=0)
            canvas.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
            canvas.create_image(canvas.winfo_reqwidth()//2, canvas.winfo_reqheight()//2, 
                               image=photo, anchor=tk.CENTER)
            canvas.image = photo
            
            info_label = ttk.Label(preview_window, 
                                   text=f"输出尺寸: {OUTPUT_CONFIG['width']}x{cropped.height} | {crop_info}",
                                   font=('Microsoft YaHei', 9))
            info_label.pack(pady=(0, 10))
            
            self._log(f"[BG] 裁切预览: {crop_info}")
            
        except Exception as e:
            self._log(f"[ERROR] 预览失败: {e}")
            messagebox.showerror("错误", f"预览失败: {e}")

    def _choose_color(self, color_key):
        from tkinter import colorchooser
        current_color = self.text_colors[color_key].get()
        result = colorchooser.askcolor(color=current_color, title=f"选择颜色 - {color_key}")
        if result[1]:
            new_color = result[1]
            self.text_colors[color_key].set(new_color)
            self.color_labels[color_key].config(bg=new_color)
            getattr(self, f"_{color_key}_hex_label").config(text=new_color)
            self._log(f"[COLOR] {color_key} 颜色已更改为 {new_color}")

    def _reset_color(self, color_key, default_color):
        self.text_colors[color_key].set(default_color)
        self.color_labels[color_key].config(bg=default_color)
        getattr(self, f"_{color_key}_hex_label").config(text=default_color)
        self._log(f"[COLOR] {color_key} 颜色已重置为 {default_color}")

    def _apply_color_preset(self, preset_name):
        presets = {
            "dark": {
                "japanese": "#ffffff",
                "chinese": "#00d9ff",
                "vocabulary": "#ffd700",
                "grammar": "#98fb98",
            },
            "light": {
                "japanese": "#1a1a2e",
                "chinese": "#0066cc",
                "vocabulary": "#cc8800",
                "grammar": "#228b22",
            }
        }
        
        if preset_name in presets:
            for key, color in presets[preset_name].items():
                self.text_colors[key].set(color)
                self.color_labels[key].config(bg=color)
                getattr(self, f"_{key}_hex_label").config(text=color)
            self._log(f"[COLOR] 已应用预设: {preset_name}")

    def run_whisper(self):
        if not self.video_path:
            messagebox.showwarning("提示", "请先导入视频")
            return

        if self.subtitle_applied and self.timeline_segments:
            if not messagebox.askyesno(
                "确认",
                f"已导入字幕并生成 {len(self.timeline_segments)} 个片段。\n"
                "运行 Whisper 将覆盖当前时间轴，是否继续？"
            ):
                return

        if self.trim_end - self.trim_start < 1:
            messagebox.showwarning("提示", "选中的片段太短（至少1秒）")
            return

        self.btn_whisper.config(state=tk.DISABLED)
        self.whisper_status.config(text=">> 执行中...", foreground='orange')

        thread = threading.Thread(target=self._whisper_thread, daemon=True)
        thread.start()

    def _whisper_thread(self):
        try:
            from datetime import datetime
            from src.config import OUTPUT_CONFIG
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            self.work_dir = TEMP_DIR / f"{self.video_path.stem}_{timestamp}"
            self.work_dir.mkdir(exist_ok=True, parents=True)

            self._log(f"\n{'='*50}")
            self._log(f"[STEP 1/3] Whisper 日语识别开始")
            self._log(f"工作目录: {self.work_dir}")
            self._log(f"剪切范围: {self._format_time(self.trim_start)} ~ {self._format_time(self.trim_end)}")
            self._log(f"输出格式: {OUTPUT_CONFIG['width']}x{OUTPUT_CONFIG['height']} (3:4竖屏)")

            clip_output = self.work_dir / f"{self.video_path.stem}_clip.wav"

            self._log("[1/2] 剪切并提取音频...")
            cmd = [
                "ffmpeg", "-y",
                "-ss", str(self.trim_start),
                "-i", str(self.video_path),
                "-to", str(self.trim_end - self.trim_start),
                "-vn", "-acodec", "pcm_s16le", "-ar", "16000", "-ac", "1",
                str(clip_output)
            ]
            subprocess.run(cmd, capture_output=True, check=True)

            skip_clip = self.skip_video_clip.get()
            clip_mp4 = self.work_dir / f"{self.video_path.stem}_clip.mp4"
            
            if not skip_clip:
                self._log(f"[INFO] 剪切视频片段 (保留原始比例)...")
                cmd2 = [
                    "ffmpeg", "-y",
                    "-ss", str(self.trim_start),
                    "-i", str(self.video_path),
                    "-to", str(self.trim_end - self.trim_start),
                    "-c:v", "libx264", "-preset", "medium",
                    "-c:a", "aac",
                    str(clip_mp4)
                ]
                subprocess.run(cmd2, capture_output=True, check=True)
            else:
                self._log(f"[INFO] 跳过视频片段生成 (将在合成时处理)")
                self.trim_start_saved = self.trim_start
                self.trim_end_saved = self.trim_end
                self.original_video_path_saved = self.video_path

            self._log("[2/2] 运行 Whisper 语音识别 (GPU)...")

            stt = STTProcessor(model_size="base", device="cuda", output_dir=self.work_dir)
            self.timeline_segments = stt.transcribe(clip_output)

            timeline_json = self.work_dir / "timeline.json"
            stt.save_timeline(self.timeline_segments, timeline_json)

            self._log(f"[DONE] 识别完成! 共 {len(self.timeline_segments)} 个片段")
            self._log(f"[OUTPUT] 时间轴JSON: {timeline_json.name}")

            self.root.after(0, lambda: self.whisper_status.config(
                text=f"<< 完成 ({len(self.timeline_segments)}段)", foreground='green'
            ))
            self.root.after(0, lambda: self.btn_whisper.config(state=tk.NORMAL))
            self.root.after(0, lambda: self.preview_info_label.config(
                text=f"已完成 Step 1 ({len(self.timeline_segments)}段)", foreground='#27ae60'
            ))

        except Exception as e:
            self._log(f"[ERROR] Whisper 失败: {e}")
            self.root.after(0, lambda: self.whisper_status.config(
                text=f"!! 失败: {str(e)[:30]}", foreground='red'
            ))
            self.root.after(0, lambda: self.btn_whisper.config(state=tk.NORMAL))

    def run_api_analysis(self):
        if not self.timeline_segments:
            messagebox.showwarning("提示", "请先运行 Whisper 识别或导入字幕")
            return

        self.btn_api.config(state=tk.DISABLED)
        self.api_status.config(text=">> 执行中...", foreground='orange')

        thread = threading.Thread(target=self._api_thread, daemon=True)
        thread.start()

    def _api_thread(self):
        try:
            custom_prompt = self.prompt_text.get('1.0', tk.END).strip()
            is_default = (custom_prompt == DEFAULT_SYSTEM_PROMPT.strip())

            self._log(f"\n{'='*50}")
            self._log(f"[STEP 2/3] API 知识点分析开始")
            self._log(f"使用 {'默认' if is_default else '自定义'} 提示词")

            analyzer = LLMAnalyzer(
                api_key=self.api_key_var.get().strip(),
                api_url=self.api_url_var.get().strip(),
                model=self.api_model_var.get().strip(),
                timeout=600
            )
            if custom_prompt and not is_default:
                analyzer.custom_system_prompt = custom_prompt

            total = len(self.timeline_segments)
            batch_size = 5

            progress_file = self.work_dir / "timeline_filled_progress.json"
            all_results = []
            start_idx = 0

            if progress_file.exists():
                try:
                    with open(progress_file, 'r', encoding='utf-8') as f:
                        saved_results = json.load(f)
                    all_results = saved_results
                    start_idx = len(all_results)
                    self._log(f"[RESUME] 发现进度文件，已处理 {start_idx}/{total} 个片段")
                except Exception as e:
                    self._log(f"[WARN] 读取进度文件失败: {e}，从头开始")

            if start_idx >= total:
                self._log(f"[INFO] 所有片段已处理完成")
            else:
                self._log(f"[INFO] 从第 {start_idx + 1} 个片段继续处理...")

            for i in range(start_idx, total, batch_size):
                batch = self.timeline_segments[i:i + batch_size]
                batch_num = i // batch_size + 1
                total_batches = (total + batch_size - 1) // batch_size

                self._log(f"处理批次 {batch_num}/{total_batches} ({len(batch)}个片段)...")
                results = analyzer.analyze_batch(batch)
                all_results.extend(results)

                with open(progress_file, 'w', encoding='utf-8') as f:
                    json.dump(all_results, f, ensure_ascii=False, indent=2)
                self._log(f"[SAVED] 进度已保存 ({len(all_results)}/{total})")

            for idx, seg in enumerate(self.timeline_segments):
                if idx < len(all_results):
                    seg.chinese_translation = all_results[idx].get('chinese_translation', '')
                    seg.vocabulary = all_results[idx].get('vocabulary', [])
                    seg.grammar = all_results[idx].get('grammar', [])

            self.analyzed_segments = self.timeline_segments
            self.current_preview_idx = 0

            filled_json = self.work_dir / "timeline_filled.json"
            data = [seg.to_dict() for seg in self.analyzed_segments]
            with open(filled_json, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)

            if progress_file.exists():
                progress_file.unlink()
                self._log(f"[CLEANUP] 已清理进度文件")

            self._log(f"[DONE] API 分析完成! 共 {len(all_results)} 个片段")
            self._log(f"[OUTPUT] 完整JSON: {filled_json.name}")

            self.root.after(0, lambda: self.api_status.config(
                text=f"<< 完成 ({len(all_results)}段)", foreground='green'
            ))
            self.root.after(0, lambda: self.proofread_status.config(
                text="<< 建议校对", foreground='#e67e22'
            ))
            self.root.after(0, lambda: self.btn_api.config(state=tk.NORMAL))
            self.root.after(0, self._update_preview_info)

        except Exception as e:
            self._log(f"[ERROR] API 分析失败: {e}")
            import traceback
            self._log(traceback.format_exc())
            self._log(f"[INFO] 进度已保存，可重新运行继续处理")
            self.root.after(0, lambda: self.api_status.config(
                text=f"!! 失败: {str(e)[:30]}", foreground='red'
            ))
            self.root.after(0, lambda: self.btn_api.config(state=tk.NORMAL))

    def _update_preview_info(self):
        if self.analyzed_segments:
            total = len(self.analyzed_segments)
            self.preview_info_label.config(
                text=f"可预览 ({total} 帧)",
                foreground='#27ae60'
            )
            self.preview_idx_label.config(text=f"1 / {total}")

    def render_and_compose(self):
        if not self.analyzed_segments:
            messagebox.showwarning("提示", "请先完成 API 分析")
            return
        if not self.work_dir:
            messagebox.showwarning("提示", "缺少工作目录")
            return

        self.btn_render.config(state=tk.DISABLED)
        self.render_status.config(text=">> 执行中...", foreground='orange')

        thread = threading.Thread(target=self._render_thread, daemon=True)
        thread.start()

    def _render_thread(self):
        try:
            from src.video_composer import VideoComposer

            self._log(f"\n{'='*50}")
            self._log(f"[STEP 3/3] 渲染并合成视频 (3:4竖屏)")

            if self.clipped_video_path and self.clipped_video_path.exists():
                clip_mp4 = self.clipped_video_path
                self._log(f"[INFO] 使用已裁剪的视频: {clip_mp4.name}")
            elif self.is_loaded_from_workdir and self.video_path:
                clip_mp4 = self.video_path
                self._log(f"[INFO] 使用工作目录中的视频: {clip_mp4.name}")
            elif self.video_path:
                clip_mp4 = self.work_dir / f"{self.video_path.stem}_clip.mp4"
                
                if not clip_mp4.exists():
                    self._log(f"[INFO] 视频片段不存在，从原视频剪切...")
                    if self.original_video_path_saved and self.original_video_path_saved.exists():
                        clip_mp4 = self.work_dir / f"{self.original_video_path_saved.stem}_clip.mp4"
                        cmd = [
                            "ffmpeg", "-y",
                            "-ss", str(self.trim_start_saved),
                            "-i", str(self.original_video_path_saved),
                            "-to", str(self.trim_end_saved - self.trim_start_saved),
                            "-c:v", "libx264", "-preset", "medium",
                            "-c:a", "aac",
                            str(clip_mp4)
                        ]
                        subprocess.run(cmd, capture_output=True, check=True)
                        self._log(f"[INFO] 视频片段已生成: {clip_mp4.name}")
                    else:
                        raise FileNotFoundError(f"找不到视频文件: {clip_mp4}")
            else:
                raise FileNotFoundError("未找到视频文件，请先导入视频或确认裁剪")
            
            output_name = f"{clip_mp4.stem}_explained.mp4"
            output_path = OUTPUT_DIR / output_name

            self._log("[1/3] 渲染讲解画面...")
            self._log(f"[INFO] 输出尺寸: {OUTPUT_CONFIG['width']}x{OUTPUT_CONFIG['height']}")

            render_cfg = self._get_renderer_config()
            self._log(f"[INFO] 主题: {self.current_theme_id}, "
                     f"日语色={render_cfg['text_color_japanese']}")

            renderer = self._create_renderer(self.work_dir / "frames")
            if self.bg_image_path:
                self._log(f"使用自定义背景: {self.bg_image_path.name}")

            frame_paths, silent_path = renderer.render_all_frames(self.analyzed_segments)
            self._log(f"渲染了 {len(frame_paths)} 帧")

            crop_mode = self.video_crop_mode.get()
            crop_mode_names = {
                "fit": "适应屏幕 (加黑边)",
                "crop_center": "居中裁切",
                "crop_top": "顶部裁切",
                "crop_bottom": "底部裁切"
            }
            self._log(f"[2/3] 合成最终视频...")
            self._log(f"[INFO] 视频裁切模式: {crop_mode_names.get(crop_mode, crop_mode)}")

            composer = VideoComposer()
            composer.compose(
                video_path=str(clip_mp4),
                frames_dir=str(self.work_dir / "frames"),
                silent_frame=str(silent_path),
                segments=self.analyzed_segments,
                output_path=str(output_path),
                vertical_mode=True,
                crop_mode=crop_mode
            )

            self._log(f"[DONE] 全部完成!")
            self._log(f"[OUTPUT] 最终视频: {output_path}")

            os.startfile(str(output_path.parent))

            self.root.after(0, lambda: self.render_status.config(
                text="<< 完成", foreground='green'
            ))
            self.root.after(0, lambda: self.btn_render.config(state=tk.NORMAL))

        except Exception as e:
            self._log(f"[ERROR] 渲染合成失败: {e}")
            import traceback
            self._log(traceback.format_exc())
            self.root.after(0, lambda: self.render_status.config(
                text=f"!! 失败: {str(e)[:30]}", foreground='red'
            ))
            self.root.after(0, lambda: self.btn_render.config(state=tk.NORMAL))

    def open_preview_window(self):
        if not self.analyzed_segments:
            messagebox.showwarning("提示", "请先完成 API 分析 (Step 2)")
            return

        if self.preview_window and self.winfo_exists():
            self.preview_window.lift()
            self.preview_window.focus_force()
            return

        self.current_preview_idx = 0
        self._show_preview_window()

    def _winfo_exists(self):
        try:
            return self.preview_window and self.preview_window.winfo_exists()
        except:
            return False

    def _show_preview_window(self):
        self.preview_window = tk.Toplevel(self.root)
        self.preview_window.title("解析结果预览")
        self.preview_window.geometry("900x700")
        self.preview_window.protocol("WM_DELETE_WINDOW", self._close_preview)

        toolbar = ttk.Frame(self.preview_window)
        toolbar.pack(fill=tk.X, padx=8, pady=4)

        ttk.Button(toolbar, text="<< 上一帧", command=self.preview_prev).pack(side=tk.LEFT, padx=(0, 4))
        self.pv_idx_label = ttk.Label(toolbar, text="1 / 1", width=12)
        self.pv_idx_label.pack(side=tk.LEFT, padx=4)
        ttk.Button(toolbar, text="下一帧 >>", command=self.preview_next).pack(side=tk.LEFT, padx=(4, 0))

        ttk.Separator(toolbar, orient='vertical').pack(side=tk.LEFT, fill=tk.Y, padx=10)

        self.pv_seg_label = ttk.Label(toolbar, text="", font=('Microsoft YaHei', 9))
        self.pv_seg_label.pack(side=tk.LEFT, fill=tk.X, expand=True)

        canvas_frame = ttk.Frame(self.preview_window)
        canvas_frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)

        self.preview_canvas = tk.Canvas(canvas_frame, bg='#1a1a2e', highlightthickness=0)
        self.preview_canvas.pack(fill=tk.BOTH, expand=True)

        detail_frame = ttk.LabelFrame(self.preview_window, text="详细内容", padding=8)
        detail_frame.pack(fill=tk.X, padx=8, pady=(0, 8))

        self.detail_text = scrolledtext.ScrolledText(detail_frame, height=6, wrap=tk.WORD,
                                                      font=('Microsoft YaHei', 9))
        self.detail_text.pack(fill=tk.X)

        self._display_preview_frame()

    def _close_preview(self):
        self.preview_window.destroy()
        self.preview_window = None

    def preview_prev(self):
        if not self.analyzed_segments:
            return
        self.current_preview_idx = max(0, self.current_preview_idx - 1)
        self._display_preview_frame()

    def preview_next(self):
        if not self.analyzed_segments:
            return
        self.current_preview_idx = min(len(self.analyzed_segments) - 1, self.current_preview_idx + 1)
        self._display_preview_frame()

    def _display_preview_frame(self):
        if not self.analyzed_segments or self.current_preview_idx >= len(self.analyzed_segments):
            return

        idx = self.current_preview_idx
        seg = self.analyzed_segments[idx]
        total = len(self.analyzed_segments)

        if hasattr(self, 'pv_idx_label'):
            self.pv_idx_label.config(text=f"{idx + 1} / {total}")
        if hasattr(self, 'preview_idx_label'):
            self.preview_idx_label.config(text=f"{idx + 1} / {total}")
        if hasattr(self, 'pv_seg_label'):
            time_str = f"[{self._format_time(seg.start_time)} ~ {self._format_time(seg.end_time)}]"
            self.pv_seg_label.config(text=time_str)

        self._render_preview_image(seg)
        self._update_detail_text(seg)

    def open_proofread_window(self):
        if not self.analyzed_segments:
            messagebox.showwarning("提示", "请先完成 API 分析 (Step 2)")
            return

        if hasattr(self, '_proofread_window') and self._proofread_window and self._proofread_window.winfo_exists():
            self._proofread_window.lift()
            self._proofread_window.focus_force()
            return

        self._proofread_current_idx = 0
        self._proofread_window = tk.Toplevel(self.root)
        self._proofread_window.title("人工校对修正")
        self._proofread_window.geometry("1000x920")
        self._proofread_window.protocol("WM_DELETE_WINDOW", self._close_proofread)

        main_frame = ttk.Frame(self._proofread_window, padding="10")
        main_frame.pack(fill=tk.BOTH, expand=True)

        top_bar = ttk.Frame(main_frame)
        top_bar.pack(fill=tk.X, pady=(0, 8))

        ttk.Button(top_bar, text="<< 上一个", command=self._proofread_prev).pack(side=tk.LEFT, padx=(0, 4))
        self._pr_idx_label = ttk.Label(top_bar, text="1 / 1", width=12, anchor=tk.CENTER)
        self._pr_idx_label.pack(side=tk.LEFT, padx=4)
        ttk.Button(top_bar, text="下一个 >>", command=self._proofread_next).pack(side=tk.LEFT, padx=(4, 0))

        ttk.Separator(top_bar, orient='vertical').pack(side=tk.LEFT, fill=tk.Y, padx=10)

        self._pr_time_label = ttk.Label(top_bar, text="", font=('Microsoft YaHei', 9))
        self._pr_time_label.pack(side=tk.LEFT, fill=tk.X, expand=True)

        self._pr_composite_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(top_bar, text="竖屏合成预览", variable=self._pr_composite_var,
                        command=self._refresh_proofread_preview).pack(side=tk.RIGHT, padx=(8, 0))

        ttk.Button(top_bar, text="保存全部", command=self._save_proofread_all,
                   style='Action.TButton').pack(side=tk.RIGHT, padx=(8, 0))

        preview_frame = ttk.LabelFrame(main_frame, text="竖屏合成预览 (上视频 + 下讲解)", padding=8)
        preview_frame.pack(fill=tk.X, pady=(0, 8))

        self._pr_canvas = tk.Canvas(preview_frame, bg='#1a1a2e', highlightthickness=0, height=420)
        self._pr_canvas.pack(fill=tk.X, expand=True)

        edit_frame = ttk.LabelFrame(main_frame, text="内容编辑", padding=8)
        edit_frame.pack(fill=tk.BOTH, expand=True)

        time_row = ttk.Frame(edit_frame)
        time_row.pack(fill=tk.X, pady=(0, 6))
        ttk.Label(time_row, text="时间轴:", width=10, font=('Microsoft YaHei', 9, 'bold')).pack(side=tk.LEFT)
        ttk.Label(time_row, text="开始").pack(side=tk.LEFT, padx=(4, 2))
        self._pr_start_var = tk.DoubleVar(value=0.0)
        ttk.Spinbox(time_row, from_=0.0, to=99999.0, increment=0.1,
                    textvariable=self._pr_start_var, width=10).pack(side=tk.LEFT)
        ttk.Label(time_row, text="秒  结束").pack(side=tk.LEFT, padx=(8, 2))
        self._pr_end_var = tk.DoubleVar(value=0.0)
        ttk.Spinbox(time_row, from_=0.0, to=99999.0, increment=0.1,
                    textvariable=self._pr_end_var, width=10).pack(side=tk.LEFT)
        ttk.Label(time_row, text="秒", foreground='#666').pack(side=tk.LEFT, padx=(4, 0))

        row0 = ttk.Frame(edit_frame)
        row0.pack(fill=tk.X, pady=(0, 4))
        ttk.Label(row0, text="日文原文:", width=10, font=('Microsoft YaHei', 9, 'bold')).pack(side=tk.LEFT)
        self._pr_jp_var = tk.StringVar()
        ttk.Entry(row0, textvariable=self._pr_jp_var, state='readonly', font=('Microsoft YaHei', 9)).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(4, 0))

        row1 = ttk.Frame(edit_frame)
        row1.pack(fill=tk.X, pady=(0, 4))
        ttk.Label(row1, text="中文翻译:", width=10, font=('Microsoft YaHei', 9, 'bold')).pack(side=tk.LEFT)
        self._pr_trans_var = tk.StringVar()
        ttk.Entry(row1, textvariable=self._pr_trans_var, font=('Microsoft YaHei', 9)).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(4, 0))

        vocab_frame = ttk.LabelFrame(edit_frame, text="单词解析 (JSON格式)", padding=8)
        vocab_frame.pack(fill=tk.X, pady=(4, 0))
        self._pr_vocab_text = scrolledtext.ScrolledText(vocab_frame, height=4, wrap=tk.WORD, font=('Consolas', 9))
        self._pr_vocab_text.pack(fill=tk.X)
        ttk.Label(vocab_frame, text='格式: [{"word":"单词","kana":"假名","meaning":"意思"}, ...]', foreground='#888', font=('Microsoft YaHei', 8)).pack(anchor=tk.W)

        grammar_frame = ttk.LabelFrame(edit_frame, text="语法讲解 (JSON格式)", padding=8)
        grammar_frame.pack(fill=tk.X, pady=(4, 0))
        self._pr_grammar_text = scrolledtext.ScrolledText(grammar_frame, height=4, wrap=tk.WORD, font=('Consolas', 9))
        self._pr_grammar_text.pack(fill=tk.X)
        ttk.Label(grammar_frame, text='格式: [{"pattern":"语法","explanation":"解释"}, ...]', foreground='#888', font=('Microsoft YaHei', 8)).pack(anchor=tk.W)

        btn_frame = ttk.Frame(edit_frame)
        btn_frame.pack(fill=tk.X, pady=(8, 0))
        ttk.Button(btn_frame, text="应用当前修改", command=self._apply_proofread_current).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(btn_frame, text="重置当前", command=self._reset_proofread_current).pack(side=tk.LEFT, padx=(0, 4))
        self._pr_status_label = ttk.Label(btn_frame, text="", foreground='#27ae60')
        self._pr_status_label.pack(side=tk.LEFT, padx=(8, 0))

        self._load_proofread_segment(0)

    def _close_proofread(self):
        self._proofread_window.destroy()
        self._proofread_window = None

    def _proofread_prev(self):
        if not self.analyzed_segments:
            return
        self._proofread_current_idx = max(0, self._proofread_current_idx - 1)
        self._load_proofread_segment(self._proofread_current_idx)

    def _proofread_next(self):
        if not self.analyzed_segments:
            return
        self._proofread_current_idx = min(len(self.analyzed_segments) - 1, self._proofread_current_idx + 1)
        self._load_proofread_segment(self._proofread_current_idx)

    def _load_proofread_segment(self, idx):
        if not self.analyzed_segments or idx >= len(self.analyzed_segments):
            return

        seg = self.analyzed_segments[idx]
        total = len(self.analyzed_segments)

        self._pr_idx_label.config(text=f"{idx + 1} / {total}")
        self._pr_time_label.config(text=f"[{self._format_time(seg.start_time)} ~ {self._format_time(seg.end_time)}]")

        self._pr_start_var.set(round(seg.start_time, 3))
        self._pr_end_var.set(round(seg.end_time, 3))
        self._pr_jp_var.set(seg.japanese_sentence)
        self._pr_trans_var.set(seg.chinese_translation or "")

        try:
            vocab_json = json.dumps(seg.vocabulary or [], ensure_ascii=False, indent=2)
        except:
            vocab_json = "[]"
        self._pr_vocab_text.delete('1.0', tk.END)
        self._pr_vocab_text.insert('1.0', vocab_json)

        try:
            grammar_json = json.dumps(seg.grammar or [], ensure_ascii=False, indent=2)
        except:
            grammar_json = "[]"
        self._pr_grammar_text.delete('1.0', tk.END)
        self._pr_grammar_text.insert('1.0', grammar_json)

        self._pr_status_label.config(text="")
        self._render_proofread_preview(seg)

    def _refresh_proofread_preview(self):
        if not self.analyzed_segments:
            return
        idx = getattr(self, '_proofread_current_idx', 0)
        if idx < len(self.analyzed_segments):
            self._render_proofread_preview(self.analyzed_segments[idx])

    def _render_proofread_preview(self, segment):
        tmp_dir = TEMP_DIR / "_proofread_preview"
        tmp_dir.mkdir(exist_ok=True)

        total = len(self.analyzed_segments)
        renderer = self._create_renderer(tmp_dir)
        exp_path = renderer.render_frame(
            segment, tmp_dir / "_pr_exp.png", segment_index=(segment.id, total)
        )

        try:
            if self._pr_composite_var.get():
                preview_img = self._build_composite_preview_image(segment, exp_path, tmp_dir)
            else:
                preview_img = Image.open(exp_path)

            canvas_width = self._pr_canvas.winfo_width()
            canvas_height = 420
            if canvas_width < 10:
                canvas_width = 960
            preview_img.thumbnail((canvas_width - 16, canvas_height - 16), Image.LANCZOS)
            self._pr_img_tk = ImageTk.PhotoImage(preview_img)
            self._pr_canvas.delete("all")
            x = (canvas_width - preview_img.width) // 2
            y = (canvas_height - preview_img.height) // 2
            self._pr_canvas.create_image(x, y, anchor=tk.NW, image=self._pr_img_tk)
        except Exception as e:
            self._log(f"[PREVIEW] 校对预览失败: {e}")

    def _build_composite_preview_image(self, segment, exp_path: Path, tmp_dir: Path) -> Image.Image:
        video_stem = self.video_path.stem if self.video_path else None
        video_source = resolve_preview_video_path(
            self.video_path, self.clipped_video_path, self.work_dir, video_stem
        )

        output_width = OUTPUT_CONFIG["width"]
        video_height = int(OUTPUT_CONFIG["height"] * OUTPUT_CONFIG["video_ratio"])

        if video_source:
            frame_path = tmp_dir / "_pr_video.png"
            extracted = extract_video_frame(
                video_source, segment.start_time, frame_path, output_width, video_height
            )
            if extracted:
                return compose_vertical_preview(extracted, exp_path, preview_width=480)

        return Image.open(exp_path)

    def _apply_proofread_current(self):
        idx = self._proofread_current_idx
        if not self.analyzed_segments or idx >= len(self.analyzed_segments):
            return

        seg = self.analyzed_segments[idx]
        start_time = round(float(self._pr_start_var.get()), 3)
        end_time = round(float(self._pr_end_var.get()), 3)
        if end_time <= start_time:
            messagebox.showerror("格式错误", "结束时间必须大于开始时间")
            return
        seg.start_time = start_time
        seg.end_time = end_time
        seg.chinese_translation = self._pr_trans_var.get().strip()

        try:
            vocab_text = self._pr_vocab_text.get('1.0', tk.END).strip()
            if vocab_text:
                seg.vocabulary = json.loads(vocab_text)
            else:
                seg.vocabulary = []
        except json.JSONDecodeError as e:
            messagebox.showerror("格式错误", f"单词 JSON 格式错误:\n{e}")
            return

        try:
            grammar_text = self._pr_grammar_text.get('1.0', tk.END).strip()
            if grammar_text:
                seg.grammar = json.loads(grammar_text)
            else:
                seg.grammar = []
        except json.JSONDecodeError as e:
            messagebox.showerror("格式错误", f"语法 JSON 格式错误:\n{e}")
            return

        self._pr_status_label.config(text="已应用", foreground='#27ae60')
        self._render_proofread_preview(seg)

    def _reset_proofread_current(self):
        self._load_proofread_segment(self._proofread_current_idx)
        self._pr_status_label.config(text="已重置", foreground='#888')

    def _save_proofread_all(self):
        if not self.analyzed_segments:
            return
        if not self.work_dir:
            messagebox.showwarning("提示", "缺少工作目录")
            return

        try:
            filled_json = self.work_dir / "timeline_filled.json"
            data = [seg.to_dict() for seg in self.analyzed_segments]
            with open(filled_json, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)

            self._log(f"[PROOFREAD] 校对结果已保存: {filled_json.name}")
            self.proofread_status.config(text=f"<< 已校对 ({len(self.analyzed_segments)}段)", foreground='green')
            messagebox.showinfo("成功", f"校对结果已保存!\n共 {len(self.analyzed_segments)} 个片段")
        except Exception as e:
            messagebox.showerror("错误", f"保存失败: {e}")

    def _render_preview_image(self, segment):
        tmp_dir = TEMP_DIR / "_preview"
        tmp_dir.mkdir(exist_ok=True)

        renderer = self._create_renderer(tmp_dir)
        total = len(self.analyzed_segments)
        frame_path = renderer.render_frame(
            segment, tmp_dir / "_preview_tmp.png", segment_index=(segment.id, total)
        )

        try:
            img = Image.open(frame_path)
            canvas_width = self.preview_canvas.winfo_width()
            canvas_height = self.preview_canvas.winfo_height()

            if canvas_width < 10 or canvas_height < 10:
                canvas_width, canvas_height = 800, 600

            img.thumbnail((canvas_width - 16, canvas_height - 16), Image.LANCZOS)
            self.preview_img_tk = ImageTk.PhotoImage(img)

            self.preview_canvas.delete("all")
            x = (canvas_width - img.width) // 2
            y = (canvas_height - img.height) // 2
            self.preview_canvas.create_image(x, y, anchor=tk.NW, image=self.preview_img_tk)
        except Exception as e:
            self._log(f"[PREVIEW] 渲染预览图失败: {e}")

    def _update_detail_text(self, segment):
        if not hasattr(self, 'detail_text'):
            return

        self.detail_text.config(state=tk.NORMAL)
        self.detail_text.delete('1.0', tk.END)

        lines = []
        lines.append(f"=== 片段 #{segment.id} ===\n")
        lines.append(f"时间: {self._format_time(segment.start_time)} ~ {self._format_time(segment.end_time)}\n")
        lines.append(f"\n[日文原文]\n{segment.japanese_sentence}\n")
        lines.append(f"\n[中文翻译]\n{segment.chinese_translation or '(无)'}\n")

        if segment.vocabulary:
            lines.append(f"\n[单词] ({len(segment.vocabulary)}个)\n")
            for v in segment.vocabulary:
                lines.append(f"  * {v.get('word', '')} ({v.get('kana', '')})\n")
                lines.append(f"    -> {v.get('meaning', '')}\n")

        if segment.grammar:
            lines.append(f"\n[语法] ({len(segment.grammar)}个)\n")
            for g in segment.grammar:
                lines.append(f"  * {g.get('pattern', '')}\n")
                exp = g.get('explanation', '')
                if exp:
                    lines.append(f"    -> {exp[:100]}{'...' if len(exp) > 100 else ''}\n")

        self.detail_text.insert('1.0', ''.join(lines))
        self.detail_text.config(state=tk.DISABLED)


def main():
    root = tk.Tk()
    app = DramaNihongoGUI(root)
    root.mainloop()


if __name__ == "__main__":
    main()
