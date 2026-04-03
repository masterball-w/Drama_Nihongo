# Drama Nihongo - 日剧解说视频自动生成器

基于 AI 的日语视频自动解说生成工具，支持语音识别、翻译、语法分析和视频渲染。

## 功能特性

- **语音识别**: 使用 faster-whisper 进行日语语音识别，支持 GPU 加速
- **AI 翻译**: 通过 LLM API 进行日中翻译和语法分析
- **知识点提取**: 自动提取词汇和语法知识点
- **视频渲染**: 生成解说帧并合成最终视频
- **图形界面**: 提供完整的 GUI 操作界面

## 项目结构

```
drama_nihongo/
├── gui.py                    # GUI 主程序
├── main.py                   # CLI 入口
├── requirements.txt          # Python 依赖
├── secrets.json              # API 配置 (本地，不提交)
├── secrets.example.json      # API 配置模板
├── README.md                 # 项目说明
│
├── src/                      # 核心模块
│   ├── __init__.py
│   ├── config.py             # 配置管理
│   ├── audio_extractor.py    # 音频提取
│   ├── stt_processor.py      # 语音识别
│   ├── llm_analyzer.py       # LLM 分析
│   ├── renderer.py           # 帧渲染
│   ├── video_composer.py     # 视频合成
│   └── utils.py              # 工具函数
│
├── temp/                     # 临时文件目录
└── output/                   # 输出文件目录
```

## 安装

### 1. 克隆仓库

```bash
git clone git@github.com:EECCNNUUw/drama_nihongo.git
cd drama_nihongo
```

### 2. 安装依赖

```bash
pip install -r requirements.txt
```

### 3. 配置 API

```bash
cp secrets.example.json secrets.json
```

编辑 `secrets.json`，填入你的 API Key：

```json
{
    "api_key": "YOUR_API_KEY_HERE",
    "api_url": "https://api.siliconflow.cn/v1/chat/completions",
    "model": "Pro/moonshotai/Kimi-K2.5"
}
```

### 4. 安装 FFmpeg

确保 FFmpeg 已安装并添加到系统 PATH。

## 使用方法

### GUI 模式

```bash
python gui.py
```

#### 操作步骤

1. **导入视频**: 点击"导入视频"选择日语视频文件
2. **剪切片段**: 拖动滑块选择需要处理的视频片段
3. **语音识别**: 点击"Step 1: Whisper 识别"进行日语语音识别
4. **AI 分析**: 点击"Step 2: API 处理"进行翻译和语法分析
5. **渲染视频**: 点击"Step 3: 渲染帧"生成解说帧
6. **合成输出**: 点击"Step 4: 合成视频"生成最终视频

### 继续已有项目

点击"选择工作目录"可以加载之前的工作进度：
- 自动识别已有的视频片段
- 自动加载 `timeline.json` (语音识别结果)
- 自动加载 `timeline_filled.json` (AI 分析结果)

### 自定义背景

在 GUI 中点击"导入背景图"可以替换解说部分的背景图片。

## 配置说明

### secrets.json

| 字段 | 说明 |
|------|------|
| `api_key` | LLM API 密钥 |
| `api_url` | API 端点 URL |
| `model` | 使用的模型名称 |

### 提示词自定义

在 GUI 中点击"编辑提示词"可以自定义 AI 分析的提示词，支持保存和恢复默认。

## 输出文件

处理过程中会生成以下文件：

| 文件 | 说明 |
|------|------|
| `*_clip.mp4` | 剪切后的视频片段 |
| `timeline.json` | 语音识别时间轴 |
| `timeline_filled.json` | 完整分析结果 |
| `frames/` | 渲染的解说帧图片 |
| `*_explained.mp4` | 最终合成视频 |

## 依赖

- Python 3.8+
- faster-whisper (语音识别)
- Pillow (图像处理)
- MoviePy (视频处理)
- requests (API 调用)
- tkinter (GUI)

## GPU 支持

项目支持 CUDA GPU 加速，需要安装相应的 CUDA 库：

```bash
pip install nvidia-cublas-cu12 nvidia-cudnn-cu12
```

## 许可证

MIT License
