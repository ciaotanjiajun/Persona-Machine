#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""控制台进程的插件引导器 —— 只为 /api/plugin-ui 填能力表，不是第二套插件加载器。

本体主进程（launcher.py）走 plugin_loader.py 的进程隔离 supervisor，从不 import 本模块；
控制台 HTTP 服务（console/server/service.py）是另一个进程，只为在网页上展示插件的
ui_schema 而在这里直接 import 插件模块填 capability 表（不跑消息钩子、不拉服务线程）。
两边进程独立、状态不共享，故不违反「本体主进程不 import 任何 core.plugin.*」的定案。
"""
import importlib
import os
import sys

def 加载所有插件():
    """加载核心/plugin/目录下的所有插件"""
    当前目录 = os.path.dirname(os.path.abspath(__file__))
    插件目录 = os.path.join(os.path.dirname(当前目录), 'plugin')
    
    if not os.path.exists(插件目录):
        print(f"插件目录不存在: {插件目录}")
        return
    
    # 添加项目根目录到 Python 路径（核心/ 的父目录，让 `core.plugin.X.Y` 能被 import）
    # 别把 核心/框架/ 加进来——那会让裸名 `import 能力` 和包路径 `核心.框架.能力`
    # 变成两个不同模块实例，注册表分裂（2026-12-14 踩过的坑）
    src根 = os.path.dirname(os.path.dirname(当前目录))  # 机器/源码/
    if src根 not in sys.path:
        sys.path.insert(0, src根)
    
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
                模块路径 = f'core.plugin.{插件名}.{插件名}'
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
