import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:persona_machine_console/theme.dart';
import 'package:persona_machine_console/widgets.dart';

void main() {
  test('MD3 主题能建出来', () {
    final theme = buildTheme(brightness: Brightness.light);
    expect(theme.cardTheme.shape, isNotNull);
    expect(theme.dialogTheme.shape, isNotNull);
  });

  test('kBrandSeed 是品牌紫 #8B5CF6', () {
    expect(kBrandSeed, const Color(0xFF8B5CF6));
  });

  test('默认浅/深色 colorScheme 等于官方 fromSeed(#8B5CF6, tonalSpot)', () {
    for (final brightness in Brightness.values) {
      final expected = ColorScheme.fromSeed(
        seedColor: kBrandSeed,
        brightness: brightness,
        dynamicSchemeVariant: DynamicSchemeVariant.tonalSpot,
      );
      expect(buildTheme(brightness: brightness).colorScheme, expected);
      final schemes = seedSchemes(kBrandSeed);
      expect(brightness == Brightness.dark ? schemes.dark : schemes.light, expected);
    }
  });

  test('自定义 seed 同样走官方 fromSeed(tonalSpot)', () {
    const custom = Color(0xFF3B82F6);
    for (final brightness in Brightness.values) {
      final expected = ColorScheme.fromSeed(
        seedColor: custom,
        brightness: brightness,
        dynamicSchemeVariant: DynamicSchemeVariant.tonalSpot,
      );
      expect(buildTheme(brightness: brightness, seed: custom).colorScheme, expected);
      final schemes = seedSchemes(custom);
      expect(brightness == Brightness.dark ? schemes.dark : schemes.light, expected);
    }
  });

  testWidgets('Seg 分段按钮：按内容收缩不压线，切选中宽度不变', (tester) async {
    // Seg/_CapBar 是 shrink-wrap 胶囊栏（不等宽，见 件.dart）：
    // 总宽 = 外框左右 padding 3+3 + 边框 1+1 + 每项（文字 + 左右 padding 12+12）。
    const labels = ['全部', 'QQ', '哔哩哔哩', '抖音'];
    String? tapped;
    Widget build(String sel) => MaterialApp(
          home: Scaffold(
            body: Seg<String>(
              segments: [
                for (final l in labels)
                  ButtonSegment(value: l, label: Text(l)),
              ],
              selected: {sel},
              onSelectionChanged: (v) => tapped = v.first,
            ),
          ),
        );

    await tester.pumpWidget(build('全部'));
    final w0 = tester.getSize(find.byType(Seg<String>)).width;

    double textWidth(String s) {
      final tp = TextPainter(
        text: TextSpan(text: s, style: const TextStyle(fontSize: 13, fontWeight: FontWeight.w500)),
        textDirection: TextDirection.ltr,
      )..layout();
      return tp.width;
    }

    final expected = 8.0 + labels.fold<double>(0, (sum, l) => sum + textWidth(l) + 24);
    expect(w0, closeTo(expected, 2.0),
        reason: '胶囊栏应 shrink-wrap 到各选项文字宽度 + 内边距，不拉伸、不压线');

    // 换选中项宽度必须钉死
    for (final sel in labels) {
      await tester.pumpWidget(build(sel));
      expect(tester.getSize(find.byType(Seg<String>)).width, w0,
          reason: '切换选中后整条宽度不能变');
    }

    // 点选能正确回调
    await tester.tap(find.text('抖音'));
    expect(tapped, '抖音');
  });
}
