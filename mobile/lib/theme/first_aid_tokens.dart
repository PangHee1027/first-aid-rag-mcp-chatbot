import 'package:material_ui/material_ui.dart';

/// Figma `FirstAid Tokens` (`docs/design/first_aid_tokens.json`) 1:1 Flutter 구현.
class FirstAidTokens {
  const FirstAidTokens._();

  static const String fontFamily = 'IBM Plex Sans KR';

  // Semantic Colors
  static const Color emergencyRed = Color(0xFFDC2626);
  static const Color emergencyRedSoft = Color(0xFFFEF2F2);
  static const Color emergencyRedBorder = Color(0xFFFECACA);

  static const Color urgentAmber = Color(0xFFD97706);
  static const Color urgentAmberSoft = Color(0xFFFFFBEB);
  static const Color urgentAmberBorder = Color(0xFFFDE68A);

  static const Color safeTeal = Color(0xFF0D9488);
  static const Color safeTealSoft = Color(0xFFF0FDFA);

  static const Color brandBlue = Color(0xFF2563EB);
  static const Color brandBlueSoft = Color(0xFFEFF6FF);

  static const Color surfaceBg = Color(0xFFF8FAFC);
  static const Color surfaceCard = Color(0xFFFFFFFF);
  static const Color surfaceSubtle = Color(0xFFF1F5F9);
  static const Color borderDefault = Color(0xFFE2E8F0);

  static const Color textPrimary = Color(0xFF0F172A);
  static const Color textSecondary = Color(0xFF475569);
  static const Color textMuted = Color(0xFF64748B);
  static const Color textInverse = Color(0xFFFFFFFF);

  // Spacing
  static const double spaceXs = 4;
  static const double spaceSm = 8;
  static const double spaceMd = 12;
  static const double spaceLg = 16;
  static const double spaceXl = 20;

  // Radius
  static const double radiusSm = 8;
  static const double radiusMd = 12;
  static const double radiusLg = 16;
  static const double radiusPill = 999;

  static ThemeData buildTheme() {
    final base = ThemeData(
      useMaterial3: true,
      fontFamily: fontFamily,
      scaffoldBackgroundColor: surfaceBg,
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
      navigationBarTheme: NavigationBarThemeData(
        backgroundColor: surfaceCard,
        surfaceTintColor: Colors.transparent,
        indicatorColor: brandBlueSoft,
        labelTextStyle: WidgetStateProperty.resolveWith((states) {
          final selected = states.contains(WidgetState.selected);
          return TextStyle(
            fontFamily: fontFamily,
            fontSize: 11,
            fontWeight: selected ? FontWeight.w700 : FontWeight.w500,
            color: selected ? brandBlue : textMuted,
          );
        }),
        iconTheme: WidgetStateProperty.resolveWith((states) {
          final selected = states.contains(WidgetState.selected);
          return IconThemeData(
            size: 22,
            color: selected ? brandBlue : textMuted,
          );
        }),
      ),
    );
  }
}
