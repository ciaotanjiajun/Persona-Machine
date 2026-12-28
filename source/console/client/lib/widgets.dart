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
    return Chip(
      // 状态灯放 label 内嵌 Row：官方 Chip 把 label 包在
      // DefaultTextStyle(overflow: TextOverflow.fade, softWrap: false, maxLines: 1) 里，
      // Web CanvasKit 下中文 label 的宽度度量会偏窄，fade 把第二个字及以后渐隐掉
      // （「在跑」显示成「在」、「通畅」显示成「通」）。Row(mainAxisSize: min) 加
      // 显式 overflow: visible 让文本按完整宽度排版，绕开这条路径。
      label: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Container(
            width: 8,
            height: 8,
            decoration: BoxDecoration(color: fg, shape: BoxShape.circle),
          ),
          const SizedBox(width: 6),
          // 显式关掉 Chip 内置 DefaultTextStyle 的 TextOverflow.fade：
          // Web CanvasKit 下 fade 会把中文 label 压成一个字宽并渐隐掉后面的字。
          Text(text,
              overflow: TextOverflow.visible,
              softWrap: false,
              maxLines: 1,
              style: TextStyle(
                fontSize: 13,
                fontWeight: FontWeight.w500,
                letterSpacing: 0.02,
                color: fg,
              )),
        ],
      ),
      backgroundColor: bg ?? s.surfaceContainerLow,
      side: border != null ? BorderSide(color: border) : BorderSide.none,
      materialTapTargetSize: MaterialTapTargetSize.shrinkWrap,
      visualDensity: VisualDensity.compact,
      padding: const EdgeInsets.symmetric(horizontal: 4),
      labelPadding: const EdgeInsets.only(left: 4, right: 8),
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
                child: Chip(
                  label: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Text(kind,
                          overflow: TextOverflow.visible,
                          softWrap: false,
                          maxLines: 1,
                          textAlign: TextAlign.center,
                          style: TextStyle(fontSize: 11, color: fg)),
                    ],
                  ),
                  backgroundColor: bg,
                  side: BorderSide.none,
                  materialTapTargetSize: MaterialTapTargetSize.shrinkWrap,
                  visualDensity: VisualDensity.compact,
                  padding: EdgeInsets.zero,
                  labelPadding: const EdgeInsets.symmetric(horizontal: 4),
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

/// 单选筛选片 —— 官方 ChoiceChip（主题 chipTheme 统一压紧密度与配色）。
class Choice extends StatelessWidget {
  const Choice(this.text, {super.key, required this.selected, this.onTap});

  final String text;
  final bool selected;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    return ChoiceChip(
      label: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(text,
              overflow: TextOverflow.visible,
              softWrap: false,
              maxLines: 1),
        ],
      ),
      selected: selected,
      onSelected: onTap == null ? null : (_) => onTap!(),
      showCheckmark: false,
      visualDensity: VisualDensity.compact,
      materialTapTargetSize: MaterialTapTargetSize.shrinkWrap,
      padding: const EdgeInsets.symmetric(horizontal: 4),
      labelPadding: const EdgeInsets.symmetric(horizontal: 8),
      side: selected
          ? BorderSide.none
          : BorderSide(
              color: Theme.of(context).colorScheme.outlineVariant.withValues(alpha: 0.6)),
    );
  }
}

/// 筛选行：左边组名 + 右边官方 ChoiceChip 横排，窄屏横向滚动不折行不溢出。
///
/// 组名定宽与旧版一致（2.6 × 13），选项用 SingleChildScrollView 承载 ——
/// 官方 Chip 没有共享滑块，选中态由 ChoiceChip 自己按主题 secondaryContainer 呈现。
class FilterRow extends StatelessWidget {
  const FilterRow({super.key, required this.label, required this.children});

  final String label;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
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
        Expanded(
          child: SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: Row(
              children: [
                for (final c in children) ...[c, const SizedBox(width: 6)],
              ],
            ),
          ),
        ),
      ]),
    );
  }
}

/// 分段选择 —— 官方 `SegmentedButton<T>`，直接透传 ButtonSegment 与选中集合。
/// 主题 segmentedButtonTheme 统一胶囊形状与压紧密度。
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
    return SegmentedButton<T>(
      segments: segments,
      selected: selected,
      // 官方 SegmentedButton 点已选项会回调空集合；单选语义下忽略，避免调用方 v.first 抛异常。
      onSelectionChanged: (v) {
        if (v.isEmpty) return;
        onSelectionChanged(v);
      },
      showSelectedIcon: false,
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
