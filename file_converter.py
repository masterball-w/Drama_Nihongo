#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
文件内容转换脚本
功能：
1. 扫描目录及其子目录中的 .py, .cpp, .h, .md 文件
2. 将这些文件转换为 .txt 格式（保留原始内容）
3. 支持将转换后的 .txt 文件恢复为原始格式
"""

import os
import sys
from pathlib import Path
from typing import List, Tuple, Dict

# 支持的文件类型
SUPPORTED_EXTENSIONS = {'.py', '.cpp', '.h', '.md'}

def scan_files(directory: Path, extensions: set = None) -> List[Path]:
    """扫描目录及其子目录中的指定类型文件"""
    if extensions is None:
        extensions = SUPPORTED_EXTENSIONS
    
    files = []
    try:
        for root, dirs, filenames in os.walk(directory):
            for filename in filenames:
                filepath = Path(root) / filename
                if filepath.suffix.lower() in extensions:
                    files.append(filepath)
    except PermissionError as e:
        print(f"[错误] 权限问题，无法访问目录: {directory}")
        print(f"       详细信息: {e}")
    except Exception as e:
        print(f"[错误] 扫描目录时出错: {e}")
    
    return files

def convert_to_txt(filepath: Path) -> Tuple[bool, str]:
    """将文件转换为 .txt 格式"""
    try:
        # 读取原始文件内容
        with open(filepath, 'r', encoding='utf-8') as f:
            content = f.read()
        
        # 创建新的文件名
        new_filename = f"{filepath.name}.txt"
        new_filepath = filepath.parent / new_filename
        
        # 写入新文件
        with open(new_filepath, 'w', encoding='utf-8') as f:
            f.write(content)
        
        return True, str(new_filepath)
    
    except PermissionError:
        return False, f"权限不足，无法读取文件: {filepath}"
    except UnicodeDecodeError:
        return False, f"文件编码不是 UTF-8: {filepath}"
    except Exception as e:
        return False, f"转换失败: {str(e)}"

def restore_from_txt(filepath: Path) -> Tuple[bool, str]:
    """从 .txt 文件恢复为原始格式"""
    try:
        # 检查文件名是否符合格式
        filename = filepath.name
        if not filename.endswith('.txt'):
            return False, "文件不是 .txt 格式"
        
        # 移除 .txt 后缀
        original_filename = filename[:-4]  # 移除最后4个字符 ".txt"
        
        if not original_filename:
            return False, "文件名无效"
        
        # 检查原始扩展名是否支持
        original_ext = Path(original_filename).suffix.lower()
        if original_ext not in SUPPORTED_EXTENSIONS:
            return False, f"不支持的文件类型: {original_ext}"
        
        # 读取 .txt 文件内容
        with open(filepath, 'r', encoding='utf-8') as f:
            content = f.read()
        
        # 创建恢复后的文件
        restored_filepath = filepath.parent / original_filename
        
        # 写入恢复后的文件
        with open(restored_filepath, 'w', encoding='utf-8') as f:
            f.write(content)
        
        return True, str(restored_filepath)
    
    except PermissionError:
        return False, f"权限不足，无法读取文件: {filepath}"
    except UnicodeDecodeError:
        return False, f"文件编码不是 UTF-8: {filepath}"
    except Exception as e:
        return False, f"恢复失败: {str(e)}"

def process_directory(directory: Path, mode: str = 'convert') -> Dict:
    """处理目录中的所有文件"""
    results = {
        'success': [],
        'failed': [],
        'total': 0
    }
    
    if mode == 'convert':
        # 扫描并转换文件
        files = scan_files(directory)
        results['total'] = len(files)
        
        print(f"\n{'='*60}")
        print(f"开始转换文件...")
        print(f"找到 {len(files)} 个文件需要处理")
        print(f"{'='*60}\n")
        
        for filepath in files:
            print(f"处理: {filepath}")
            success, result = convert_to_txt(filepath)
            
            if success:
                results['success'].append({
                    'original': str(filepath),
                    'new': result
                })
                print(f"  -> 成功: {result}")
            else:
                results['failed'].append({
                    'file': str(filepath),
                    'error': result
                })
                print(f"  -> 失败: {result}")
    
    elif mode == 'restore':
        # 扫描并恢复 .txt 文件
        txt_files = scan_files(directory, {'.txt'})
        results['total'] = len(txt_files)
        
        print(f"\n{'='*60}")
        print(f"开始恢复文件...")
        print(f"找到 {len(txt_files)} 个 .txt 文件需要处理")
        print(f"{'='*60}\n")
        
        for filepath in txt_files:
            print(f"处理: {filepath}")
            success, result = restore_from_txt(filepath)
            
            if success:
                results['success'].append({
                    'original': str(filepath),
                    'restored': result
                })
                print(f"  -> 成功: {result}")
            else:
                results['failed'].append({
                    'file': str(filepath),
                    'error': result
                })
                print(f"  -> 失败: {result}")
    
    return results

def print_summary(results: Dict, mode: str):
    """打印处理结果摘要"""
    print(f"\n{'='*60}")
    print(f"处理完成！")
    print(f"{'='*60}")
    print(f"总文件数: {results['total']}")
    print(f"成功: {len(results['success'])}")
    print(f"失败: {len(results['failed'])}")
    
    if results['success']:
        print(f"\n成功处理的文件:")
        for item in results['success']:
            if mode == 'convert':
                print(f"  {item['original']} -> {item['new']}")
            else:
                print(f"  {item['original']} -> {item['restored']}")
    
    if results['failed']:
        print(f"\n失败的文件:")
        for item in results['failed']:
            print(f"  {item['file']}: {item['error']}")
    
    print(f"{'='*60}\n")

def main():
    """主函数"""
    import argparse
    
    parser = argparse.ArgumentParser(
        description='文件内容转换脚本 - 将 .py/.cpp/.h/.md 文件转换为 .txt 格式，或恢复原始格式',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  # 转换当前目录及子目录中的所有支持文件为 .txt
  python file_converter.py

  # 转换指定目录
  python file_converter.py --dir /path/to/directory

  # 恢复 .txt 文件为原始格式
  python file_converter.py --restore

  # 恢复指定目录的 .txt 文件
  python file_converter.py --restore --dir /path/to/directory
        """
    )
    
    parser.add_argument(
        '--dir', '-d',
        type=str,
        default='.',
        help='要处理的目录路径（默认：当前目录）'
    )
    
    parser.add_argument(
        '--restore', '-r',
        action='store_true',
        help='恢复模式：将 .txt 文件恢复为原始格式'
    )
    
    args = parser.parse_args()
    
    # 检查目录是否存在
    target_dir = Path(args.dir).resolve()
    if not target_dir.exists():
        print(f"[错误] 目录不存在: {target_dir}")
        sys.exit(1)
    
    if not target_dir.is_dir():
        print(f"[错误] 路径不是目录: {target_dir}")
        sys.exit(1)
    
    # 确定处理模式
    mode = 'restore' if args.restore else 'convert'
    
    print(f"目标目录: {target_dir}")
    print(f"处理模式: {'恢复文件' if mode == 'restore' else '转换为 TXT'}")
    
    # 处理目录
    results = process_directory(target_dir, mode)
    
    # 打印摘要
    print_summary(results, mode)
    
    # 根据结果设置退出码
    if results['failed']:
        sys.exit(1)
    else:
        sys.exit(0)

if __name__ == '__main__':
    main()
