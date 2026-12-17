import 'package:material_ui/material_ui.dart';

/// 응급처치 AI 관리자 운영 콘솔 디자인 토큰 (FirstAidTokens 시맨틱 체계 공유).
class AdminTokens {
  AdminTokens._();

  static const Color sidebarBg = Color(0xFF0F172A);
  static const Color sidebarActive = Color(0xFF1E293B);
  static const Color sidebarText = Color(0xFFCBD5E1);
  static const Color sidebarTextActive = Color(0xFFFFFFFF);

  static const Color surfaceBg = Color(0xFFF8FAFC);
  static const Color surfaceCard = Color(0xFFFFFFFF);
  static const Color surfaceSubtle = Color(0xFFF1F5F9);
  static const Color borderDefault = Color(0xFFE2E8F0);

  static const Color textPrimary = Color(0xFF0F172A);
  static const Color textSecondary = Color(0xFF475569);
  static const Color textMuted = Color(0xFF64748B);
  static const Color textInverse = Color(0xFFFFFFFF);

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

  static const Color purpleAccent = Color(0xFF7C3AED);
  static const Color purpleSoft = Color(0xFFF5F3FF);

  static const String fontFamily = 'IBM Plex Sans KR';

  static ThemeData buildTheme() {
    return ThemeData(
      useMaterial3: true,
      fontFamily: fontFamily,
      scaffoldBackgroundColor: surfaceBg,
      colorScheme: ColorScheme.fromSeed(
        seedColor: brandBlue,
        primary: brandBlue,
        error: emergencyRed,
        surface: surfaceCard,
      ),
      cardTheme: CardThemeData(
        color: surfaceCard,
        elevation: 0,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(14),
          side: const BorderSide(color: borderDefault),
        ),
      ),
    );
  }
}
