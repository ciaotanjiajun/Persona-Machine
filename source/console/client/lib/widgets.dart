/// 控制台共享零件 | 页头、概览大数字、键值网格、状态药丸、空状态、日志行
///
/// 机器端(:8100)与连接端(:8000)共用同一套组件 —— 视觉/组件/交互完全一致。
/// **本文件两端镜像**：改一处就必须同步另一处，别让两个控制台长歪。
library;

import 'package:flutter/material.dart';

import 'theme.dart';

/// 留白规格 | 全站统一，页头/间距都从这里认，别再各页各写一个数。
///
/// - 页面内容边距：16（`EdgeInsets.all(16)`；底部撑满的页可用 `fromLTRB(16, 16, 16, 0)`）
/// - 页头与其下第一块（筛选行/正文）：`SizedBox(height: 14)`
/// - 筛选行组与其下正文：`SizedBox(height: 12)`（FilterRow 自带行间 8 不动）
/// - 相邻卡片/大区块之间：`SizedBox(height: 12)`（表单卡堆）/ 16（仪表、概览的大分区）
class PageHeader extends StatelessWidget {
  const PageHeader({super.key, required this.title, this.actions = const []});

  /// 页面标题（全中文）。
  final String title;

  /// 右侧动作（按钮/药丸/说明文字），垂直居中、从左到右挨个排。
  final List<Widget> actions;

  @override
  Widget build(BuildContext context) {
    // 定高 40：不管右边摆不摆按钮、按钮多高，标题都钉在同一高度上。
    // 以前有的页拿 Row 裸排（按钮把标题顶矮半截）、有的页裸 Text 顶格，
    // 标题位置跟着动作区走 —— 用户说「有的模块标题位置不一样」就是这。
    return SizedBox(
      height: 40,
      child: Row(
        children: [
          Expanded(
            child: Text(title,
                style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w500)),
          ),
          ...actions,
        ],
      ),
    );
  }
}

/// 本机 KPI 的大数字卡（概览顶上那排）。
class BigNumberCard extends StatelessWidget {
  const BigNumberCard({super.key, required this.label, required this.value});

  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    final s = Theme.of(context).colorScheme;
    return Container(
      padding: const EdgeInsets.fromLTRB(14, 10, 14, 12),
      decoration: BoxDecoration(
        color: s.surfaceContainer,
        borderRadius: BorderRadius.circular(Shape.lg),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(label,
              maxLines: 1,
              overflow: TextOverflow.visible,
              style: TextStyle(
                fontSize: 11,
                fontWeight: FontWeight.w500,
                letterSpacing: 0.03,
                color: s.onSurfaceVariant,
              )),
          const SizedBox(height: 2),
          Text(value,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(
                fontSize: 24,
                fontWeight: FontWeight.w500,
                letterSpacing: -0.015,
                height: 1.2,
                fontFeatures: const [FontFeature.tabularFigures()],
                color: s.onSurface,
              )),
        ],
      ),
    );
  }
}

/// 「标签 → 数值」两列等宽网格：一行两格、格格对齐，值靠右收尾。
///
/// 两个控制台（:8100 / :8000）共用这一套：格宽跟着容器走、一行两格等宽 ——
/// 标签短了不留空、值长了截断看 tooltip，行行列列都对得上。以前机器侧死宽
/// 236 截标签、连接侧胶囊贴内容高矮参差，两边看着不是一个风格。
/// 这里**不用 GridView**：等高格子的高度是「宽 ÷ 比例」算出来的，窗口一宽
/// 格子就跟着变高，一行字被撑在格子下半截、越看越歪。
class KvGrid extends StatelessWidget {
  const KvGrid({super.key, required this.pairs, this.indent = 42});

  /// `[标签, 值]` 或 `[标签, 值, 悬停]`（第三个是真名，放 tooltip）。
  final List<List<String>> pairs;

  /// 左缩进：卡片里跟图标列对齐用 42；弹层/贴边处传 0。
  final double indent;

  @override
  Widget build(BuildContext context) {
    final s = Theme.of(context).colorScheme;
    final clean = pairs.where((p) => p[1].isNotEmpty).toList();
    if (clean.isEmpty) return const SizedBox.shrink();
    return Padding(
      padding: EdgeInsets.only(left: indent, top: 9),
      child: Column(
        children: [
          for (var i = 0; i < clean.length; i += 2)
            Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Expanded(child: _cell(clean[i], s)),
                  const SizedBox(width: 8),
                  Expanded(
                    child:
                        i + 1 < clean.length ? _cell(clean[i + 1], s) : const SizedBox.shrink(),
                  ),
                ],
              ),
            ),
        ],
      ),
    );
  }

  /// 一格：干净的「标签 + 值」行，不套逐格灰底 —— 层次交给分组卡片与留白。
  /// 视觉对齐 Music：卡片内每行平铺，不再是一堆灰色长条堆叠。
  Widget _cell(List<String> p, ColorScheme s) {
    final tip = p.length > 2 && p[2].isNotEmpty ? p[2] : '';
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 7),
      child: Row(
        children: [
          // 标签固定一列宽、值紧跟其后左对齐 —— 值不再被顶到格子最右边。
          SizedBox(
            width: 64,
            child: Text(p[0],
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(fontSize: 13, color: s.onSurfaceVariant, height: 1.3)),
          ),
          const SizedBox(width: 8),
          Expanded(
            child: Tooltip(
              message: tip,
              triggerMode: tip.isNotEmpty ? TooltipTriggerMode.tap : TooltipTriggerMode.manual,
              // 值必须一行收尾：软换行（softWrap:false）+ 截断，别让「232 MB」
              // 这种带空格的值在一格里折成两行。
              child: Text(p[1],
                  maxLines: 1,
                  softWrap: false,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(
                      fontSize: 13,
                      fontWeight: FontWeight.w500,
                      height: 1.3,
                      fontFeatures: const [FontFeature.tabularFigures()])),
            ),
          ),
        ],
      ),
    );
  }
}

/// 一行「标签 …… 数值」（本机信息那两列清单）。
class ListRow extends StatelessWidget {
  const ListRow({super.key, required this.label, required this.value});

  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    final s = Theme.of(context).colorScheme;
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 9),
      child: Row(
        children: [
          Text(label, style: TextStyle(fontSize: 13, color: s.onSurfaceVariant)),
          const Spacer(),
          Flexible(
            child: Text(value,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(
                    fontSize: 13,
                    fontWeight: FontWeight.w500,
                    fontFeatures: const [FontFeature.tabularFigures()])),
          ),
        ],
      ),
    );
  }
}

/// 状态药丸三档：常态（描边）/ on（次容器）/ warn（三容器）/ err（错容器）。
class StatusPill extends StatelessWidget {
  const StatusPill(this.text, {super.key, this.level = ''});

  final String text;
  /// ''=常态 · 'on' · 'warn' · 'err'
  final String level;

  @override
  Widget build(BuildContext context) {
    final s = Theme.of(context).colorScheme;
    final (bg, fg, border) = switch (level) {
      'on' => (s.secondaryContainer, s.onSecondaryContainer, null),
      'warn' => (s.tertiaryContainer, s.onTertiaryContainer, null),
      'err' => (s.errorContainer, s.onErrorContainer, null),
      _ => (null, s.onSurfaceVariant, s.outlineVariant),
    };
    return Container(
      height: 28,
      padding: const EdgeInsets.symmetric(horizontal: 12),
      decoration: BoxDecoration(
        color: bg,
        borderRadius: BorderRadius.circular(Shape.pill),
        border: border != null ? Border.all(color: border) : null,
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Container(
            width: 8,
            height: 8,
            margin: const EdgeInsets.only(right: 6),
            decoration: BoxDecoration(color: fg, shape: BoxShape.circle),
          ),
          Text(text,
              style: TextStyle(
                fontSize: 13,
                fontWeight: FontWeight.w500,
                letterSpacing: 0.02,
                color: fg,
              )),
        ],
      ),
    );
  }
}

/// 空状态：图标 + 一句话（居中，灰）。
class EmptyState extends StatelessWidget {
  const EmptyState(this.text, {super.key, this.icon = Icons.inbox_outlined});

  final String text;
  final IconData icon;

  @override
  Widget build(BuildContext context) {
    final s = Theme.of(context).colorScheme;
    return Center(
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 28, horizontal: 16),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(icon, size: 36, color: s.onSurfaceVariant.withValues(alpha: 0.45)),
            const SizedBox(height: 10),
            Text(text,
                textAlign: TextAlign.center,
                style: TextStyle(fontSize: 13, color: s.onSurfaceVariant)),
          ],
        ),
      ),
    );
  }
}

/// 分组卡片：无描边 tonal 卡，surfaceContainerLow，标题与内容共用左右内边线。
/// 对齐 Music 的 SettingsSectionCard：靠表面层级与留白分层，行内不堆灰条。
class CardBox extends StatelessWidget {
  const CardBox({
    super.key,
    required this.title,
    this.icon,
    this.actions,
    required this.children,
    this.foot,
  });

  final String title;
  /// 可选圆形图标底板，对齐 Music 分组设置卡；不传则纯标题。
  final IconData? icon;
  final List<Widget>? actions;
  final List<Widget> children;
  final Widget? foot;

  @override
  Widget build(BuildContext context) {
    final s = Theme.of(context).colorScheme;
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.fromLTRB(20, 16, 20, 14),
      decoration: BoxDecoration(
        color: s.surfaceContainerLow,
        borderRadius: BorderRadius.circular(Shape.xl),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              if (icon != null) ...[
                IconTile(icon: icon!),
                const SizedBox(width: 12),
              ],
              Text(title,
                  style: const TextStyle(
                      fontSize: 15, fontWeight: FontWeight.w700, height: 1.4)),
              const SizedBox(width: 10),
              const Spacer(),
              ...?actions,
            ],
          ),
          const SizedBox(height: 12),
          ...children,
          if (foot != null) ...[const SizedBox(height: 16), foot!],
        ],
      ),
    );
  }
}

/// 圆形图标底板：对齐 Music 的 SettingsIconBox —— 柔和中性圆底 + 主色图标，
/// 不用大块彩底切割列表。
class IconTile extends StatelessWidget {
  const IconTile({super.key, required this.icon, this.tone = 'neutral', this.size = 38});

  final IconData icon;
  /// neutral=中性圆底+主色图标；on/warn/err 用于状态强调。
  final String tone;
  final double size;

  @override
  Widget build(BuildContext context) {
    final s = Theme.of(context).colorScheme;
    final (bg, fg) = switch (tone) {
      'on' => (s.secondaryContainer, s.onSecondaryContainer),
      'warn' => (s.tertiaryContainer, s.onTertiaryContainer),
      'err' => (s.errorContainer, s.onErrorContainer),
      _ => (s.surfaceContainerHighest, s.primary),
    };
    return Container(
      width: size,
      height: size,
      decoration: BoxDecoration(color: bg, shape: BoxShape.circle),
      child: Icon(icon, size: size * 0.5, color: fg),
    );
  }
}

/// 日志行：时间 | 标签 | 正文。认不出格式的原样铺，不丢字。
class LogLine extends StatelessWidget {
  const LogLine(this.raw, {super.key});

  final String raw;

  @override
  Widget build(BuildContext context) {
    final s = Theme.of(context).colorScheme;
    String time = '', body = raw;
    final plain =
        RegExp(r'^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\s+(.*)$').firstMatch(raw);
    final journal = RegExp(r'^(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}[^ ]*)\s+.*?\s{2,}(.*)$')
        .firstMatch(raw);
    if (plain != null) {
      time = plain.group(1)!;
      body = plain.group(2)!;
    } else if (journal != null) {
      time = journal.group(1)!;
      body = journal.group(2)!;
    }
    String kind = '';
    if (RegExp(r'\[收包\]|MsgPush|收到包').hasMatch(body)) kind = 'recv';
    if (RegExp(r'\[发包|→|PbSendMsg|SEND_REQUEST').hasMatch(body)) kind = 'send';
    if (RegExp(r'失败|错误|✗|error|Error|拒绝').hasMatch(body)) kind = 'err';

    final tagM =
        RegExp(r'\[(收包|发包|控制|队列|抓包|挂钩|选举|内核|发包·兜底)\]').firstMatch(body);
    final tag = tagM?.group(0) ?? '';
    final text = tagM != null ? body.replaceFirst(tagM.group(0)!, '').trim() : body;

    final tagColor = switch (kind) {
      'recv' => s.tertiary,
      'send' => s.primary,
      'err' => s.error,
      _ => s.onSurfaceVariant,
    };
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (time.isNotEmpty)
            SizedBox(
              width: 60,
              child: Text(time.length >= 19 ? time.substring(11, 19) : time,
                  style: TextStyle(
                    fontSize: 11,
                    fontFamily: 'monospace',
                    color: s.outline,
                    fontFeatures: const [FontFeature.tabularFigures()],
                  )),
            ),
          if (time.isNotEmpty) const SizedBox(width: 10),
          if (tag.isNotEmpty) ...[
            Text(tag,
                style: TextStyle(
                    fontSize: 13, fontWeight: FontWeight.w500, color: tagColor)),
            const SizedBox(width: 6),
          ],
          Expanded(
            child: Text(text,
                style: TextStyle(
                  fontSize: 13,
                  height: 1.5,
                  fontFamily: 'monospace',
                  color: kind == 'err' ? s.error : s.onSurfaceVariant,
                )),
          ),
        ],
      ),
    );
  }
}

/// 事件流水一行：时间 | 类别药丸 | 说了什么。
class EventRow extends StatelessWidget {
  const EventRow(this.time, this.kind, this.text, {super.key});

  final String time;
  final String kind;
  final String text;

  @override
  Widget build(BuildContext context) {
    final s = Theme.of(context).colorScheme;
    final (bg, fg) = switch (kind) {
      '收' => (s.primary.withValues(alpha: 0.16), s.primary),
      '发' => (s.tertiary.withValues(alpha: 0.18), s.tertiary),
      '投' => (s.secondary.withValues(alpha: 0.18), s.secondary),
      '错' => (s.error.withValues(alpha: 0.18), s.error),
      _ => (s.onSurface.withValues(alpha: 0.08), s.onSurfaceVariant),
    };
    return Container(
      padding: const EdgeInsets.symmetric(vertical: 2),
      decoration: BoxDecoration(
        border:
            Border(bottom: BorderSide(color: s.outlineVariant.withValues(alpha: 0.28))),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.baseline,
        textBaseline: TextBaseline.alphabetic,
        children: [
          Text(time,
              style: TextStyle(
                  fontSize: 11,
                  fontFamily: 'monospace',
                  color: s.onSurfaceVariant,
                  fontFeatures: const [FontFeature.tabularFigures()])),
          const SizedBox(width: 8),
          Container(
            width: 4.5 * 11.0,
            padding: const EdgeInsets.symmetric(horizontal: 7),
            decoration: BoxDecoration(
              color: bg,
              borderRadius: BorderRadius.circular(999),
            ),
            child: Text(kind,
                textAlign: TextAlign.center,
                style: TextStyle(fontSize: 11, height: 18 / 11, color: fg)),
          ),
          const SizedBox(width: 8),
          Expanded(
            child: Text(text,
                style: TextStyle(fontSize: 13, height: 1.55, color: s.onSurface)),
          ),
        ],
      ),
    );
  }
}

/// 胶囊导航栏里的一条选项数据（标签 + 是否选中 + 点按）。
///
/// 「胶囊导航栏」= 一条胶囊外框包住整排选项，当前项是框里的实底小胶囊
/// （一颗共享的滑块，切换时平滑滑过去），其余是纯文字。
class Choice extends StatelessWidget {
  const Choice(this.text, {super.key, required this.selected, this.onTap});

  final String text;
  final bool selected;
  final VoidCallback? onTap;

  /// 交给 _CapBar 排成胶囊栏里的一项。
  _CapEntry _entry() => _CapEntry(label: Text(text), selected: selected, onTap: onTap);

  @override
  Widget build(BuildContext context) => _entry().item();
}

/// 一条胶囊导航栏：左边组名，右边一条胶囊外框把整排选项包住，挤了横向滚。
///
/// 老面板 .logrow 的排法（定高 44、不换行不折行），但现在整排选项收进
/// 一条胶囊外框里 —— 当前项是框里的实底小胶囊（滑块），其余是文字。
class FilterRow extends StatelessWidget {
  const FilterRow({super.key, required this.label, required this.children});

  final String label;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    // 整行 32 高，底部再垫 8 留白 —— 筛选一行行挨着排时行与行之间不挤、
    // 有呼吸空间（老面板 .logrow 那样的行间距）。对齐不受影响：内容仍居中于 32。
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: SizedBox(
        height: 32,
        child: Row(children: [
          SizedBox(
            width: 2.6 * 13,
            child: Text(label,
                style: TextStyle(
                    fontSize: 13, height: 1.3,
                    color: Theme.of(context).colorScheme.onSurfaceVariant)),
          ),
          const SizedBox(width: 8),
          // 导航栏宽度跟着里面内容走（有多少选项就多宽），不拉伸占满整行；
          // 并且一律顶左对齐，宽窄不同的胶囊栏左边缘都钉在同一竖线上，不参差。
          Flexible(
            fit: FlexFit.loose,
            child: Align(
              alignment: Alignment.centerLeft,
              child: SizedBox(
                height: 32,
                child: _CapBar(
                entries: [
                  for (final c in children)
                    if (c is Choice) c._entry(),
                ],
                ),
              ),
            ),
          ),
        ]),
      ),
    );
  }
}

/// 胶囊导航栏 | 一条胶囊外框包住整排选项，当前项是框里的实底小胶囊。
///
/// 全站统一的「胶囊导航栏」——筛选条、外观弹层里的分段都走这一套。
/// 整体是一颗大胶囊（圆角药丸、浅底、细描边），里面横排选项；当前项在框里
/// 是实底小胶囊，其余是纯文字。跟机器端(:8100)同一套。
class Seg<T> extends StatelessWidget {
  const Seg({
    super.key,
    required this.segments,
    required this.selected,
    required this.onSelectionChanged,
  });

  final List<ButtonSegment<T>> segments;
  final Set<T> selected;
  final void Function(Set<T>) onSelectionChanged;

  @override
  Widget build(BuildContext context) {
    return _CapBar(
      entries: [
        for (final seg in segments)
          _CapEntry(
            label: seg.label ?? Text('${seg.value}'),
            selected: selected.contains(seg.value),
            onTap: () => onSelectionChanged({seg.value}),
          ),
      ],
    );
  }
}

/// 胶囊导航栏里的一条选项数据。
class _CapEntry {
  const _CapEntry({required this.label, required this.selected, required this.onTap});
  final Widget label;
  final bool selected;
  final VoidCallback? onTap;

  /// 纯文字一层（滑块在 _CapBar 的底层）。
  Widget item() => _CapItem(label: label, selected: selected, onTap: onTap);
}

/// 胶囊导航栏 | 一条胶囊外框包住整排选项，当前项是框里的一颗实底小胶囊。
///
/// 全站统一的「胶囊导航栏」——筛选条（FilterRow）、外观弹层里的分段（Seg）
/// 都走这一套。整体是一颗紧凑大胶囊（圆角药丸、浅底、细描边、高 32），
/// 里面横排选项；**当前项的实底小胶囊是一颗共享的滑块**（AnimatedPositioned），
/// 切换时从旧项平滑滑到新项，不是各自淡入淡出。
/// 跟机器端(:8100)同一套。
class _CapBar extends StatefulWidget {
  const _CapBar({required this.entries});
  final List<_CapEntry> entries;

  @override
  State<_CapBar> createState() => _CapBarState();
}

class _CapBarState extends State<_CapBar> {
  final _itemKeys = <GlobalKey>[];

  @override
  void initState() {
    super.initState();
    _syncKeys();
  }

  @override
  void didUpdateWidget(_CapBar old) {
    super.didUpdateWidget(old);
    if (old.entries.length != widget.entries.length) _syncKeys();
  }

  void _syncKeys() {
    _itemKeys
      ..clear()
      ..addAll(List.generate(widget.entries.length, (_) => GlobalKey()));
  }

  @override
  Widget build(BuildContext context) {
    final s = Theme.of(context).colorScheme;
    return ConstrainedBox(
      // tightFor 硬约束钉死 32 高 —— 不让里面撑破行高（胶囊栏要和组名对齐）。
      constraints: const BoxConstraints.tightFor(height: 32),
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 3),
        decoration: BoxDecoration(
          color: s.surfaceContainerHigh,
          borderRadius: BorderRadius.circular(Shape.pill),
          border: Border.all(color: s.outlineVariant),
        ),
        // 宽度 shrink-wrap 到内容（Row min）：内容多宽就多宽，不拉伸占满。
        // 选中实底由每个 _CapItem 自己画（AnimatedContainer 过渡），不搞共享滑块
        // —— 共享滑块要测量各选项宽度，web 上字体没加载完量不准，实底会错位/撑满。
        child: Row(mainAxisSize: MainAxisSize.min, children: [
          for (var i = 0; i < widget.entries.length; i++)
            KeyedSubtree(
              key: _itemKeys[i],
              child: widget.entries[i].item(),
            ),
        ]),
      ),
    );
  }
}

/// 胶囊导航栏里的一项：只画文字（选中态换字色），实底滑块在 _CapBar 底层。
class _CapItem extends StatelessWidget {
  const _CapItem({required this.label, required this.selected, required this.onTap});

  final Widget label;
  final bool selected;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final s = Theme.of(context).colorScheme;
    const dur = Duration(milliseconds: 220);
    // 用 GestureDetector + AnimatedContainer，不用 Material/InkWell —— InkWell 的
    // 点按热区（tap target）会把整颗顶高，连带把胶囊外框撑大，跟左边组名文字对不齐。
    // 每颗选项自己画实底胶囊（选中实底、不选透明），用 AnimatedContainer 过渡：
    // 切换时实底淡入淡出、字色跟着换，平滑不闪；实底永远贴着自己内容的宽，
    // 不会像共享滑块那样因测量不准而错位/撑满。
    return GestureDetector(
      onTap: onTap,
      behavior: HitTestBehavior.opaque,
      child: AnimatedContainer(
        duration: dur,
        curve: Curves.easeOutCubic,
        height: 26,
        padding: const EdgeInsets.symmetric(horizontal: 12),
        alignment: Alignment.center,
        decoration: BoxDecoration(
          color: selected ? s.secondaryContainer : Colors.transparent,
          borderRadius: BorderRadius.circular(Shape.pill),
        ),
        child: AnimatedDefaultTextStyle(
          duration: dur,
          curve: Curves.easeOutCubic,
          style: TextStyle(
            fontSize: 13,
            fontWeight: FontWeight.w500,
            color: selected ? s.onSecondaryContainer : s.onSurfaceVariant,
          ),
          child: label,
        ),
      ),
    );
  }
}
/// 人格筛选条：多个人格时全站各页共用（<=1 个人格不显示，一屏不浪费）。
/// 调用方从各页回包的「人格们」拿名单，选中的传回来。
class PersonaBar extends StatelessWidget {
  const PersonaBar({
    super.key,
    required this.names,
    required this.selected,
    required this.onTap,
  });

  final List<String> names;
  final String selected;
  final ValueChanged<String> onTap;

  @override
  Widget build(BuildContext context) {
    if (names.length <= 1) return const SizedBox.shrink();
    return Padding(
      padding: const EdgeInsets.only(bottom: 4),
      child: FilterRow(label: '人格', children: [
        for (final p in names)
          Choice(p, selected: p == selected, onTap: () => onTap(p)),
      ]),
    );
  }
}

/// 字节数 → 人话（B / KB / MB / GB，统一 1 位小数、GB 2 位）。
///
/// 两个控制台全站唯一的一套换算 —— 以前四处各写各的（仪表 有 GB、插件扩展 的
/// `_size`/`_bytes` 涨到 MB 就不再往上、概览 的 GB 又是 2 位小数），同一个数
/// 在不同地方看着不一样大，用户说的「大小不一致」就是这。
/// 精度规矩：B 整数、KB/MB 1 位、GB 2 位（GB 太大 1 位看不出差别）。
String fmtSize(dynamic bytes) {
  final b = (bytes is num) ? bytes.toDouble() : double.tryParse('$bytes') ?? 0;
  if (b < 1024) return '${b.toStringAsFixed(0)} B';
  if (b < 1024 * 1024) return '${(b / 1024).toStringAsFixed(1)} KB';
  if (b < 1024 * 1024 * 1024) return '${(b / 1048576).toStringAsFixed(1)} MB';
  return '${(b / 1073741824).toStringAsFixed(2)} GB';
}
