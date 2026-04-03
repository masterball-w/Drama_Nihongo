# 安装说明

## 系统要求

- Windows 10/11 64位
- FFmpeg (必须)
- CUDA (可选，用于GPU加速)

## 安装步骤

### 方法一：使用便携版 (推荐)

1. 解压 `DramaNihongo_Portable.zip`
2. 复制 `secrets.example.json` 为 `secrets.json`
3. 在 `secrets.json` 中填入你的 API Key
4. 双击 `DramaNihongo.exe` 运行

### 方法二：使用安装程序

1. 运行 `DramaNihongo_Setup_v1.0.0.exe`
2. 按照向导完成安装
3. 在安装目录中配置 `secrets.json`
4. 从开始菜单或桌面快捷方式启动

## FFmpeg 安装

本程序依赖 FFmpeg 进行视频处理：

1. 下载 FFmpeg: https://ffmpeg.org/download.html
2. 解压到任意目录 (如 `D:\ffmpeg`)
3. 将 `bin` 目录添加到系统 PATH:
   - 右键"此电脑" -> 属性 -> 高级系统设置
   - 环境变量 -> 系统变量 -> Path -> 新建
   - 添加 FFmpeg 的 bin 目录路径 (如 `D:\ffmpeg\bin`)

## API 配置

在 `secrets.json` 中配置：

```json
{
    "api_url": "https://api.siliconflow.cn/v1/chat/completions",
    "api_key": "你的API密钥",
    "model": "Qwen/Qwen2.5-72B-Instruct"
}
```

## GPU 加速 (可选)

如需使用 GPU 加速 Whisper 识别：

1. 安装 CUDA Toolkit 12.x
2. 安装 cuDNN
3. 程序会自动检测并使用 GPU

## 输出格式

- 分辨率: 1080x1440 (3:4 竖屏)
- 上半部分: 原视频 (1080x720)
- 下半部分: 教学内容 (1080x720)

## 常见问题

### Q: 提示找不到 FFmpeg
A: 确保 FFmpeg 已安装并添加到系统 PATH

### Q: API 调用失败
A: 检查 `secrets.json` 中的 API 配置是否正确

### Q: GPU 未被使用
A: 确保已安装 CUDA 和 cuDNN，且显卡支持

## 技术支持

GitHub: https://github.com/EECCNNUUw/drama_nihongo
