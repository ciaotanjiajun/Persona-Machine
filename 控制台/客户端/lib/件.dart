/// 控制台共享零件 | 概览大数字、键值网格、状态药丸、空状态、日志行
///
/// 与连接控制台(:8000)共用同一套组件 —— 视觉/组件/交互两个项目完全一致。
library;

import 'package:flutter/material.dart';

import '主题.dart';

class BigNumberCard extends StatelessWidget {
  const BigNumberCard({super.key, required this.label, required this.value, this.sub});

  final String label;
  final String value;
  final String? sub;

  @override
  Widget build(BuildContext context) {
    final s = Theme.of(context).colorScheme;
    return Container(
      padding: const EdgeInsets.fromLTRB(16, 12, 16, 14),
      decoration: BoxDecoration(
        color: s.surfaceContainer,
        borderRadius: BorderRadius.circular(Shape.lg),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(label,
              style: TextStyle(
                fontSize: 12,
                fontWeight: FontWeight.w500,
                letterSpacing: 0.03,
                color: s.onSurfaceVariant,
              )),
          const SizedBox(height: 1),
          Text(value,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(
                fontSize: 28,
                fontWeight: FontWeight.w500,
                letterSpacing: -0.015,
                height: 1.25,
                fontFeatures: const [FontFeature.tabularFigures()],
                color: s.onSurface,
              )),
          if ((sub ?? '').isNotEmpty) ...[
            const SizedBox(height: 1),
            Text(sub!,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(
                  fontSize: 12,
                  color: s.onSurfaceVariant,
                  fontFeatures: const [FontFeature.tabularFigures()],
                )),
          ],
        ],
      ),
    );
  }
}

class KvGrid extends StatelessWidget {
  const KvGrid({super.key, required this.pairs});

  final List<List<String>> pairs;

  @override
  Widget build(BuildContext context) {
    final s = Theme.of(context).colorScheme;
    final clean = pairs.where((p) => p[1].isNotEmpty).toList();
    return Padding(
      padding: const EdgeInsets.only(left: 42, top: 9),
      child: GridView.count(
        crossAxisCount: 2,
        childAspectRatio: 6.2,
        mainAxisSpacing: 8,
        crossAxisSpacing: 10,
        shrinkWrap: true,
        physics: const NeverScrollableScrollPhysics(),
        children: [
          // 每对裹一层圆角底色小块：两列并排时值不再贴着下一列的标签，
          // 边界一眼分得开（之前 active 子状态/521366 内存 糊成一片就是这个原因）。
          for (final p in clean)
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
              decoration: BoxDecoration(
                color: s.surfaceContainerHighest,
                borderRadius: BorderRadius.circular(12),
              ),
              child: Row(
                children: [
                  SizedBox(
                    width: 4 * 13.0,
                    child: Text(p[0],
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(
                            fontSize: 12.5, color: s.onSurfaceVariant, height: 1.3)),
                  ),
                  Expanded(
                    child: Tooltip(
                      message: p.length > 2 && p[2].isNotEmpty ? p[2] : '',
                      triggerMode: p.length > 2 && p[2].isNotEmpty
                          ? TooltipTriggerMode.tap
                          : TooltipTriggerMode.manual,
                      child: Text(p[1],
                          textAlign: TextAlign.right,
                          maxLines: 1,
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
          Text(label, style: TextStyle(fontSize: 12.5, color: s.onSurfaceVariant)),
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
                fontSize: 12,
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
                style: TextStyle(fontSize: 14, color: s.onSurfaceVariant)),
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
      padding: const EdgeInsets.symmetric(horizontal: 22, vertical: 20),
      decoration: BoxDecoration(
        color: s.surfaceContainerLow,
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
                      fontSize: 16, fontWeight: FontWeight.w500, height: 1.4)),
              const SizedBox(width: 10),
              const Spacer(),
              ...?actions,
            ],
          ),
          const SizedBox(height: 16),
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
                  fontSize: 11.5,
                  fontFamily: 'monospace',
                  color: s.outline,
                  fontFeatures: const [FontFeature.tabularFigures()],
                )),
          if (time.isNotEmpty) const SizedBox(width: 10),
          if (tag.isNotEmpty) ...[
            Text(tag,
                style: TextStyle(
                    fontSize: 12.5, fontWeight: FontWeight.w500, color: tagColor)),
            const SizedBox(width: 6),
          ],
          Expanded(
            child: Text(text,
                style: TextStyle(
                  fontSize: 12.5,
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
                  fontSize: 11.5,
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
                style: TextStyle(fontSize: 12.5, height: 1.55, color: s.onSurface)),
          ),
        ],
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
    return Padding(
      padding: const EdgeInsets.only(top: 12),
      child: Wrap(
        spacing: 8,
        runSpacing: 8,
        crossAxisAlignment: WrapCrossAlignment.center,
        children: [
          SizedBox(
            width: 2.6 * 12.5,
            child: Text(label,
                style:
                    TextStyle(fontSize: 12.5, height: 1.3, color: s.onSurfaceVariant)),
          ),
          ...children,
        ],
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

  /// 按字数估宽（labelLarge 约 14px）：CJK 全宽 14，西文/数字约 8.5。
  static double _estTextW(String s, double scale) {
    var w = 0.0;
    for (final r in s.runes) {
      w += r >= 0x2E80 ? 14.0 : 8.5;
    }
    return w * scale;
  }

  @override
  Widget build(BuildContext context) {
    final cs = Theme.of(context).colorScheme;
    final scale = MediaQuery.textScalerOf(context).scale(14) / 14;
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
                        fontSize: 14,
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
