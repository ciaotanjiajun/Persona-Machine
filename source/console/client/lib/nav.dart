/// 分组导航骨架（参考 AstrBot WebUI 的分组侧边栏）| 两端共用
///
/// AstrBot 把一级菜单按「总览 / 配置 / 数据与日志 / 插件 / 系统设置」分组，
/// 同类内容收在一个入口里用顶部标签切换，系统设置固定在左下角。
/// 本文件提供：[NavGroup] 分组数据、[GroupedSideNav] 宽屏分组侧栏、
/// [GroupedNavRail] 中屏分组轨、[moreGroups] 窄屏分组「更多」、
/// [TabbedPage] 顶部标签容器（子页保活，不重复发请求）。
///
/// **本文件两端镜像**：改一处就同步 Machine/source/console/client/lib 与
/// Bridge/source/console/client/lib，别让两个控制台长歪。
library;

import 'package:flutter/material.dart';

import 'theme.dart';

/// 一个可导航的页面项。
class NavItem {
  const NavItem(this.label, this.icon, this.build);
  final String label;
  final IconData icon;
  final Widget Function() build;
}

/// 侧栏里的一个分组。
class NavGroup {
  const NavGroup(this.label, this.icon, this.items);
  final String label;
  final IconData icon;
  final List<NavItem> items;
}

/// 侧栏顶部标题：应用内左上角只保留文字，不显示品牌图形。
class SideNavHeader extends StatelessWidget {
  const SideNavHeader({super.key, required this.title});

  final String title;

  @override
  Widget build(BuildContext context) {
    final s = Theme.of(context).colorScheme;
    return Padding(
      padding: const EdgeInsets.fromLTRB(20, 22, 20, 14),
      child: Text(title,
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
          style: TextStyle(
              fontSize: 15, fontWeight: FontWeight.w800, color: s.onSurface)),
    );
  }
}

/// 宽屏常驻分组侧栏（AstrBot 风格）：分组标题 + 折叠 + 左下角「系统设置」。
class GroupedSideNav extends StatefulWidget {
  const GroupedSideNav({
    super.key,
    required this.title,
    required this.groups,
    required this.selected,
    required this.onSelect,
    required this.onLook,
    this.systemItems = const [],
  });

  final String title;
  final List<NavGroup> groups;
  /// 当前选中项的唯一键（"组下标.项下标"），或系统区键（"sys.下标"）。
  final String selected;
  final ValueChanged<String> onSelect;
  final VoidCallback onLook;
  /// 左下角系统区的页面项（如「面板设置」）。
  final List<NavItem> systemItems;

  @override
  State<GroupedSideNav> createState() => _GroupedSideNavState();
}

class _GroupedSideNavState extends State<GroupedSideNav> {
  final Set<int> _collapsed = {};

  @override
  Widget build(BuildContext context) {
    final s = Theme.of(context).colorScheme;
    return Container(
      width: 232,
      color: s.surfaceContainerLow,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          SideNavHeader(title: widget.title),
          Expanded(
            child: ListView(
              padding: const EdgeInsets.symmetric(horizontal: 12),
              children: [
                for (var g = 0; g < widget.groups.length; g++) ...[
                  _groupHeader(context, g, widget.groups[g]),
                  if (!_collapsed.contains(g))
                    for (var i = 0; i < widget.groups[g].items.length; i++)
                      _navItem(
                        context,
                        '$g.$i',
                        widget.groups[g].items[i].label,
                        widget.groups[g].items[i].icon,
                        selected: widget.selected == '$g.$i',
                        indent: true,
                        onTap: () => widget.onSelect('$g.$i'),
                      ),
                  const SizedBox(height: 6),
                ],
              ],
            ),
          ),
          // 左下角「系统设置」区，对齐 AstrBot：外观 + 系统页固定在此，不随主菜单滚动
          if (widget.systemItems.isNotEmpty ||
              widget.groups.isNotEmpty) ...[
            Divider(
                height: 1,
                thickness: 1,
                indent: 16,
                endIndent: 16,
                color: s.outlineVariant.withValues(alpha: 0.5)),
            Padding(
              padding: const EdgeInsets.fromLTRB(20, 10, 12, 4),
              child: Row(
                children: [
                  Icon(Icons.settings_outlined, size: 14, color: s.onSurfaceVariant),
                  const SizedBox(width: 8),
                  Text('系统设置',
                      style: TextStyle(
                          fontSize: 11.5,
                          fontWeight: FontWeight.w700,
                          color: s.onSurfaceVariant)),
                ],
              ),
            ),
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 12),
              child: Column(
                children: [
                  for (var i = 0; i < widget.systemItems.length; i++)
                    _navItem(
                      context,
                      'sys.$i',
                      widget.systemItems[i].label,
                      widget.systemItems[i].icon,
                      selected: widget.selected == 'sys.$i',
                      onTap: () => widget.onSelect('sys.$i'),
                    ),
                  _navItem(context, 'look', '外观主题', Icons.palette_outlined,
                      selected: false, onTap: widget.onLook),
                ],
              ),
            ),
            const SizedBox(height: 12),
          ],
        ],
      ),
    );
  }

  Widget _groupHeader(BuildContext context, int g, NavGroup group) {
    final s = Theme.of(context).colorScheme;
    final folded = _collapsed.contains(g);
    return Padding(
      padding: const EdgeInsets.fromLTRB(8, 10, 4, 2),
      child: Material(
        color: Colors.transparent,
        borderRadius: BorderRadius.circular(8),
        child: InkWell(
          borderRadius: BorderRadius.circular(8),
          splashFactory: NoSplash.splashFactory,
          onTap: () => setState(() {
            if (folded) {
              _collapsed.remove(g);
            } else {
              _collapsed.add(g);
            }
          }),
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 5),
            child: Row(
              children: [
                Icon(group.icon, size: 14, color: s.onSurfaceVariant),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(group.label,
                      style: TextStyle(
                          fontSize: 11.5,
                          fontWeight: FontWeight.w700,
                          color: s.onSurfaceVariant)),
                ),
                Icon(folded ? Icons.expand_more : Icons.expand_less,
                    size: 16, color: s.onSurfaceVariant),
              ],
            ),
          ),
        ),
      ),
    );
  }

  Widget _navItem(BuildContext context, String key, String label, IconData icon,
      {required bool selected, required VoidCallback onTap, bool indent = false}) {
    final s = Theme.of(context).colorScheme;
    final radius = BorderRadius.circular(12);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 2),
      child: Material(
        color: Colors.transparent,
        borderRadius: radius,
        child: InkWell(
          borderRadius: radius,
          splashFactory: NoSplash.splashFactory,
          onTap: onTap,
          child: AnimatedContainer(
            duration: const Duration(milliseconds: 180),
            curve: const Cubic(0.2, 0, 0, 1),
            height: 42,
            padding: EdgeInsets.symmetric(horizontal: indent ? 16 : 14),
            decoration: BoxDecoration(
              color: selected ? s.secondaryContainer : Colors.transparent,
              borderRadius: radius,
            ),
            child: Row(
              children: [
                Icon(icon,
                    size: 20,
                    color: selected ? s.onSecondaryContainer : s.onSurfaceVariant),
                const SizedBox(width: 12),
                Expanded(
                  child: Text(label,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(
                          fontSize: 13.5,
                          fontWeight: selected ? FontWeight.w700 : FontWeight.w500,
                          color: selected ? s.onSecondaryContainer : s.onSurfaceVariant)),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// 中屏分组轨：组与组之间分隔，选中使用 secondaryContainer 胶囊。
class GroupedNavRail extends StatefulWidget {
  const GroupedNavRail({
    super.key,
    required this.groups,
    required this.selected,
    required this.onSelect,
    required this.onLook,
    this.systemItems = const [],
  });

  final List<NavGroup> groups;
  final String selected;
  final ValueChanged<String> onSelect;
  final VoidCallback onLook;
  final List<NavItem> systemItems;

  @override
  State<GroupedNavRail> createState() => _GroupedNavRailState();
}

class _GroupedNavRailState extends State<GroupedNavRail> {
  int _railIndex(String key) {
    var n = 0;
    for (var g = 0; g < widget.groups.length; g++) {
      for (var i = 0; i < widget.groups[g].items.length; i++) {
        if ('$g.$i' == key) return n;
        n++;
      }
    }
    for (var i = 0; i < widget.systemItems.length; i++) {
      if ('sys.$i' == key) return n;
      n++;
    }
    return -1;
  }

  String _keyAt(int index) {
    var n = 0;
    for (var g = 0; g < widget.groups.length; g++) {
      for (var i = 0; i < widget.groups[g].items.length; i++) {
        if (n == index) return '$g.$i';
        n++;
      }
    }
    for (var i = 0; i < widget.systemItems.length; i++) {
      if (n == index) return 'sys.$i';
      n++;
    }
    return 'look';
  }

  @override
  Widget build(BuildContext context) {
    final all = <NavigationRailDestination>[];
    for (final g in widget.groups) {
      for (final it in g.items) {
        all.add(NavigationRailDestination(
            icon: Icon(it.icon), label: Text(it.label)));
      }
    }
    for (final it in widget.systemItems) {
      all.add(NavigationRailDestination(
          icon: Icon(it.icon), label: Text(it.label)));
    }
    all.add(const NavigationRailDestination(
        icon: Icon(Icons.palette_outlined), label: Text('外观')));
    final sel = _railIndex(widget.selected);
    return NavigationRail(
      selectedIndex: sel < 0 ? null : sel,
      onDestinationSelected: (v) {
        final k = _keyAt(v);
        if (k == 'look') {
          widget.onLook();
        } else {
          widget.onSelect(k);
        }
      },
      labelType: NavigationRailLabelType.all,
      groupAlignment: -1,
      destinations: all,
    );
  }
}

/// 窄屏「更多」弹层：按分组列出，带组标题，避免平铺一大串。
Future<String?> moreGroups(BuildContext context, List<NavGroup> groups) async {
  final s = Theme.of(context).colorScheme;
  return showModalBottomSheet<String>(
    context: context,
    builder: (c) => SafeArea(
      child: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const SizedBox(height: 8),
            for (var g = 0; g < groups.length; g++) ...[
              Padding(
                padding: const EdgeInsets.fromLTRB(20, 10, 20, 2),
                child: Align(
                  alignment: Alignment.centerLeft,
                  child: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Icon(groups[g].icon, size: 14, color: s.onSurfaceVariant),
                      const SizedBox(width: 6),
                      Text(groups[g].label,
                          style: TextStyle(
                              fontSize: 12,
                              fontWeight: FontWeight.w700,
                              color: s.onSurfaceVariant)),
                    ],
                  ),
                ),
              ),
              for (var i = 0; i < groups[g].items.length; i++)
                ListTile(
                  leading: Icon(groups[g].items[i].icon,
                      color: s.onSurfaceVariant),
                  title: Text(groups[g].items[i].label),
                  shape: RoundedRectangleBorder(
                      borderRadius: BorderRadius.circular(Shape.sm)),
                  onTap: () => Navigator.pop(c, '$g.$i'),
                ),
            ],
            const SizedBox(height: 8),
          ],
        ),
      ),
    ),
  );
}

/// 顶部标签容器（AstrBot「数据与日志」那种）：同类页面收在一个入口里，
/// 顶部一行胶囊标签切换，IndexedStack 保活各子页，切标签不重发请求。
class TabbedPage extends StatefulWidget {
  const TabbedPage({super.key, required this.tabs});

  final List<NavItem> tabs;

  @override
  State<TabbedPage> createState() => TabbedPageState();
}

class TabbedPageState extends State<TabbedPage> {
  int _i = 0;
  late final List<Widget?> _alive;

  /// 供外部（如 SnackBar「看全部」）直接切到指定标签。
  void select(int i) {
    if (i < 0 || i >= widget.tabs.length) return;
    _alive[i] ??= widget.tabs[i].build();
    if (i != _i) setState(() => _i = i);
  }

  @override
  void initState() {
    super.initState();
    _alive = List<Widget?>.filled(widget.tabs.length, null);
    _alive[0] = widget.tabs[0].build();
  }

  @override
  Widget build(BuildContext context) {
    final s = Theme.of(context).colorScheme;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 14, 16, 0),
          child: SizedBox(
            height: 40,
            child: ListView(
              scrollDirection: Axis.horizontal,
              children: [
                for (var i = 0; i < widget.tabs.length; i++)
                  Padding(
                    padding: const EdgeInsets.only(right: 8),
                    child: Material(
                      color: i == _i ? s.secondaryContainer : s.surfaceContainerLow,
                      borderRadius: BorderRadius.circular(20),
                      child: InkWell(
                        borderRadius: BorderRadius.circular(20),
                        splashFactory: NoSplash.splashFactory,
                        onTap: () {
                          _alive[i] ??= widget.tabs[i].build();
                          if (i != _i) setState(() => _i = i);
                        },
                        child: Padding(
                          padding: const EdgeInsets.symmetric(horizontal: 16),
                          child: Row(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              Icon(widget.tabs[i].icon,
                                  size: 16,
                                  color: i == _i
                                      ? s.onSecondaryContainer
                                      : s.onSurfaceVariant),
                              const SizedBox(width: 8),
                              Text(widget.tabs[i].label,
                                  style: TextStyle(
                                      fontSize: 13,
                                      fontWeight:
                                          i == _i ? FontWeight.w700 : FontWeight.w500,
                                      color: i == _i
                                          ? s.onSecondaryContainer
                                          : s.onSurfaceVariant)),
                            ],
                          ),
                        ),
                      ),
                    ),
                  ),
              ],
            ),
          ),
        ),
        Expanded(
          child: IndexedStack(
            index: _i,
            children: [for (final w in _alive) w ?? const SizedBox.shrink()],
          ),
        ),
      ],
    );
  }
}
