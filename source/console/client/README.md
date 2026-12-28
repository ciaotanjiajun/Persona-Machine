# 机器人控制台 · 客户端（Flutter Web）

> 这是 **机器人控制台（:8100）** 的界面工程，Material 3（MD3）。
> 它和 `Bridge/source/console/client/`（连接控制台 :8000）是两个独立工程、需求相同——
> 页面结构、组件样式、交互行为两边保持一致，改一边记得同步另一边。

## 怎么跑

```bash
flutter pub get --offline
flutter test
flutter analyze
flutter build web --release --no-pub     # 产物在 build/web/
```

产物由 `../server/service.py` 直接读盘托管——**build 完刷新页面即生效，不用重启服务**。
服务端只在改了 `.py` 时才要重启。

## 结构

```
lib/
├── main.dart         骨架：侧栏导航 + 页面切换 + TopBar
├── theme.dart        MD3 主题配方（buildTheme / seedSchemes / kBrandSeed / MotionTier）
├── widgets.dart      共享组件：Card 卡片、Chip 状态、ChoiceChip 筛选、Seg 分段按钮、KvGrid 等
└── pages/
    ├── dashboard.dart          运行概览
    ├── chat_history.dart       对话记录
    ├── persona_settings.dart   人格设定
    ├── model_config.dart       模型配置
    ├── machine_params.dart     机器参数
    ├── platform_accounts.dart  平台账号
    ├── plugin_extensions.dart  插件扩展
    ├── panel_settings.dart     面板设置
    └── runtime_log.dart        运行日志
```

## 官方库优先约定

本轮 UI 重构的原则：**Flutter SDK · Material 3 官方组件有现成能力且能通过主题定制的一律用官方组件**；
官方确实没有等价能力才保留自绘，并在 `widgets.dart` 内写明原因。不引入新的第三方 UI 库。

| 替换项 | 官方组件 | 主题入口 |
| --- | --- | --- |
| `BigNumberCard`、`CardBox` | `Card` | `cardTheme` |
| `StatusPill`、事件类别、顶栏访问标识与人格标签、`StateChip` | `Chip` | `chipTheme` + 实例 `visualDensity` / `materialTapTargetSize` |
| `Choice`、`FilterRow` | `ChoiceChip` + 横向 `SingleChildScrollView` | `chipTheme` |
| `Seg<T>` | `SegmentedButton<T>` | `segmentedButtonTheme` |
| `ListRow`、`_master` 插件列表行 | `ListTile` | `listTileTheme` |
| `EventRow` 行间分隔 | `Divider` | `dividerTheme` |

`Seg<T>` 包装层拦掉官方 `SegmentedButton` 点已选项时回传的空集合，避免各调用方 `v.first` 抛异常。

### 保留的自绘例外

- **`KvGrid`**：固定两列、等宽、按对换行、标签定宽值截断的键值网格。
  Material 3 没有等价组件（`Table` / `GridView` 会按内容或纵横比撑高，`DataTable` 面向表格语义且带页眉排序），
  因此保留自定义 `Row` / `Column` 布局，内部文字与 `Tooltip` 一律用官方组件。

### 依赖与配色

- 用 Flutter 官方 `ColorScheme.fromSeed(seedColor: effectiveSeed, brightness: ..., dynamicSchemeVariant: DynamicSchemeVariant.tonalSpot)`
  生成 light / dark 配色；莫奈关闭时回退品牌种子 `#8B5CF6`（`kBrandSeed`）。
- 已删除 `flex_seed_scheme`、`material_ui` 与 `cupertino_icons` 直接依赖。
  保留 `dynamic_color`：Flutter 官方没有系统莫奈取色等价 API。

## 其它约定

- **两控制台同步**：`widgets.dart`、`theme.dart` 与连接控制台那份逐字同步（仅注释与 `PersonaBar` 差异）；页面改动两边一起改。
- 标识符只收 ASCII；注释与界面文案用中文。
- favicon / 侧栏 logo 用 `web/logo.svg` 导出（favicon.png + assets/logo.png）。
