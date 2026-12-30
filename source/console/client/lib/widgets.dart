/// 控制台共享零件 | 页头、概览大数字、键值网格、状态药丸、空状态、日志行
///
/// 机器端(:8100)与连接端(:8000)共用同一套组件 —— 视觉/组件/交互完全一致。
/// **本文件两端镜像**：改一处就必须同步另一处，别让两个控制台长歪。
library;

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';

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
    return Card(
      color: s.surfaceContainer,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(Shape.lg)),
      child: Padding(
        padding: const EdgeInsets.fromLTRB(14, 10, 14, 12),
        child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(label,
              overflow: TextOverflow.visible,
              style: TextStyle(
                fontSize: 11,
                fontWeight: FontWeight.w500,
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
///
/// **官方库无等价组件，保留自绘**：Material 3 没有「固定两列、等宽、按对换行、
/// 标签定宽值截断」的键值网格（Table/GridView 都会按内容或纵横比撑高，DataTables
/// 面向表格语义且带页眉/排序）。内部文字与 Tooltip 一律走官方组件。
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

/// 一行「标签 …… 数值」（本机信息那两列清单）—— 官方 ListTile。
class ListRow extends StatelessWidget {
  const ListRow({super.key, required this.label, required this.value});

  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    final s = Theme.of(context).colorScheme;
    return ListTile(
      dense: true,
      contentPadding: EdgeInsets.zero,
      visualDensity: VisualDensity.compact,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(Shape.sm)),
      title: Text(label, style: TextStyle(fontSize: 13, color: s.onSurfaceVariant)),
      trailing: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 180),
        child: Text(value,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            textAlign: TextAlign.end,
            style: TextStyle(
                fontSize: 13,
                fontWeight: FontWeight.w500,
                fontFeatures: const [FontFeature.tabularFigures()])),
      ),
    );
  }
}

/// 自绘药丸标签。
///
/// **保留自绘原因**：官方 Material 3 `Chip` 在 Web CanvasKit 下把中文 label 的
/// dry layout 宽度算窄约一个汉字（「在线」只按一个字的宽度定胶囊），即使
/// `overflow: visible` 让文字完整绘出，底色胶囊仍偏窄，导致文字溢出、与相邻
/// 药丸重叠；实测 `overflow`／`softWrap`／`maxLines`／`letterSpacing`／
/// `avatarBoxConstraints` 均无法规避，属官方组件当前 Web 渲染器缺陷。
/// 状态、日志、动作类窄药丸继续保留自绘；筛选与分段用下方的自绘共享滑块
/// 胶囊导航栏（_CapBar），切换时高亮块平滑滑过去（AstrBot 式），宽度在布局阶段
/// 实测，避免 Web CanvasKit 下中文 label 度量偏窄导致错位。
class Pill extends StatelessWidget {
  const Pill({
    super.key,
    required this.child,
    this.background,
    this.border,
    this.padding = const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
    this.onTap,
    this.selected = false,
  });

  final Widget child;
  final Color? background;
  final BorderSide? border;
  final EdgeInsetsGeometry padding;
  final VoidCallback? onTap;
  final bool selected;

  @override
  Widget build(BuildContext context) {
    final s = Theme.of(context).colorScheme;
    final box = DecoratedBox(
      decoration: BoxDecoration(
        color: background ?? s.surfaceContainerLow,
        borderRadius: BorderRadius.circular(Shape.pill),
        border: border != null ? Border.fromBorderSide(border!) : null,
      ),
      child: Padding(padding: padding, child: child),
    );
    if (onTap == null) return box;
    return Material(
      color: Colors.transparent,
      borderRadius: BorderRadius.circular(Shape.pill),
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(Shape.pill),
        child: box,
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
    return Pill(
      background: bg ?? s.surfaceContainerLow,
      border: border != null ? BorderSide(color: border) : null,
      padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 4),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.center,
        children: [
          Container(
            width: 8,
            height: 8,
            decoration: BoxDecoration(color: fg, shape: BoxShape.circle),
          ),
          const SizedBox(width: 6),
          // 收紧行盒：不设会被 bodyMedium 的 height:1.45 撑高，中文在
          // Web CanvasKit 下墨迹偏下，跟圆点不在一条中线。
          Text(text,
              strutStyle: const StrutStyle(height: 1.0, leading: 0),
              style: TextStyle(
                fontSize: 13,
                height: 1.0,
                fontWeight: FontWeight.w500,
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
    return SizedBox(
      width: double.infinity,
      child: Card(
        color: Theme.of(context).colorScheme.surfaceContainerLow,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(20, 16, 20, 14),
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
        ),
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
    return Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 2),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.center,
            children: [
              Text(time,
                  style: TextStyle(
                      fontSize: 11,
                      fontFamily: 'monospace',
                      color: s.onSurfaceVariant,
                      fontFeatures: const [FontFeature.tabularFigures()])),
              const SizedBox(width: 8),
              ConstrainedBox(
                constraints: const BoxConstraints(minWidth: 5.6 * 11.0),
                child: Pill(
                  background: bg,
                  padding: const EdgeInsets.symmetric(horizontal: 4, vertical: 2),
                  child: Text(kind,
                      textAlign: TextAlign.center,
                      style: TextStyle(fontSize: 11, color: fg)),
                ),
              ),
              const SizedBox(width: 8),
              Expanded(
                child: Text(text,
                    style: TextStyle(fontSize: 13, height: 1.55, color: s.onSurface)),
              ),
            ],
          ),
        ),
        const Divider(height: 1),
      ],
    );
  }
}

/// 单选筛选片 —— 独立使用时是一颗自绘 Pill（选中 secondaryContainer）。
/// 放进 FilterRow 时交给 _CapBar，选中态由那颗共享滑块绘制。
///
/// 不用官方 ChoiceChip：Web CanvasKit 下中文 label 宽度度量偏窄约一个汉字，
/// 底色胶囊裁切、文字溢出并与相邻胶囊错位（见 Pill 注释）。
class Choice extends StatelessWidget {
  const Choice(this.text, {super.key, required this.selected, this.onTap});

  final String text;
  final bool selected;
  final VoidCallback? onTap;

  _CapEntry _entry() => _CapEntry(
        label: Text(text),
        selected: selected,
        onTap: onTap,
      );

  @override
  Widget build(BuildContext context) {
    final s = Theme.of(context).colorScheme;
    return Pill(
      background: selected ? s.secondaryContainer : s.surfaceContainerLow,
      border: selected
          ? null
          : BorderSide(
              color: s.outlineVariant.withValues(alpha: 0.6)),
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
      onTap: onTap,
      child: Text(text,
          style: TextStyle(
            fontSize: 13,
            fontWeight: FontWeight.w500,
            color: selected ? s.onSecondaryContainer : s.onSurfaceVariant)),
    );
  }
}

/// 筛选行：左边组名 + 右边一条胶囊导航栏（共享滑块），窄屏横向滚动不折行不溢出。
class FilterRow extends StatelessWidget {
  const FilterRow({super.key, required this.label, required this.children});

  final String label;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    final entries = [
      for (final c in children)
        if (c is Choice) c._entry(),
    ];
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: Row(children: [
        SizedBox(
          width: 2.6 * 13,
          child: Text(label,
              style: TextStyle(
                  fontSize: 13,
                  height: 1.3,
                  color: Theme.of(context).colorScheme.onSurfaceVariant)),
        ),
        const SizedBox(width: 8),
        // 导航栏宽度跟内容走（有多少项就多宽），一律顶左对齐，各行左边缘钉在同一竖线上。
        Flexible(
          fit: FlexFit.loose,
          child: Align(
            alignment: Alignment.centerLeft,
            child: SingleChildScrollView(
              scrollDirection: Axis.horizontal,
              child: entries.length == children.length
                  ? _CapBar(entries: entries)
                  : Row(
                      children: [
                        for (final c in children) ...[c, const SizedBox(width: 6)],
                      ],
                    ),
            ),
          ),
        ),
      ]),
    );
  }
}

/// 分段选择 —— 走同一条胶囊导航栏（共享滑块），外观与筛选行一致。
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
            // 单选语义下忽略空集合，避免调用方 v.first 抛异常。
            onTap: () => onSelectionChanged({seg.value}),
          ),
      ],
    );
  }
}

/// 胶囊导航栏里的一条选项数据。
class _CapEntry {
  const _CapEntry({required this.label, required this.selected, this.onTap});
  final Widget label;
  final bool selected;
  final VoidCallback? onTap;
}

/// 胶囊导航栏 | 一条胶囊外框包住整排选项，当前项是框里的一颗共享滑块。
///
/// 官方库没有等价物：SegmentedButton 是各段各自高亮、没有跨选项滑动的滑块；
/// NavigationBar 的 NavigationIndicator 只服务页面级等宽导航，套不到可变宽中文筛选行。
/// 所以保留自绘（官方确无等价能力），切换时滑块从旧项平滑滑到新项，不是各自淡入淡出。
///
/// 滑块位置在【布局阶段】由 _CapBarLayout 与各选项同一趟 layout 算出，不用
/// GlobalKey 事后测量：Web CanvasKit 下字体异步加载会改变中文宽度，postFrame 补量
/// 总慢半拍导致滑块与文字错位。布局阶段算则字体一变就跟着重排，永远贴合文字。
class _CapBar extends StatefulWidget {
  const _CapBar({super.key, required this.entries});
  final List<_CapEntry> entries;

  @override
  State<_CapBar> createState() => _CapBarState();
}

class _CapBarState extends State<_CapBar> with SingleTickerProviderStateMixin {
  late final AnimationController _ctrl = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 220),
  );
  int _from = 0;
  int _to = 0;
  double _anim = 1.0;

  @override
  void initState() {
    super.initState();
    final i = widget.entries.indexWhere((e) => e.selected);
    _from = _to = i < 0 ? 0 : i;
  }

  @override
  void didUpdateWidget(_CapBar old) {
    super.didUpdateWidget(old);
    final i = widget.entries.indexWhere((e) => e.selected);
    final next = i < 0 ? 0 : i;
    if (next != _to) {
      _from = _to;
      _to = next;
      _ctrl.forward(from: 0);
    }
  }

  @override
  void dispose() {
    _ctrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final s = Theme.of(context).colorScheme;
    return ConstrainedBox(
      constraints: const BoxConstraints.tightFor(height: 32),
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 3),
        decoration: BoxDecoration(
          color: s.surfaceContainerHigh,
          borderRadius: BorderRadius.circular(Shape.pill),
          border: Border.all(color: s.outlineVariant),
        ),
        child: AnimatedBuilder(
          animation: _ctrl,
          builder: (context, _) {
            _anim = Curves.easeOutCubic.transform(_ctrl.value);
            return _CapBarRender(
              from: _from,
              to: _to,
              t: _anim,
              children: [
                Container(
                  decoration: BoxDecoration(
                    color: s.secondaryContainer,
                    borderRadius: BorderRadius.circular(Shape.pill),
                  ),
                ),
                for (var i = 0; i < widget.entries.length; i++)
                  _CapItem(
                    label: widget.entries[i].label,
                    selected: widget.entries[i].selected,
                    onTap: widget.entries[i].onTap,
                  ),
              ],
            );
          },
        ),
      ),
    );
  }
}

/// 一趟 layout 排完所有选项，并算出共享滑块在 from→to 之间的位置/宽度。
/// 第 0 个 child 是滑块，其余依次是选项；滑块与文字出自同一趟布局，字体异步
/// 加载改变宽度时会一起重排，永远贴合，不会错位。
class _CapBarRender extends MultiChildRenderObjectWidget {
  const _CapBarRender({
    super.key,
    required this.from,
    required this.to,
    required this.t,
    required List<Widget> children,
  }) : super(children: children);

  final int from;
  final int to;
  final double t;

  @override
  RenderObject createRenderObject(BuildContext context) =>
      _RenderCapBar(from: from, to: to, t: t);

  @override
  void updateRenderObject(BuildContext context, _RenderCapBar ro) {
    ro
      ..from = from
      ..to = to
      ..t = t;
  }
}

class _CapBarParentData extends ContainerBoxParentData<RenderBox> {}

class _RenderCapBar extends RenderBox
    with
        ContainerRenderObjectMixin<RenderBox, _CapBarParentData>,
        RenderBoxContainerDefaultsMixin<RenderBox, _CapBarParentData> {
  _RenderCapBar({required int from, required int to, required double t})
      : _from = from,
        _to = to,
        _t = t;

  int _from;
  int get from => _from;
  set from(int v) {
    if (_from == v) return;
    _from = v;
    markNeedsLayout();
  }

  int _to;
  int get to => _to;
  set to(int v) {
    if (_to == v) return;
    _to = v;
    markNeedsLayout();
  }

  double _t;
  double get t => _t;
  set t(double v) {
    if (_t == v) return;
    _t = v;
    markNeedsLayout();
  }

  @override
  void setupParentData(RenderBox child) {
    if (child.parentData is! _CapBarParentData) {
      child.parentData = _CapBarParentData();
    }
  }

  @override
  void performLayout() {
    const h = 26.0;
    final totalH = constraints.constrainHeight(32);
    final lefts = <double>[];
    final widths = <double>[];
    RenderBox? slide;
    var x = 0.0;
    var idx = 0;
    var child = firstChild;
    while (child != null) {
      final pd = child.parentData! as _CapBarParentData;
      if (idx == 0) {
        slide = child;
      } else {
        child.layout(BoxConstraints(maxHeight: h), parentUsesSize: true);
        lefts.add(x);
        widths.add(child.size.width);
        pd.offset = Offset(x, (totalH - h) / 2);
        x += child.size.width;
      }
      child = pd.nextSibling;
      idx++;
    }
    final count = lefts.length;
    if (slide != null && count > 0) {
      final a = _from.clamp(0, count - 1);
      final b = _to.clamp(0, count - 1);
      final left = lefts[a] + (lefts[b] - lefts[a]) * _t;
      final width = widths[a] + (widths[b] - widths[a]) * _t;
      slide.layout(BoxConstraints.tightFor(width: width, height: h),
          parentUsesSize: true);
      (slide.parentData! as _CapBarParentData).offset =
          Offset(left, (totalH - h) / 2);
    }
    size = constraints.constrain(Size(x, totalH));
  }

  @override
  void paint(PaintingContext context, Offset offset) {
    // 关键：RenderBox 默认 paint 是空的；不调 defaultPaint，所有选项文字和滑块
    // 都不会被绘制，只剩外层灰胶囊（「每次改都没字」的根因）。
    defaultPaint(context, offset);
  }

  @override
  bool hitTestChildren(BoxHitTestResult result, {required Offset position}) {
    return defaultHitTestChildren(result, position: position);
  }
}

/// 胶囊导航栏里的一项：只画文字，实底由 _CapBar 底层那颗共享滑块统一绘制。
class _CapItem extends StatelessWidget {
  const _CapItem({
    super.key,
    required this.label,
    required this.selected,
    this.onTap,
  });

  final Widget label;
  final bool selected;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final s = Theme.of(context).colorScheme;
    const dur = Duration(milliseconds: 220);
    // 用 GestureDetector + AnimatedContainer，不用 Material/InkWell —— InkWell 的
    // 点按热区会把整颗顶高、连带把胶囊外框撑大，跟左边组名对不齐。
    return GestureDetector(
      onTap: onTap,
      behavior: HitTestBehavior.opaque,
      child: AnimatedContainer(
        duration: dur,
        curve: Curves.easeOutCubic,
        height: 26,
        padding: const EdgeInsets.symmetric(horizontal: 12),
        alignment: Alignment.center,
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

/// 下拉选择项。
class SelectOption<T> {
  const SelectOption({required this.value, required this.label});

  final T value;
  final String label;
}

/// 即时展开下拉选择框。
///
/// Flutter 3.50 的 DropdownButtonFormField 没有关闭弹层淡入缩放动画的参数，
/// 内部仍走带 FadeTransition 的 _DropdownRoute。这里改用官方 PopupMenuButton
/// 搭配 AnimationStyle.noAnimation，并用 InputDecorator 保持输入框外观。
class InstantSelectField<T> extends StatelessWidget {
  const InstantSelectField({
    super.key,
    required this.value,
    required this.options,
    required this.onChanged,
    this.labelText,
    this.isExpanded = true,
  });

  final T? value;
  final List<SelectOption<T>> options;
  final ValueChanged<T?>? onChanged;
  final String? labelText;
  final bool isExpanded;

  @override
  Widget build(BuildContext context) {
    final s = Theme.of(context).colorScheme;
    final enabled = onChanged != null;
    SelectOption<T>? current;
    for (final option in options) {
      if (option.value == value) {
        current = option;
        break;
      }
    }
    final field = InputDecorator(
      isEmpty: current == null,
      decoration: InputDecoration(
        labelText: labelText,
        enabled: enabled,
      ),
      child: Row(
        children: [
          Expanded(
            child: Text(
              current?.label ?? '',
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(
                fontSize: 14,
                color: enabled
                    ? s.onSurface
                    : s.onSurface.withValues(alpha: 0.38),
              ),
            ),
          ),
          Icon(
            Icons.arrow_drop_down,
            color: enabled ? s.onSurfaceVariant : s.onSurface.withValues(alpha: 0.38),
          ),
        ],
      ),
    );
    // PopupMenuButton 内部 InkWell 的悬停高亮是直角且带默认 splashRadius，
    // 会溢出 InputDecorator 的圆角 22 输入框（灰块比框还大、四角外冒）。
    // 外面套一层同圆角的 Material 并裁切，把高亮限制在框内。
    return Material(
      color: Colors.transparent,
      borderRadius: BorderRadius.circular(22),
      clipBehavior: Clip.antiAlias,
      child: PopupMenuButton<T>(
        enabled: enabled,
        initialValue: value,
        borderRadius: BorderRadius.circular(22),
        tooltip: '',
        position: PopupMenuPosition.under,
        popUpAnimationStyle: AnimationStyle.noAnimation,
        itemBuilder: (context) => [
          for (final option in options)
            PopupMenuItem<T>(
              value: option.value,
              child: Text(option.label, maxLines: 1, overflow: TextOverflow.ellipsis),
            ),
        ],
        onSelected: (next) => onChanged?.call(next),
        child: isExpanded ? SizedBox(width: double.infinity, child: field) : field,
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
