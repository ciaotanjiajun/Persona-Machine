#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""插件加载器 - 确保所有插件模块被导入并注册能力"""
import os
import sys
import importlib

def 加载所有插件():
    """加载核心/插件/目录下的所有插件"""
    当前目录 = os.path.dirname(os.path.abspath(__file__))
    插件目录 = os.path.join(当前目录, '核心', '插件')
    
    if not os.path.exists(插件目录):
        print(f"插件目录不存在: {插件目录}")
        return
    
    # 添加项目根目录到 Python 路径
    if 当前目录 not in sys.path:
        sys.path.insert(0, 当前目录)
    
    已加载 = []
    
    # 遍历插件目录
    for 插件名 in os.listdir(插件目录):
        插件路径 = os.path.join(插件目录, 插件名)
        
        # 跳过非目录和 __pycache__
        if not os.path.isdir(插件路径) or 插件名.startswith('__'):
            continue
        
        # 查找主模块（与目录同名的 .py 文件）
        主模块 = os.path.join(插件路径, f'{插件名}.py')
        if os.path.exists(主模块):
            try:
                # 导入插件模块
                模块路径 = f'核心.插件.{插件名}.{插件名}'
                importlib.import_module(模块路径)
                已加载.append(插件名)
                print(f"✓ 已加载插件: {插件名}")
            except Exception as e:
                print(f"✗ 加载插件失败: {插件名} - {e}")
                import traceback
                traceback.print_exc()
    
    print(f"\n共加载 {len(已加载)} 个插件: {', '.join(已加载)}")
    return 已加载

if __name__ == '__main__':
    加载所有插件()
