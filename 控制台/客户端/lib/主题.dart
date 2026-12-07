/// 控制台主题 | M3E + MD3 谷歌风格
///
/// 与连接控制台(:8000)共用同一套配方 —— 视觉/组件/交互两个项目完全一致。
/// 色：种子色 → 全套 ColorScheme，走 flex_seed_scheme（PiliPlus 同款做法）。
///     变体两档：`expressive`（M3E）/ `tonalSpot`（MD3 基线）。默认 M3E。
/// 形：卡片 20、对话框 28、字段 16、按钮=胶囊。
/// 字：全站只有五档 —— 11 辅助 / 13 正文 / 15 小标题·操作 / 18 页标题 / 24 大数字。
///     任何 Text 只能取档，别再发明第六种字号。
/// 动：cubic-bezier(.2,0,0,1) 进 200 / 出 100。
library;

import 'package:flex_seed_scheme/flex_seed_scheme.dart';
import 'package:flutter/material.dart';

enum ColorTier {
  expressive('M3E 表现力', FlexSchemeVariant.expressive),
  baseline('MD3 基线', FlexSchemeVariant.tonalSpot);

  const ColorTier(this.label, this.variant);
  final String label;
  final FlexSchemeVariant variant;
}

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

({ColorScheme light, ColorScheme dark}) seedSchemes(Color seed, ColorTier tier) => (
      light: SeedColorScheme.fromSeeds(primaryKey: seed, variant: tier.variant),
      dark: SeedColorScheme.fromSeeds(
        primaryKey: seed,
        variant: tier.variant,
        brightness: Brightness.dark,
      ),
    );

ThemeData buildTheme({
  required Brightness brightness,
  Color? seed,
  ColorTier tier = ColorTier.expressive,
  MotionTier motion = MotionTier.standard,
}) {
  final effectiveSeed = seed ?? const Color(0xFF6750A4);
  final scheme = brightness == Brightness.dark
      ? SeedColorScheme.fromSeeds(
          primaryKey: effectiveSeed, variant: tier.variant, brightness: Brightness.dark)
      : SeedColorScheme.fromSeeds(primaryKey: effectiveSeed, variant: tier.variant);

  return ThemeData(
    useMaterial3: true,
    colorScheme: scheme,
    visualDensity: VisualDensity.standard,
    splashFactory: InkSparkle.splashFactory,
    cardTheme: CardThemeData(
      elevation: 0,
      margin: EdgeInsets.zero,
      color: scheme.surfaceContainerLow,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(Shape.xl),
        side: BorderSide(color: scheme.outlineVariant.withValues(alpha: 0.4)),
      ),
    ),
    dialogTheme: DialogThemeData(
      backgroundColor: scheme.surfaceContainerHigh,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(Shape.xxl)),
      titleTextStyle: TextStyle(
        fontSize: 24,
        fontWeight: FontWeight.w500,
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
      backgroundColor: scheme.surfaceContainerHigh,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(Shape.xxl)),
      ),
    ),
    snackBarTheme: SnackBarThemeData(
      behavior: SnackBarBehavior.floating,
      elevation: 6,
      backgroundColor: scheme.inverseSurface,
      contentTextStyle: TextStyle(color: scheme.onInverseSurface, fontSize: 13),
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(Shape.sm)),
    ),
    popupMenuTheme: PopupMenuThemeData(
      color: scheme.surfaceContainer,
      elevation: 3,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(Shape.md)),
    ),
    menuTheme: MenuThemeData(
      style: MenuStyle(
        shape: WidgetStatePropertyAll(
          RoundedRectangleBorder(borderRadius: BorderRadius.circular(Shape.md)),
        ),
      ),
    ),
    segmentedButtonTheme: SegmentedButtonThemeData(
      style: ButtonStyle(
        // 胶囊导航：整条圆角胶囊，每段也是圆角（选中不显方框）
        shape: WidgetStatePropertyAll(
          RoundedRectangleBorder(borderRadius: BorderRadius.circular(Shape.lg)),
        ),
        // 段与段之间 0，靠边框分隔；整体 36 高，跟筛选芯片对齐
        tapTargetSize: MaterialTapTargetSize.shrinkWrap,
        visualDensity: VisualDensity.compact,
        textStyle: WidgetStatePropertyAll(
            const TextStyle(fontSize: 13, fontWeight: FontWeight.w500)),
      ),
    ),
    chipTheme: ChipThemeData(
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(Shape.pill)),
      labelStyle: const TextStyle(fontSize: 13),
      showCheckmark: false,
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        minimumSize: const Size(0, 40),
        padding: const EdgeInsets.symmetric(horizontal: 16),
        shape: const StadiumBorder(),
        textStyle: const TextStyle(fontSize: 15, fontWeight: FontWeight.w500),
      ),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        minimumSize: const Size(0, 40),
        padding: const EdgeInsets.symmetric(horizontal: 16),
        shape: const StadiumBorder(),
        side: BorderSide(color: scheme.outline),
        foregroundColor: scheme.primary,
        textStyle: const TextStyle(fontSize: 15, fontWeight: FontWeight.w500),
      ),
    ),
    textButtonTheme: TextButtonThemeData(
      style: TextButton.styleFrom(
        minimumSize: const Size(0, 40),
        padding: const EdgeInsets.symmetric(horizontal: 12),
        foregroundColor: scheme.primary,
        textStyle: const TextStyle(fontSize: 15, fontWeight: FontWeight.w500),
      ),
    ),
    iconButtonTheme: IconButtonThemeData(
      style: IconButton.styleFrom(foregroundColor: scheme.primary),
    ),
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: scheme.surfaceContainer,
      contentPadding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
      border: OutlineInputBorder(
        borderRadius: BorderRadius.circular(Shape.lg),
        borderSide: BorderSide(color: scheme.outlineVariant),
      ),
      enabledBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(Shape.lg),
        borderSide: BorderSide(color: scheme.outlineVariant),
      ),
      focusedBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(Shape.lg),
        borderSide: BorderSide(color: scheme.primary, width: 1.5),
      ),
      hintStyle: TextStyle(fontSize: 13, color: scheme.outline),
      labelStyle: TextStyle(
          fontSize: 11, letterSpacing: 0.02, color: scheme.onSurfaceVariant),
      floatingLabelStyle: TextStyle(fontSize: 11, color: scheme.primary),
    ),
    textTheme: Typography.material2021().black.apply(
          bodyColor: scheme.onSurface,
          displayColor: scheme.onSurface,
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
