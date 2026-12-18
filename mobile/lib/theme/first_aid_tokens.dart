import 'package:material_ui/material_ui.dart';

/// 토스·닥터나우 계열 한국형 클린 네이티브 디자인 토큰 (ADR-34).
///
/// 화면의 90%를 순백(`#FFFFFF`)·쿨그레이(`#F2F4F6`)·딥 차콜(`#191F28`) 무채색으로 정돈하고,
/// 브랜드 포인트(`#3182F6`)와 119 시그널 레드(`#F04452`)만 절제해 사용합니다.
class FirstAidTokens {
  const FirstAidTokens._();

  static const String fontFamily = 'IBM Plex Sans KR';

  // Signal & Brand Colors (절제된 2포인트 체계)
  static const Color emergencyRed = Color(0xFFF04452);
  static const Color emergencyRedSoft = Color(0xFFFFEEF0);
  static const Color emergencyRedBorder = Color(0xFFFFD6DA);

  static const Color urgentAmber = Color(0xFFE67E00);
  static const Color urgentAmberSoft = Color(0xFFFFF4E5);
  static const Color urgentAmberBorder = Color(0xFFFFE0B2);

  static const Color safeTeal = Color(0xFF00A884);
  static const Color safeTealSoft = Color(0xFFE6F7F3);

  static const Color brandBlue = Color(0xFF3182F6);
  static const Color brandBlueSoft = Color(0xFFE8F3FF);

  // Clean Neutral Surfaces (테두리 대신 면 대비 중심)
  static const Color surfaceBg = Color(0xFFF2F4F6);
  static const Color surfaceCard = Color(0xFFFFFFFF);
  static const Color surfaceSubtle = Color(0xFFF2F4F6);
  static const Color borderDefault = Color(0xFFE5E8EB);

  // Toss-grade Charcoal Typography Scale
  static const Color textPrimary = Color(0xFF191F28);
  static const Color textSecondary = Color(0xFF4E5968);
  static const Color textMuted = Color(0xFF8B95A1);
  static const Color textInverse = Color(0xFFFFFFFF);

  // Spacing
  static const double spaceXs = 4;
  static const double spaceSm = 8;
  static const double spaceMd = 12;
  static const double spaceLg = 16;
  static const double spaceXl = 20;
  static const double space2Xl = 24;

  // Radius (넉넉한 네이티브 라운드)
  static const double radiusSm = 10;
  static const double radiusMd = 14;
  static const double radiusLg = 20;
  static const double radiusXl = 24;
  static const double radiusPill = 999;

  static ThemeData buildTheme() {
    final base = ThemeData(
      useMaterial3: true,
      fontFamily: fontFamily,
      scaffoldBackgroundColor: surfaceBg,
      splashFactory: InkRipple.splashFactory,
      colorScheme: const ColorScheme.light(
        primary: brandBlue,
        onPrimary: textInverse,
        secondary: safeTeal,
        onSecondary: textInverse,
        error: emergencyRed,
        onError: textInverse,
        surface: surfaceCard,
        onSurface: textPrimary,
        outline: borderDefault,
      ),
    );

    return base.copyWith(
      appBarTheme: const AppBarTheme(
        backgroundColor: surfaceCard,
        foregroundColor: textPrimary,
        elevation: 0,
        scrolledUnderElevation: 0,
        surfaceTintColor: Colors.transparent,
      ),
      dividerTheme: const DividerThemeData(
        color: borderDefault,
        thickness: 0.6,
        space: 1,
      ),
      snackBarTheme: SnackBarThemeData(
        behavior: SnackBarBehavior.floating,
        backgroundColor: textPrimary,
        contentTextStyle: const TextStyle(
          fontFamily: fontFamily,
          fontSize: 13.5,
          color: textInverse,
        ),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(radiusMd),
        ),
      ),
    );
  }
}
