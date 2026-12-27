# 机器人控制台 · 客户端（Flutter Web）

> 这是**机器人控制台（:8100）**的界面工程，Material 3（M3E 重写版）。
> 它和 `连接/面板/client/`（连接控制台 :8000）是两个独立工程、需求相同——
> 页面结构、组件样式、交互行为两边保持一致，改一边记得同步另一边。

## 怎么跑

```bash
flutter build web --no-pub     # 产物在 build/web/
```

产物由 `../server/service.py` 直接读盘托管——**build 完刷新页面即生效，不用重启服务**。
服务端只在改了 `.py` 时才要重启（`systemctl --user restart persona-machine-web`）。

## 结构

```
lib/
├── main.dart        骨架：侧栏导航 + 页面切换
├── 主题.dart        M3E / MD3 两档主题（buildTheme）
├── 件.dart          共享组件：Seg 分段按钮、FilterRow 等
└── pages/
    ├── 仪表.dart        运行概览
    ├── 对话记录.dart
    ├── 人格设定.dart
    ├── 模型配置.dart
    ├── 机器参数.dart
    ├── 平台账号.dart
    ├── 插件扩展.dart
    ├── 面板设置.dart
    └── 运行日志.dart    平台/source/条数筛选（Seg 分段按钮）
```

## 约定

- **两控制台同步**：`件.dart`、`主题.dart` 与连接控制台那份逐字同步（仅注释差异）；
  页面改动两边一起改。
- Seg 分段按钮的段宽是钉死的（自绘胶囊，`SizedBox` 定宽），不跟选中项走——
  别换成原生 `SegmentedButton`，它的 intrinsic 量宽会让字出格、换选中宽度跳。
- 标识符只收 ASCII；注释与界面文案用中文。
- favicon / 侧栏 logo 用 `静态/logo.svg` 导出（web/logo.svg + favicon.png + assets/logo.png）。
