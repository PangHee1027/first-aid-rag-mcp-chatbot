import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import 'screens/chat_screen.dart';
import 'screens/facilities_screen.dart';
import 'screens/home_screen.dart';
import 'screens/splash_screen.dart';
import 'services/api_client.dart';
import 'services/history_store.dart';
import 'services/photo_service.dart';
import 'services/voice_service.dart';
import 'theme/first_aid_tokens.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  await SystemChrome.setPreferredOrientations([
    DeviceOrientation.portraitUp,
  ]);
  runApp(const FirstAidApp());
}

/// 질병관리청 공식 25종 RAG + MCP 응급처치 Flutter 모바일 앱.
class FirstAidApp extends StatelessWidget {
  const FirstAidApp({
    super.key,
    this.apiClient,
    this.voiceController,
    this.photoPickerController,
    this.historyStore,
    this.showSplash = true,
    this.enableMapTiles = true,
  });

  final FirstAidApiClient? apiClient;
  final VoiceController? voiceController;
  final PhotoPickerController? photoPickerController;
  final ChatHistoryStore? historyStore;
  final bool showSplash;
  final bool enableMapTiles;

  @override
  Widget build(BuildContext context) {
    final resolvedClient = apiClient ?? FirstAidApiClient();
    Widget buildShell(BuildContext _) => FirstAidMainShell(
          apiClient: resolvedClient,
          voiceController: voiceController,
          photoPickerController: photoPickerController,
          historyStore: historyStore,
          enableMapTiles: enableMapTiles,
        );

    return MaterialApp(
      title: '응급처치 AI 어시스턴트',
      debugShowCheckedModeBanner: false,
      theme: FirstAidTokens.buildTheme(),
      home: showSplash
          ? SplashScreen(nextBuilder: buildShell)
          : buildShell(context),
    );
  }
}

/// 핵심 3탭 모바일 셸 (`AI 상담` · `119 홈` · `응급실·AED`, ADR-21).
class FirstAidMainShell extends StatefulWidget {
  const FirstAidMainShell({
    super.key,
    required this.apiClient,
    this.voiceController,
    this.photoPickerController,
    this.historyStore,
    this.enableMapTiles = true,
  });

  final FirstAidApiClient apiClient;
  final VoiceController? voiceController;
  final PhotoPickerController? photoPickerController;
  final ChatHistoryStore? historyStore;
  final bool enableMapTiles;

  @override
  State<FirstAidMainShell> createState() => _FirstAidMainShellState();
}

class _FirstAidMainShellState extends State<FirstAidMainShell> {
  int _selectedIndex = 0;

  void _selectTab(int idx) {
    setState(() => _selectedIndex = idx);
  }

  @override
  Widget build(BuildContext context) {
    final screenWidth = MediaQuery.of(context).size.width;
    final isWideDesktop = screenWidth > 540;

    final bodyContent = Scaffold(
      body: SafeArea(
        child: IndexedStack(
          index: _selectedIndex,
          children: [
            ChatScreen(
              apiClient: widget.apiClient,
              voiceController: widget.voiceController,
              photoPickerController: widget.photoPickerController,
              historyStore: widget.historyStore,
              onNavigateToFacilities: () => _selectTab(2),
            ),
            HomeScreen(
              apiClient: widget.apiClient,
              onNavigateToChat: () => _selectTab(0),
            ),
            FacilitiesScreen(
              apiClient: widget.apiClient,
              enableMapTiles: widget.enableMapTiles,
            ),
          ],
        ),
      ),
      bottomNavigationBar: Container(
        decoration: const BoxDecoration(
          color: FirstAidTokens.surfaceCard,
          border: Border(
            top: BorderSide(color: FirstAidTokens.borderDefault, width: 0.7),
          ),
        ),
        child: SafeArea(
          top: false,
          child: SizedBox(
            height: 68,
            child: Row(
              children: [
                _CleanNavTab(
                  icon: Icons.chat_bubble_outline_rounded,
                  selectedIcon: Icons.chat_bubble_rounded,
                  label: '응급 처치',
                  selected: _selectedIndex == 0,
                  onTap: () => _selectTab(0),
                ),
                _CleanNavTab(
                  icon: Icons.home_outlined,
                  selectedIcon: Icons.home_rounded,
                  label: '119 홈',
                  selected: _selectedIndex == 1,
                  onTap: () => _selectTab(1),
                ),
                _CleanNavTab(
                  icon: Icons.location_on_outlined,
                  selectedIcon: Icons.location_on_rounded,
                  label: '응급실·AED',
                  selected: _selectedIndex == 2,
                  onTap: () => _selectTab(2),
                ),
              ],
            ),
          ),
        ),
      ),
    );

    if (!isWideDesktop) return bodyContent;

    // 넓은 데스크톱 웹 브라우저에서는 모바일 앱 규격(최대 440px)으로 깔끔하게 중앙 프레임 표시
    return ColoredBox(
      color: const Color(0xFFE5E8EB),
      child: Center(
        child: Container(
          constraints: const BoxConstraints(maxWidth: 440),
          decoration: BoxDecoration(
            color: FirstAidTokens.surfaceBg,
            boxShadow: [
              BoxShadow(
                color: Colors.black.withValues(alpha: 0.08),
                blurRadius: 28,
                offset: const Offset(0, 10),
              ),
            ],
          ),
          child: bodyContent,
        ),
      ),
    );
  }
}

class _CleanNavTab extends StatelessWidget {
  const _CleanNavTab({
    required this.icon,
    required this.selectedIcon,
    required this.label,
    required this.selected,
    required this.onTap,
  });

  final IconData icon;
  final IconData selectedIcon;
  final String label;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final Color color =
        selected ? FirstAidTokens.textPrimary : FirstAidTokens.textMuted;

    return Expanded(
      child: InkWell(
        onTap: onTap,
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            Icon(selected ? selectedIcon : icon, size: 27, color: color),
            const SizedBox(height: 4),
            Text(
              label,
              style: TextStyle(
                fontSize: 14,
                fontWeight: selected ? FontWeight.w700 : FontWeight.w500,
                color: color,
              ),
            ),
          ],
        ),
      ),
    );
  }
}
