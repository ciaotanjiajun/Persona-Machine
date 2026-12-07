/// 控制台共享零件 | 概览大数字、键值网格、状态药丸、空状态、日志行
///
/// 与连接控制台(:8000)共用同一套组件 —— 视觉/组件/交互两个项目完全一致。
library;

import 'package:flutter/material.dart';

import '主题.dart';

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

  /// 一格：标签（贴内容）+ 值（右对齐收尾，截断了点/悬停看 tooltip）。
  Widget _cell(List<String> p, ColorScheme s) {
    final tip = p.length > 2 && p[2].isNotEmpty ? p[2] : '';
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
      decoration: BoxDecoration(
        color: s.surfaceContainerHighest,
        borderRadius: BorderRadius.circular(12),
      ),
      child: Row(
        children: [
          // 标签固定一列宽、值紧跟其后左对齐 —— 值不再被顶到格子最右边。
          // 宽屏卡片一格 400+ 宽时，「标签 …… 值」那种靠右收尾看着像两段断开的字。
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

class ListRow extends StatelessWidget {
  const ListRow({super.key, required this.label, required this.value});

  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    final s = Theme.of(context).colorScheme;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 9),
      decoration: BoxDecoration(
        color: s.surfaceContainer,
        borderRadius: BorderRadius.circular(Shape.md),
      ),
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

class StatusPill extends StatelessWidget {
  const StatusPill(this.text, {super.key, this.level = ''});

  final String text;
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
        borderRadius: BorderRadius.circular(Shape.sm),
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

class CardBox extends StatelessWidget {
  const CardBox({super.key, required this.title, this.actions, required this.children, this.foot});

  final String title;
  final List<Widget>? actions;
  final List<Widget> children;
  final Widget? foot;

  @override
  Widget build(BuildContext context) {
    final s = Theme.of(context).colorScheme;
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 16),
      decoration: BoxDecoration(
        color: s.surfaceContainer,
        borderRadius: BorderRadius.circular(Shape.xl),
        border: Border.all(color: s.outlineVariant.withValues(alpha: 0.4)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Text(title,
                  style: const TextStyle(
                      fontSize: 15, fontWeight: FontWeight.w500, height: 1.4)),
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
            Text(time.length >= 19 ? time.substring(11, 19) : time,
                style: TextStyle(
                  fontSize: 11,
                  fontFamily: 'monospace',
                  color: s.outline,
                  fontFeatures: const [FontFeature.tabularFigures()],
                )),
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

/// 筛选芯片 | M3 的「筛选」控件就是芯片（md-filter-chip）。
///
/// 老面板日志页的 平台 / 来源 / 筛选 三行用的是 md-chip-set + md-filter-chip，
/// 这里换成 Flutter 的 FilterChip 并钉死：
///   · 定高 36 —— 选中换底色不换高度；
///   · 选中是实底（secondaryContainer），M3 里不是打勾；
///   · 不用原生 SegmentedButton —— 它按 intrinsic 量宽，web 中文字体后加载
///     / 窗口一缩，段宽就跳。
class Choice extends StatelessWidget {
  const Choice(this.text, {super.key, required this.selected, this.onTap});

  final String text;
  final bool selected;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      height: 36,
      child: FilterChip(
        label: Text(text),
        labelStyle: const TextStyle(fontSize: 13),
        showCheckmark: false,
        selected: selected,
        onSelected: onTap == null ? null : (_) => onTap!(),
        visualDensity: VisualDensity.compact,
        materialTapTargetSize: MaterialTapTargetSize.shrinkWrap,
      ),
    );
  }
}

class FilterRow extends StatelessWidget {
  const FilterRow({super.key, required this.label, required this.children});

  final String label;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    final s = Theme.of(context).colorScheme;
    // 老面板 .logrow 那一套：一组筛选一行，定高 44，挤了横向滚 ——
    // 不换行、不折行，点任何一颗钮，别人的位置一个像素都不动。
    return SizedBox(
      height: 44,
      child: SingleChildScrollView(
        scrollDirection: Axis.horizontal,
        child: Row(
          children: [
            SizedBox(
              width: 2.6 * 13,
              child: Text(label,
                  style: TextStyle(
                      fontSize: 13, height: 1.3, color: s.onSurfaceVariant)),
            ),
            const SizedBox(width: 8),
            for (final c in children) ...[c, const SizedBox(width: 8)],
          ],
        ),
      ),
    );
  }
}

/// 分段按钮 | 自绘等宽胶囊，换选中/缩放窗口/字体加载都不许变宽。
///
/// 不用原生 SegmentedButton：它按 intrinsic 量宽，还会被父约束
/// `maxWidth/段数` 压扁 —— 选中态、web 中文字体后加载、窗口一缩，段宽就跳。
/// 这里外层钉死 `段宽×段数`、每格 SizedBox 紧宽，对勾槽每段都留着
/// （不选中画透明对勾），选中只换底色和对勾颜色。
///
/// 段宽按字数估（CJK 1em / 西文 0.6em），不用 TextPainter ——
/// web 上同一段文字字体没加载完能量出两个宽度，一交互就变。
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

  /// 按字数估宽（title 档 15px）：CJK 全宽 15，西文/数字约 9.2。
  static double _estTextW(String s, double scale) {
    var w = 0.0;
    for (final r in s.runes) {
      w += r >= 0x2E80 ? 15.0 : 9.2;
    }
    return w * scale;
  }

  @override
  Widget build(BuildContext context) {
    final cs = Theme.of(context).colorScheme;
    final scale = MediaQuery.textScalerOf(context).scale(15) / 15;
    var maxTextW = 0.0;
    for (final s in segments) {
      final lab = s.label;
      if (lab is Text && lab.data != null) {
        final w = _estTextW(lab.data!, scale);
        if (w > maxTextW) maxTextW = w;
      }
    }
    // 对勾 18 + 间隙 4 + 左右内边距 12×2 + 呼吸 2
    final segW = maxTextW + 48.0;

    return DecoratedBox(
      decoration: BoxDecoration(
        border: Border.all(color: cs.outline),
        borderRadius: BorderRadius.circular(20),
      ),
      child: SizedBox(
        width: segW * segments.length,
        height: 40,
        child: Row(
          children: [
            for (var i = 0; i < segments.length; i++)
              SizedBox(
                width: segW,
                height: 40,
                child: _SegCell<T>(
                  seg: segments[i],
                  selected: selected.contains(segments[i].value),
                  showDiv: i < segments.length - 1,
                  onTap: segments[i].enabled
                      ? () => onSelectionChanged({segments[i].value})
                      : null,
                ),
              ),
          ],
        ),
      ),
    );
  }
}

class _SegCell<T> extends StatelessWidget {
  const _SegCell({
    required this.seg,
    required this.selected,
    required this.showDiv,
    required this.onTap,
  });

  final ButtonSegment<T> seg;
  final bool selected;
  final bool showDiv;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final cs = Theme.of(context).colorScheme;
    final onSel = cs.onSecondaryContainer;
    final onUn = seg.enabled ? cs.onSurface : cs.onSurface.withValues(alpha: 0.38);
    final label = seg.label;
    Widget cell = DecoratedBox(
      decoration: BoxDecoration(
        color: selected ? cs.secondaryContainer : null,
        border: Border(
          right: showDiv ? BorderSide(color: cs.outline) : BorderSide.none,
        ),
      ),
      child: Center(
        child: label == null
            ? (seg.icon ?? const SizedBox.shrink())
            : Padding(
                padding: const EdgeInsets.symmetric(horizontal: 12),
                child: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Icon(Icons.check,
                        size: 18, color: selected ? onSel : Colors.transparent),
                    const SizedBox(width: 4),
                    DefaultTextStyle(
                      style: TextStyle(
                        fontSize: 15,
                        fontWeight: FontWeight.w500,
                        height: 1.2,
                        color: selected ? onSel : onUn,
                      ),
                      child: label,
                    ),
                  ],
                ),
              ),
      ),
    );
    if (onTap != null) {
      cell = Material(
        type: MaterialType.transparency,
        child: InkWell(onTap: onTap, child: cell),
      );
    }
    if (seg.tooltip != null) {
      cell = Tooltip(message: seg.tooltip!, child: cell);
    }
    return Semantics(
      selected: selected,
      button: true,
      enabled: seg.enabled,
      child: cell,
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
