@echo off
chcp 65001 >nul
echo ========================================
echo   日剧解说生成器 - 完整打包脚本
echo ========================================
echo.

set INSTALL_DIR=install
set DIST_DIR=dist
set BUILD_DIR=build

echo [1/5] 检查环境...
where pyinstaller >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] 未找到 PyInstaller，正在安装...
    pip install pyinstaller
)

echo [2/5] 清理旧的构建文件...
if exist %BUILD_DIR% rmdir /s /q %BUILD_DIR%
if exist %DIST_DIR% rmdir /s /q %DIST_DIR%

echo [3/5] 开始 PyInstaller 打包（这可能需要几分钟）...
pyinstaller drama_nihongo.spec --clean

if not exist %DIST_DIR%\DramaNihongo.exe (
    echo [ERROR] 打包失败，未找到 exe 文件
    pause
    exit /b 1
)

echo [4/5] 创建发布包...
set RELEASE_DIR=%INSTALL_DIR%\DramaNihongo_Portable
if exist %RELEASE_DIR% rmdir /s /q %RELEASE_DIR%
mkdir %RELEASE_DIR%

copy %DIST_DIR%\DramaNihongo.exe %RELEASE_DIR%\
copy README.md %RELEASE_DIR%\
copy secrets.example.json %RELEASE_DIR%\

echo [5/5] 创建使用说明...
(
echo ========================================
echo   日剧解说生成器 - 使用说明
echo ========================================
echo.
echo 【运行方法】
echo 双击 DramaNihongo.exe 启动程序
echo.
echo 【首次使用】
echo 1. 确保已安装 FFmpeg 并添加到系统 PATH
echo 2. 如需 GPU 加速，请安装 CUDA
echo 3. 复制 secrets.example.json 为 secrets.json
echo 4. 在 secrets.json 中填入你的 API Key
echo.
echo 【功能说明】
echo - 导入视频文件
echo - 选择时间范围并裁剪
echo - Whisper 日语识别
echo - API 知识点分析
echo - 渲染合成竖屏视频
echo.
echo 【输出格式】
echo 1080x1440 (3:4 竖屏)
echo 上半部分: 原视频
echo 下半部分: 教学内容
echo.
echo ========================================
) > %RELEASE_DIR%\使用说明.txt

echo.
echo ========================================
echo   打包完成！
echo ========================================
echo.
echo 输出目录: %RELEASE_DIR%
echo.
echo 包含文件:
echo   - DramaNihongo.exe  (主程序)
echo   - README.md         (项目说明)
echo   - secrets.example.json (API配置示例)
echo   - 使用说明.txt      (使用指南)
echo.
echo 【分发方法】
echo 将 DramaNihongo_Portable 文件夹打包成 zip 即可分发
echo.
echo 【注意事项】
echo - 用户需要自行安装 FFmpeg
echo - 用户需要配置 API Key
echo.

pause
