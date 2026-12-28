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

  testWidgets('Seg 走官方 SegmentedButton：按内容收缩、切选中宽度不变、点已选项不回调空集合',
      (tester) async {
    const labels = ['全部', 'QQ', '哔哩哔哩', '抖音'];
    final tapped = <String>[];
    Widget build(String sel) => MaterialApp(
          theme: buildTheme(brightness: Brightness.light),
          home: Scaffold(
            body: Seg<String>(
              segments: [
                for (final l in labels)
                  ButtonSegment(value: l, label: Text(l)),
              ],
              selected: {sel},
              onSelectionChanged: (v) {
                if (v.isEmpty) return;
                tapped.add(v.first);
              },
            ),
          ),
        );

    await tester.pumpWidget(build('全部'));
    expect(find.byType(SegmentedButton<String>), findsOneWidget);
    expect(find.byType(ChoiceChip), findsNothing);
    final w0 = tester.getSize(find.byType(SegmentedButton<String>)).width;
    expect(w0, lessThan(600), reason: '分段按钮按内容收缩，不铺满整屏');

    // 换选中项宽度必须钉死
    for (final sel in labels) {
      await tester.pumpWidget(build(sel));
      expect(tester.getSize(find.byType(SegmentedButton<String>)).width, w0,
          reason: '切换选中后整条宽度不能变');
    }

    // 点选能正确回调（先回到「全部」，避免点到已选项触发空集合保护）
    await tester.pumpWidget(build('全部'));
    await tester.tap(find.text('抖音'));
    expect(tapped, ['抖音']);
  });

  testWidgets('Seg 包装层拦掉官方 SegmentedButton 的空集合回调', (tester) async {
    var called = 0;
    await tester.pumpWidget(MaterialApp(
      theme: buildTheme(brightness: Brightness.light),
      home: Scaffold(
        body: Seg<String>(
          segments: const [
            ButtonSegment(value: 'A', label: Text('A')),
            ButtonSegment(value: 'B', label: Text('B')),
          ],
          selected: const {'A'},
          onSelectionChanged: (_) => called++,
        ),
      ),
    ));

    // 点已选中的 A：官方 SegmentedButton 会回传空集合，包装层必须拦掉。
    await tester.tap(find.text('A'));
    expect(called, 0);

    await tester.tap(find.text('B'));
    expect(called, 1);
  });

  testWidgets('窄屏 320dp 浅/深色 + 1.3 倍字体无 overflow', (tester) async {
    for (final brightness in Brightness.values) {
      for (final scale in [1.0, 1.3]) {
        await tester.pumpWidget(MediaQuery(
          data: MediaQueryData(
            size: const Size(320, 640),
            textScaler: TextScaler.linear(scale),
          ),
          child: MaterialApp(
            theme: buildTheme(brightness: brightness),
            home: Scaffold(
              body: SingleChildScrollView(
                child: Column(
                  children: [
                    BigNumberCard(label: '人格', value: '伊蕾娜'),
                    CardBox(
                      title: '概况',
                      children: [ListRow(label: '版本', value: '1.0.0')],
                    ),
                    StatusPill('正常', level: 'ok'),
                    FilterRow(label: '筛选', children: [
                      Choice('全部', selected: true, onTap: () {}),
                      Choice('QQ', selected: false, onTap: () {}),
                      Choice('哔哩哔哩', selected: false, onTap: () {}),
                      Choice('抖音', selected: false, onTap: () {}),
                    ]),
                    Seg<String>(
                      segments: const [
                        ButtonSegment(value: '全部', label: Text('全部')),
                        ButtonSegment(value: 'QQ', label: Text('QQ')),
                      ],
                      selected: const {'全部'},
                      onSelectionChanged: (_) {},
                    ),
                  ],
                ),
              ),
            ),
          ),
        ));
        expect(tester.takeException(), isNull,
            reason: '$brightness / $scale 倍字体下不应有 overflow');
      }
    }
  });
}
