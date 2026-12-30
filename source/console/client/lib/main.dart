/// 机器人控制台（Persona-Machine 控制台）| Flutter 客户端入口
///
/// 老控制台（index.html）的接班人。职责一样：管机器人的人格、插件、模型、参数。
/// 服务端（服务端/服务.py）一个字没改，还是那一套 /api/*。
///
/// 外观：MD3（Material You）谷歌风格（见 主题.dart）—— 与连接控制台(:8000)完全一致。
library;

import 'dart:async';

import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'api.dart';
import 'widgets.dart';
import 'theme.dart';
import 'nav.dart';
export 'nav.dart';  // SideNavHeader / NavGroup 等对外仍从 main.dart 可见
import 'pages/persona.dart';
import 'pages/dashboard.dart';
import 'pages/chat_history.dart';
import 'pages/plugins.dart';
import 'pages/model_config.dart';
import 'pages/machine_params.dart';
import 'pages/panel_settings.dart';
import 'pages/runtime_log.dart';
import 'pages/accounts.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  ConsoleApi.loadToken();
  final prefs = await SharedPreferences.getInstance();
  runApp(ConsoleApp(prefs: prefs));
}

/// 正文与顶栏共用的居中限宽：宽屏两侧留适度边距，不铺满也不散；
/// 顶栏内容同宽居中，让「本机」标识与页头标题钉在同一条竖线上。
const kContentMaxWidth = 1440.0;

/// 外观状态：莫奈取色 + 动效档。与 :8000 同一套逻辑。
class Look extends ChangeNotifier {
  Look(this._prefs) {
    monetOn = _prefs.getBool('莫奈开') ?? true;
    manualSeed = _prefs.getString('莫奈种子') ?? '';
    motion = MotionTier.values[_prefs.getInt('动效档') ?? 0];
  }

  final SharedPreferences _prefs;

  bool monetOn = true;
  String manualSeed = '';
  String wallSeed = '';
  String wallSeedLight = '';
  String wallSeedDark = '';
  MotionTier motion = MotionTier.standard;

  Color? effectiveSeed(bool dark) {
    if (!monetOn) return null;
    if (manualSeed.isNotEmpty) {
      final v = int.tryParse(manualSeed.replaceFirst('#', ''), radix: 16);
      if (v != null) return Color(0xFF000000 | v);
    }
    final raw = dark
        ? (wallSeedDark.isNotEmpty ? wallSeedDark : wallSeed)
        : (wallSeedLight.isNotEmpty ? wallSeedLight : wallSeed);
    if (raw.isEmpty) return null;
    final v = int.tryParse(raw.replaceFirst('#', ''), radix: 16);
    return v == null ? null : Color(0xFF000000 | v);
  }

  String get stateText {
    if (!monetOn) return '关闭 · 默认紫';
    if (manualSeed.isNotEmpty) return '自定义 · ${manualSeed.toUpperCase()}';
    if (wallSeed.isNotEmpty) return '跟随壁纸';
    return '跟随壁纸 · 未取到';
  }

  Future<void> setMonet(bool v) async {
    monetOn = v;
    await _prefs.setBool('莫奈开', v);
    notifyListeners();
  }

  Future<void> setSeed(String hex) async {
    final raw = hex.trim().replaceFirst('#', '');
    manualSeed = raw.isEmpty ? '' : raw.toUpperCase();
    if (manualSeed.isNotEmpty) monetOn = true;
    await _prefs.setString('莫奈种子', manualSeed);
    await _prefs.setBool('莫奈开', monetOn);
    notifyListeners();
  }

  Future<void> resetSeed() async {
    manualSeed = '';
    monetOn = true;
    await _prefs.setString('莫奈种子', '');
    await _prefs.setBool('莫奈开', true);
    notifyListeners();
  }

  Future<void> setMotion(MotionTier v) async {
    motion = v;
    await _prefs.setInt('动效档', v.index);
    notifyListeners();
  }

  void receiveWall(Map<String, dynamic> d) {
    wallSeed = (d['种子'] ?? '').toString();
    wallSeedLight = (d['种子浅'] ?? wallSeed).toString();
    wallSeedDark = (d['种子深'] ?? wallSeed).toString();
    notifyListeners();
  }
}

class ConsoleApp extends StatefulWidget {
  const ConsoleApp({super.key, required this.prefs});
  final SharedPreferences prefs;

  @override
  State<ConsoleApp> createState() => _ConsoleAppState();
}

class _ConsoleAppState extends State<ConsoleApp> {
  late final Look look = Look(widget.prefs);

  @override
  void initState() {
    super.initState();
    look.addListener(_refresh);
    _pullWall();
  }

  Future<void> _pullWall() async {
    final d = await ConsoleApi.monet();
    if (mounted && d['ok'] == true) look.receiveWall(d);
  }

  void _refresh() => setState(() {});

  @override
  void dispose() {
    look.removeListener(_refresh);
    look.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final dark =
        WidgetsBinding.instance.platformDispatcher.platformBrightness == Brightness.dark;
    return MaterialApp(
      title: '机器人控制台',
      debugShowCheckedModeBanner: false,
      theme: buildTheme(
        brightness: Brightness.light,
        seed: look.effectiveSeed(false),
        motion: look.motion,
      ),
      darkTheme: buildTheme(
        brightness: Brightness.dark,
        seed: look.effectiveSeed(true),
        motion: look.motion,
      ),
      themeMode: dark ? ThemeMode.dark : ThemeMode.system,
      scrollBehavior: const _ConsoleScrollBehavior(),
      builder: (context, child) => MediaQuery(
        data: MediaQuery.of(context).copyWith(
          textScaler: const TextScaler.linear(1.12),
        ),
        child: child!,
      ),
      home: Shell(look: look),
    );
  }
}

class _ConsoleScrollBehavior extends ScrollBehavior {
  const _ConsoleScrollBehavior();
  @override
  Widget buildScrollbar(BuildContext context, Widget child, ScrollableDetails details) =>
      Scrollbar(controller: details.controller, child: child);
  @override
  Widget buildOverscrollIndicator(BuildContext context, Widget child, ScrollableDetails details) =>
      child;
}

/// 分组导航（参考 AstrBot WebUI）：同类收进一个分组，「数据与日志」用顶部标签合并，
/// 外观/面板设置固定在左下角「系统设置」区，不再 9 个一级菜单一长条平铺。
List<NavGroup> _groups(Look look) => [
      NavGroup('总览', Icons.dashboard_outlined, [
        NavItem('运行概览', Icons.dashboard_outlined, () => OverviewPage(look: look)),
        NavItem('平台账号', Icons.hub_outlined, () => PlatformPage(look: look)),
      ]),
      NavGroup('配置', Icons.tune_outlined, [
        NavItem('人格设定', Icons.face_outlined, () => PersonaPage(look: look)),
        NavItem('模型配置', Icons.psychology_outlined, () => ModelPage(look: look)),
        NavItem('机器参数', Icons.tune_outlined, () => ParamsPage(look: look)),
      ]),
      NavGroup('数据与日志', Icons.description_outlined, [
        NavItem('数据与日志', Icons.forum_outlined, () => TabbedPage(tabs: [
              NavItem('对话记录', Icons.forum_outlined, () => ChatPage(look: look)),
              NavItem('运行日志', Icons.description_outlined, () => LogsPage(look: look)),
            ])),
      ]),
      NavGroup('扩展', Icons.extension_outlined, [
        NavItem('插件扩展', Icons.extension_outlined, () => PluginsPage(look: look)),
      ]),
    ];

List<NavItem> _systemItems(Look look) => [
      NavItem('面板设置', Icons.settings_outlined, () => SettingsPage(look: look)),
    ];

/// 展平所有可导航项，与分组键 "组.项" / "sys.项" 一一对应。
Map<String, NavItem> _flat(Look look) {
  final m = <String, NavItem>{};
  final gs = _groups(look);
  for (var g = 0; g < gs.length; g++) {
    for (var i = 0; i < gs[g].items.length; i++) {
      m['$g.$i'] = gs[g].items[i];
    }
  }
  final sys = _systemItems(look);
  for (var i = 0; i < sys.length; i++) {
    m['sys.$i'] = sys[i];
  }
  return m;
}

class Shell extends StatefulWidget {
  const Shell({super.key, required this.look});
  final Look look;

  @override
  State<Shell> createState() => _ShellState();
}

class _ShellState extends State<Shell> {
  /// 默认打开「总览 / 运行概览」。
  String _key = '0.0';

  /// 页面 widget 缓存：按组键建实例（IndexedStack 保活），没点开的页不 initState、不发请求。
  late final Map<String, Widget> _alive;
  late final Map<String, NavItem> _flatItems;

  @override
  void initState() {
    super.initState();
    _flatItems = _flat(widget.look);
    _alive = {_key: _flatItems[_key]!.build()};
  }

  void _go(String key) {
    final item = _flatItems[key];
    if (item == null) return;
    _alive.putIfAbsent(key, item.build);
    if (key != _key) setState(() => _key = key);
  }

  /// Compact 底栏常驻的 5 个高频入口，其余进「更多」分组弹层。
  static const _barKeys = ['0.0', '0.1', '1.0', '1.2', '2.0'];

  @override
  Widget build(BuildContext context) {
    // MD3 Window Size Classes（自适应导航）：
    //   Compact(<600) 手机 → 底部 NavigationBar；Medium(600–1100) 平板 → NavigationRail；
    //   Expanded(>=1100) 桌面/Web 宽屏 → 常驻分组侧栏。
    final w = MediaQuery.sizeOf(context).width;
    final bool compact = w < 600;
    final bool medium = w < 1100;
    final groups = _groups(widget.look);
    final sys = _systemItems(widget.look);
    return Scaffold(
      bottomNavigationBar: compact
          ? NavigationBar(
              selectedIndex: _barKeys.indexOf(_key),
              onDestinationSelected: (v) async {
                if (v >= _barKeys.length) {
                  final pick = await moreGroups(context, groups);
                  if (pick != null) _go(pick);
                } else {
                  _go(_barKeys[v]);
                }
              },
              destinations: [
                for (final k in _barKeys)
                  NavigationDestination(
                      icon: Icon(_flatItems[k]!.icon), label: _flatItems[k]!.label),
                NavigationDestination(
                  icon: const Icon(Icons.more_horiz_outlined),
                  label: '更多',
                  selectedIcon: const Icon(Icons.more_horiz),
                ),
              ],
            )
          : null,
      body: Row(
        children: [
          if (!medium)
            GroupedSideNav(
              title: '机器人控制台',
              groups: groups,
              systemItems: sys,
              selected: _key,
              onSelect: _go,
              onLook: () => _openLook(context),
            )
          else if (medium)
            GroupedNavRail(
              groups: groups,
              systemItems: sys,
              selected: _key,
              onSelect: _go,
              onLook: () => _openLook(context),
            ),
          Expanded(
            child: Column(
              children: [
                TopBar(look: widget.look, title: _flatItems[_key]?.label ?? ''),
                Expanded(
                  // 正文居中限宽 1440：窄窗口照常铺满，宽屏两侧留适度边距；顶栏同宽居中对齐。
                  // 不要包 AnimatedSwitcher/KeyedSubtree：切页换 key 会把整棵 IndexedStack
                  // 重建，保活和懒加载都白做，还会每切一次重发一轮请求。
                  child: Align(
                    alignment: Alignment.topCenter,
                    child: ConstrainedBox(
                      constraints: const BoxConstraints(maxWidth: kContentMaxWidth),
                      child: IndexedStack(
                        index: _alive.keys.toList().indexOf(_key),
                        children: [for (final w in _alive.values) w],
                      ),
                    ),
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  Future<void> _openLook(BuildContext context) async {
    await showDialog<void>(
      context: context,
      builder: (context) => LookDialog(look: widget.look),
    );
    setState(() {});
  }
}

/// 顶栏：访问标识 + 当前页（面包屑）+ 当前人格。
class TopBar extends StatefulWidget {
  const TopBar({super.key, required this.look, this.title = ''});
  final Look look;
  final String title;

  @override
  State<TopBar> createState() => _TopBarState();
}

class _TopBarState extends State<TopBar> {
  String _visit = '本机';
  String _persona = '';
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    _pull();
    _timer = Timer.periodic(const Duration(seconds: 15), (_) => _pull());
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  Future<void> _pull() async {
    final v = await ConsoleApi.visit();
    final o = await ConsoleApi.overview();
    if (!mounted) return;
    setState(() {
      _visit = (v['谁在连'] ?? v['来源'] ?? '本机').toString();
      _persona = (o['当前'] ?? o['昵称'] ?? '').toString();
    });
  }

  @override
  Widget build(BuildContext context) {
    final s = Theme.of(context).colorScheme;
    final narrow = MediaQuery.sizeOf(context).width < 900;
    return Material(
      color: s.surface.withValues(alpha: 0.88),
      child: Container(
        decoration: BoxDecoration(
          border: Border(
              bottom: BorderSide(color: s.outlineVariant.withValues(alpha: 0.45))),
        ),
        // 顶栏内容跟正文共用同一条 1440 居中基准线，左右边距严丝合缝。
        child: Align(
          alignment: Alignment.topCenter,
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: kContentMaxWidth),
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
              child: Row(
                children: [
                  Pill(
                    background: s.surfaceContainerHigh,
                    child: Text(_visit,
                        style: TextStyle(fontSize: 13, color: s.onSurfaceVariant)),
                  ),
                  if (widget.title.isNotEmpty) ...[
                    const SizedBox(width: 10),
                    Icon(Icons.chevron_right, size: 16, color: s.outline),
                    const SizedBox(width: 6),
                    Text(widget.title,
                        style: TextStyle(
                            fontSize: 13,
                            fontWeight: FontWeight.w600,
                            color: s.onSurface)),
                  ],
                  const SizedBox(width: 12),
                  if (_persona.isNotEmpty)
                    Pill(
                      background: s.primaryContainer.withValues(alpha: 0.55),
                      padding: const EdgeInsets.fromLTRB(6, 3, 8, 3),
                      child: Row(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          Icon(Icons.face, size: 14, color: s.primary),
                          const SizedBox(width: 4),
                          Text(_persona,
                              style: TextStyle(
                                  fontSize: 11,
                                  fontWeight: FontWeight.w500,
                                  color: s.onPrimaryContainer)),
                        ],
                      ),
                    ),
                  const Spacer(),
                  if (narrow)
                    IconButton(
                      onPressed: () => showDialog<void>(
                          context: context, builder: (c) => LookDialog(look: widget.look)),
                      icon: const Icon(Icons.palette_outlined),
                      tooltip: '外观',
                    ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// 外观弹层：与 :8000 完全一致。
class LookDialog extends StatefulWidget {
  const LookDialog({super.key, required this.look});
  final Look look;

  @override
  State<LookDialog> createState() => _LookDialogState();
}

class _LookDialogState extends State<LookDialog> {
  final _hex = TextEditingController();

  static const presets = [
    ('莫奈紫', '6750A4'),
    ('海蓝', '0B57D0'),
    ('青碧', '00696D'),
    ('松绿', '386A20'),
    ('沙金', '7A5900'),
    ('暖橙', 'A8580A'),
    ('朱红', 'B3261E'),
    ('藕荷', '7D5260'),
  ];

  @override
  void dispose() {
    _hex.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final look = widget.look;
    // 键盘弹出防遮挡：内容可滚 + 底部让出 viewInsets（手机浏览器软键盘会盖输入框）
    return Padding(
      padding: EdgeInsets.only(bottom: MediaQuery.of(context).viewInsets.bottom),
      child: AlertDialog(
      title: const Text('外观'),
      content: SizedBox(
        width: 460,
        child: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            _lookRow(
                '动效档位',
                Seg<MotionTier>(
                  segments: [
                    for (final v in MotionTier.values)
                      ButtonSegment(value: v, label: Text(v.label)),
                  ],
                  selected: {look.motion},
                  onSelectionChanged: (s) {
                    look.setMotion(s.first);
                    setState(() {});
                  },
                )),

            _lookRow(
              '莫奈取色',
              Row(
                children: [
                  Switch(
                    value: look.monetOn,
                    onChanged: (v) {
                      look.setMonet(v);
                      setState(() {});
                    },
                  ),
                  const SizedBox(width: 8),
                  Text(look.stateText, style: const TextStyle(fontSize: 13)),
                ],
              ),
            ),
            _lookRow(
                '预设种子',
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: [
                    for (final (name, hex) in presets)
                      Pill(
                        padding: const EdgeInsets.fromLTRB(6, 5, 12, 5),
                        onTap: () {
                          look.setSeed(hex);
                          setState(() {});
                        },
                        child: Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            CircleAvatar(
                                backgroundColor:
                                    Color(0xFF000000 | int.parse(hex, radix: 16)),
                                radius: 7),
                            const SizedBox(width: 8),
                            Text(name, style: const TextStyle(fontSize: 13)),
                          ],
                        ),
                      ),
                  ],
                )),
            _lookRow(
              '自定义色',
              Wrap(
                spacing: 8,
                runSpacing: 8,
                crossAxisAlignment: WrapCrossAlignment.center,
                children: [
                  SizedBox(
                    width: 150,
                    child: TextField(
                      controller: _hex,
                      decoration: const InputDecoration(
                        labelText: '十六进制',
                        hintText: '6750A4',
                      ),
                    ),
                  ),
                  OutlinedButton(
                    onPressed: () {
                      look.setSeed(_hex.text.trim());
                      setState(() {});
                    },
                    child: const Text('用这个色'),
                  ),
                  TextButton(
                    onPressed: () {
                      look.resetSeed();
                      setState(() {});
                    },
                    child: const Text('恢复默认'),
                  ),
                ],
              ),
            ),
          ],
        ),
        ),
      ),
      actions: [
        FilledButton(
          onPressed: () => Navigator.of(context).pop(),
          child: const Text('完成'),
        ),
      ],
      ),
    );
  }

  /// 一行「标签 + 控件 + 尾注」：标签列固定 84，控件跟着走，尾注靠右不换行。
  ///
  /// 跟老面板 .lookrow 同一排法（规格 §6）。以前用 Row+Expanded，控件一挤
  /// 就把标签压成两行、整行高矮不齐，看着就是错位。
  Widget _lookRow(String label, Widget child, {Object? end}) {
    final s = Theme.of(context).colorScheme;
    final Widget? tail =
        end == null ? null : (end is Widget ? end : Text(end.toString()));
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 8),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.center,
        children: [
          SizedBox(
            width: 84,
            child: Text(label,
                style: TextStyle(
                    fontSize: 13,
                    fontWeight: FontWeight.w500,
                    height: 1.4,
                    color: s.onSurfaceVariant)),
          ),
          const SizedBox(width: 14),
          // 控件列一律顶左对齐：不管控件多宽（胶囊栏自适应 / 开关 / 输入框），
          // 左边缘都钉在同一竖线上，不因控件宽度不同而参差错位。
          Expanded(
            child: Align(alignment: Alignment.centerLeft, child: child),
          ),
          if (tail != null) ...[
            const SizedBox(width: 14),
            DefaultTextStyle(
              style: TextStyle(fontSize: 13, height: 1.4, color: s.onSurfaceVariant),
              child: tail,
            ),
          ],
        ],
      ),
    );
  }
}
