/// 控制台主题 | MD3（Material You）谷歌风格
///
/// 与连接控制台(:8000)共用同一套配方 —— 视觉/组件/交互两个项目完全一致。
/// 色：种子色 → 全套 ColorScheme，走 Flutter 官方 `ColorScheme.fromSeed`
///     (`dynamicSchemeVariant: DynamicSchemeVariant.tonalSpot`)，与 Music / Nagigram 一致。
///     莫奈关闭/无种子时固定品牌种子 #8B5CF6（kBrandSeed）。
/// 形：卡片 20、对话框 28、字段 16、按钮=胶囊。
/// 字：全站只有五档 —— 11 辅助 / 13 正文 / 15 小标题·操作 / 18 页标题 / 24 大数字。
///     任何 Text 只能取档，别再发明第六种字号。
/// 动：cubic-bezier(.2,0,0,1) 进 200 / 出 100。
library;

import 'package:flutter/material.dart';

/// 默认品牌种子（莫奈关闭/无有效 seed 时用），与 Music / Nagigram 对齐。
const kBrandSeed = Color(0xFF8B5CF6);

enum MotionTier {
  standard('标准档'),
  expressive('表现力档');

  const MotionTier(this.label);
  final String label;
}

class Shape {
  static const scale = 1.0;
  static double get xs => 4 * scale;
  static double get sm => 8 * scale;
  static double get md => 12 * scale;
  static double get lg => 16 * scale;
  static double get xl => 20 * scale;
  static double get xxl => 28 * scale;
  static const pill = 999.0;
}

const motionStandard = Cubic(0.2, 0, 0, 1);
const motionSpring = Curves.easeOutBack;

Curve motionCurve(MotionTier t, {bool enter = true}) => t == MotionTier.expressive
    ? (enter ? motionSpring : Curves.easeInBack)
    : motionStandard;

Duration motionDuration(MotionTier t, {bool enter = true}) => t == MotionTier.expressive
    ? Duration(milliseconds: enter ? 350 : 180)
    : Duration(milliseconds: enter ? 200 : 100);

/// 一个种子色 → 浅/深两套官方 ColorScheme（tonalSpot，与 Music / Nagigram 一致）。
({ColorScheme light, ColorScheme dark}) seedSchemes(Color seed) => (
      light: ColorScheme.fromSeed(
        seedColor: seed,
        brightness: Brightness.light,
        dynamicSchemeVariant: DynamicSchemeVariant.tonalSpot,
      ),
      dark: ColorScheme.fromSeed(
        seedColor: seed,
        brightness: Brightness.dark,
        dynamicSchemeVariant: DynamicSchemeVariant.tonalSpot,
      ),
    );

ThemeData buildTheme({
  required Brightness brightness,
  Color? seed,
  MotionTier motion = MotionTier.standard,
}) {
  final effectiveSeed = seed ?? kBrandSeed;
  final scheme = (brightness == Brightness.dark
          ? seedSchemes(effectiveSeed).dark
          : seedSchemes(effectiveSeed).light);
  final surfaceLow = scheme.surfaceContainerLow;
  final surfaceHigh = scheme.surfaceContainerHigh;

  return ThemeData(
    useMaterial3: true,
    brightness: brightness,
    colorScheme: scheme,
    visualDensity: VisualDensity.standard,
    splashFactory: InkSparkle.splashFactory,
    scaffoldBackgroundColor: scheme.surface,
    // 字体交给系统：中文默认就是系统的 Noto/思源，不另绑字体文件。
    textTheme: _textTheme(scheme, brightness),

    // —— 导航：底栏 / 侧栏条 / 抽屉统一语义色（对齐 Music）——
    navigationBarTheme: NavigationBarThemeData(
      height: 68,
      backgroundColor: surfaceLow,
      indicatorColor: scheme.secondaryContainer,
      indicatorShape: const StadiumBorder(),
      labelBehavior: NavigationDestinationLabelBehavior.alwaysShow,
      labelTextStyle: WidgetStateProperty.resolveWith(
        (states) => TextStyle(
          fontSize: 12,
          fontWeight: FontWeight.w600,
          color: states.contains(WidgetState.selected)
              ? scheme.onSurface
              : scheme.onSurfaceVariant,
        ),
      ),
    ),
    navigationRailTheme: NavigationRailThemeData(
      backgroundColor: surfaceLow,
      indicatorColor: scheme.secondaryContainer,
      selectedIconTheme: IconThemeData(color: scheme.onSecondaryContainer),
      unselectedIconTheme: IconThemeData(color: scheme.onSurfaceVariant),
      selectedLabelTextStyle: TextStyle(
          color: scheme.onSurface, fontWeight: FontWeight.w700, fontSize: 13),
      unselectedLabelTextStyle:
          TextStyle(color: scheme.onSurfaceVariant, fontSize: 13),
      labelType: NavigationRailLabelType.all,
    ),
    navigationDrawerTheme: NavigationDrawerThemeData(
      backgroundColor: surfaceLow,
      indicatorColor: scheme.secondaryContainer,
      tileHeight: 52,
    ),

    // —— 卡片：无描边 tonal 卡，靠表面层级与留白分层（Music 口径）——
    cardTheme: CardThemeData(
      elevation: 0,
      surfaceTintColor: Colors.transparent,
      margin: EdgeInsets.zero,
      color: surfaceLow,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(Shape.xl)),
    ),
    dialogTheme: DialogThemeData(
      backgroundColor: surfaceHigh,
      surfaceTintColor: Colors.transparent,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(Shape.xxl)),
      titleTextStyle: TextStyle(
        fontSize: 24,
        fontWeight: FontWeight.w700,
        letterSpacing: 0,
        color: scheme.onSurface,
      ),
      contentTextStyle: TextStyle(
        fontSize: 13,
        fontWeight: FontWeight.w400,
        height: 1.5,
        color: scheme.onSurfaceVariant,
      ),
      actionsPadding: const EdgeInsets.fromLTRB(24, 0, 24, 16),
    ),
    bottomSheetTheme: BottomSheetThemeData(
      backgroundColor: surfaceHigh,
      surfaceTintColor: Colors.transparent,
      showDragHandle: true,
      shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.vertical(top: Radius.circular(Shape.xxl))),
    ),
    snackBarTheme: SnackBarThemeData(
      behavior: SnackBarBehavior.floating,
      elevation: 6,
      backgroundColor: scheme.inverseSurface,
      contentTextStyle: TextStyle(color: scheme.onInverseSurface, fontSize: 13),
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(Shape.sm)),
    ),
    popupMenuTheme: PopupMenuThemeData(
      color: surfaceHigh,
      surfaceTintColor: Colors.transparent,
      elevation: 3,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(Shape.lg)),
    ),
    menuTheme: MenuThemeData(
      style: MenuStyle(
        shape: WidgetStatePropertyAll(
          RoundedRectangleBorder(borderRadius: BorderRadius.circular(Shape.lg)),
        ),
      ),
    ),
    dividerTheme: DividerThemeData(
      color: scheme.outlineVariant.withValues(alpha: 0.45),
      space: 1,
      thickness: 1,
    ),

    // —— 分段按钮：胶囊外框 + 实底小胶囊（与 FilterRow 口径一致）——
    segmentedButtonTheme: SegmentedButtonThemeData(
      style: ButtonStyle(
        shape: WidgetStatePropertyAll(
          RoundedRectangleBorder(borderRadius: BorderRadius.circular(Shape.lg)),
        ),
        tapTargetSize: MaterialTapTargetSize.shrinkWrap,
        visualDensity: VisualDensity.compact,
        textStyle: WidgetStatePropertyAll(
            const TextStyle(fontSize: 13, fontWeight: FontWeight.w600)),
      ),
    ),
    chipTheme: ChipThemeData(
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(Shape.pill)),
      labelStyle: const TextStyle(fontSize: 13, fontWeight: FontWeight.w500),
      showCheckmark: false,
      // 压紧到与旧自绘药丸接近的密度；visualDensity / materialTapTargetSize
      // 由各 Chip 实例显式传（本 SDK 的 ChipThemeData 无这两项）。
      padding: const EdgeInsets.symmetric(horizontal: 4),
      labelPadding: const EdgeInsets.symmetric(horizontal: 8),
      backgroundColor: surfaceLow,
      selectedColor: scheme.secondaryContainer,
      side: BorderSide(color: scheme.outlineVariant.withValues(alpha: 0.6)),
    ),

    // —— 按钮：全胶囊 + ≥42dp 高 + w600（对齐 Music 桌面密度）——
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        minimumSize: const Size(64, 42),
        padding: const EdgeInsets.symmetric(horizontal: 16),
        shape: const StadiumBorder(),
        textStyle: const TextStyle(fontSize: 14, fontWeight: FontWeight.w600),
      ),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        minimumSize: const Size(64, 42),
        padding: const EdgeInsets.symmetric(horizontal: 16),
        shape: const StadiumBorder(),
        side: BorderSide(color: scheme.outline),
        foregroundColor: scheme.primary,
        textStyle: const TextStyle(fontSize: 14, fontWeight: FontWeight.w600),
      ),
    ),
    textButtonTheme: TextButtonThemeData(
      style: TextButton.styleFrom(
        minimumSize: const Size(48, 40),
        padding: const EdgeInsets.symmetric(horizontal: 12),
        foregroundColor: scheme.primary,
        textStyle: const TextStyle(fontSize: 14, fontWeight: FontWeight.w600),
      ),
    ),
    iconButtonTheme: IconButtonThemeData(
      style: IconButton.styleFrom(
        minimumSize: const Size(40, 40),
        foregroundColor: scheme.primary,
      ),
    ),

    // —— 开关：开=主色轨 + onPrimary 拇指，关=高容器轨 + outline 拇指 ——
    switchTheme: SwitchThemeData(
      thumbColor: WidgetStateProperty.resolveWith(
        (states) => states.contains(WidgetState.selected)
            ? scheme.onPrimary
            : scheme.outline,
      ),
      trackColor: WidgetStateProperty.resolveWith(
        (states) => states.contains(WidgetState.selected)
            ? scheme.primary
            : scheme.surfaceContainerHighest,
      ),
    ),

    // —— 字段：高容器底 + 圆角 22 + 无描边（Music 口径）——
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: surfaceHigh,
      contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
      border: OutlineInputBorder(
        borderRadius: BorderRadius.circular(22),
        borderSide: BorderSide.none,
      ),
      enabledBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(22),
        borderSide: BorderSide.none,
      ),
      focusedBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(22),
        borderSide: BorderSide(color: scheme.primary, width: 1.5),
      ),
      hintStyle: TextStyle(fontSize: 13, color: scheme.onSurfaceVariant),
      labelStyle: TextStyle(
          fontSize: 11, letterSpacing: 0.02, color: scheme.onSurfaceVariant),
      floatingLabelStyle: TextStyle(fontSize: 11, color: scheme.primary),
    ),

    pageTransitionsTheme: const PageTransitionsTheme(
      builders: {
        TargetPlatform.android: FadeUpwardsPageTransitionsBuilder(),
        TargetPlatform.iOS: FadeUpwardsPageTransitionsBuilder(),
        TargetPlatform.linux: FadeUpwardsPageTransitionsBuilder(),
        TargetPlatform.macOS: FadeUpwardsPageTransitionsBuilder(),
        TargetPlatform.windows: FadeUpwardsPageTransitionsBuilder(),
      },
    ),
  );
}

/// MD3 字阶（对齐 Music）：主/次文字靠 onSurface / onSurfaceVariant 分层，
/// 标题加粗、正文行高 1.45。
TextTheme _textTheme(ColorScheme s, Brightness brightness) {
  final t = brightness == Brightness.dark
      ? Typography.material2021().white
      : Typography.material2021().black;
  return t.copyWith(
    titleLarge: t.titleLarge?.copyWith(color: s.onSurface, fontWeight: FontWeight.w700),
    titleMedium: t.titleMedium?.copyWith(color: s.onSurface, fontWeight: FontWeight.w600),
    titleSmall: t.titleSmall?.copyWith(color: s.onSurface, fontWeight: FontWeight.w600),
    bodyLarge: t.bodyLarge?.copyWith(color: s.onSurface, height: 1.45),
    bodyMedium: t.bodyMedium?.copyWith(color: s.onSurface, height: 1.45),
    bodySmall: t.bodySmall?.copyWith(color: s.onSurfaceVariant, height: 1.4),
    labelLarge: t.labelLarge?.copyWith(color: s.onSurface, fontWeight: FontWeight.w600),
    labelMedium: t.labelMedium?.copyWith(color: s.onSurfaceVariant),
    labelSmall: t.labelSmall?.copyWith(color: s.onSurfaceVariant),
  );
}
