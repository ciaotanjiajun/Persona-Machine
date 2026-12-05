import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:persona_machine_console/主题.dart';
import 'package:persona_machine_console/件.dart';

void main() {
  test('M3E / MD3 两档主题都能建出来', () {
    for (final tier in ColorTier.values) {
      final theme = buildTheme(brightness: Brightness.light, tier: tier);
      expect(theme.cardTheme.shape, isNotNull);
      expect(theme.dialogTheme.shape, isNotNull);
    }
  });

  testWidgets('Seg 分段按钮：等宽不压线，切选中宽度不变', (tester) async {
    Widget build(String sel) => MaterialApp(
          home: Scaffold(
            body: Seg<String>(
              segments: const [
                ButtonSegment(value: '全部', label: Text('全部')),
                ButtonSegment(value: 'QQ', label: Text('QQ')),
                ButtonSegment(value: '哔哩哔哩', label: Text('哔哩哔哩')),
                ButtonSegment(value: '抖音', label: Text('抖音')),
              ],
              selected: {sel},
              onSelectionChanged: (_) {},
            ),
          ),
        );

    await tester.pumpWidget(build('全部'));
    final w0 = tester.getSize(find.byType(Seg<String>)).width;

    final tp = TextPainter(
      text: const TextSpan(text: '哔哩哔哩', style: TextStyle(fontSize: 14)),
      textDirection: TextDirection.ltr,
    )..layout();
    // 对勾 18 + 间隙 4 + 左右内边距 24 = 46，允许估宽微差
    expect(w0 / 4, greaterThanOrEqualTo(tp.width + 40),
        reason: '每段应塞得下「对勾+哔哩哔哩+内边距」');
    expect(w0 / 4, lessThan(tp.width + 80));

    // 换选中项宽度必须钉死
    await tester.pumpWidget(build('哔哩哔哩'));
    expect(tester.getSize(find.byType(Seg<String>)).width, w0,
        reason: '切换选中后整条宽度不能变');
    await tester.pumpWidget(build('QQ'));
    expect(tester.getSize(find.byType(Seg<String>)).width, w0);
    await tester.pumpWidget(build('抖音'));
    expect(tester.getSize(find.byType(Seg<String>)).width, w0);
  });
}
