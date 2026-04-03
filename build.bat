@echo off
chcp 65001 >nul
echo ========================================
echo   日剧解说生成器 - 打包脚本
echo ========================================
echo.

set INSTALL_DIR=install
set DIST_DIR=dist
set BUILD_DIR=build

if not exist %INSTALL_DIR% mkdir %INSTALL_DIR%

echo [1/4] 清理旧的构建文件...
if exist %BUILD_DIR% rmdir /s /q %BUILD_DIR%
if exist %DIST_DIR% rmdir /s /q %DIST_DIR%

echo [2/4] 开始 PyInstaller 打包...
pyinstaller drama_nihongo.spec --clean

if not exist %DIST_DIR%\DramaNihongo.exe (
    echo [ERROR] 打包失败，未找到 exe 文件
    pause
    exit /b 1
)

echo [3/4] 复制必要文件到发布目录...
set RELEASE_DIR=%INSTALL_DIR%\DramaNihongo
if exist %RELEASE_DIR% rmdir /s /q %RELEASE_DIR%
mkdir %RELEASE_DIR%

copy %DIST_DIR%\DramaNihongo.exe %RELEASE_DIR%\
copy requirements.txt %RELEASE_DIR%\
copy README.md %RELEASE_DIR%\
copy secrets.example.json %RELEASE_DIR%\

if not exist %RELEASE_DIR%\src mkdir %RELEASE_DIR%\src
xcopy src %RELEASE_DIR%\src /e /y

echo [4/4] 创建安装包...
echo.
echo 打包完成！
echo 输出目录: %RELEASE_DIR%
echo.
echo 如需创建安装程序，请运行 Inno Setup 编译 install_script.iss
echo.

pause
