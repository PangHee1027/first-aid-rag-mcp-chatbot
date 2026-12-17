import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import 'screens/debugger_screen.dart';
import 'screens/knowledge_eval_screen.dart';
import 'screens/overview_screen.dart';
import 'screens/sessions_screen.dart';
import 'services/admin_api_client.dart';
import 'theme/admin_tokens.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  await SystemChrome.setPreferredOrientations([
    DeviceOrientation.portraitUp,
  ]);
  runApp(const FirstAidAdminApp());
}

/// 응급처치 AI 운영자 · 의료 QA 관리자용 Flutter 앱 (Web · Android 공용).
class FirstAidAdminApp extends StatelessWidget {
  const FirstAidAdminApp({super.key, this.apiClient});

  final AdminApiClient? apiClient;

  @override
  Widget build(BuildContext context) {
    final resolvedClient = apiClient ?? AdminApiClient();
    return MaterialApp(
      title: '응급처치 AI 관리자 콘솔',
      debugShowCheckedModeBanner: false,
      theme: AdminTokens.buildTheme(),
      home: AdminConsoleShell(apiClient: resolvedClient),
    );
  }
}

class AdminConsoleShell extends StatefulWidget {
  const AdminConsoleShell({super.key, required this.apiClient});

  final AdminApiClient apiClient;

  @override
  State<AdminConsoleShell> createState() => _AdminConsoleShellState();
}

class _AdminConsoleShellState extends State<AdminConsoleShell> {
  int _selectedIndex = 0;
  String _sessionsFilter = 'all';

  static const List<(IconData, String)> _navItems = [
    (Icons.dashboard_outlined, '운영 현황'),
    (Icons.monitor_heart_outlined, '세션·트레이스'),
    (Icons.bug_report_outlined, 'Triage 디버거'),
    (Icons.fact_check_outlined, '지식·평가 센터'),
  ];

  void _jumpToSessions(String filter) {
    setState(() {
      _sessionsFilter = filter;
      _selectedIndex = 1;
    });
  }

  Future<void> _openConnectionSettings() async {
    final urlCtrl = TextEditingController(text: widget.apiClient.baseUrl);
    final keyCtrl = TextEditingController(text: widget.apiClient.adminKey);

    final saved = await showDialog<bool>(
      context: context,
      builder: (dialogCtx) {
        return AlertDialog(
          title: const Text('관리자 서버 연결 설정'),
          content: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              TextField(
                controller: urlCtrl,
                decoration: const InputDecoration(
                  labelText: 'FastAPI 서버 URL',
                  hintText: 'http://127.0.0.1:8000',
                ),
              ),
              const SizedBox(height: 12),
              TextField(
                controller: keyCtrl,
                obscureText: true,
                decoration: const InputDecoration(
                  labelText: 'X-Admin-Key (선택)',
                  hintText: 'ADMIN_API_KEY 설정 시 입력',
                ),
              ),
            ],
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.of(dialogCtx).pop(false),
              child: const Text('취소'),
            ),
            FilledButton(
              onPressed: () => Navigator.of(dialogCtx).pop(true),
              child: const Text('적용'),
            ),
          ],
        );
      },
    );

    if (saved == true && mounted) {
      setState(() {
        widget.apiClient.updateConfig(
          baseUrl: urlCtrl.text,
          adminKey: keyCtrl.text,
        );
      });
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('연결 대상 변경: ${widget.apiClient.baseUrl}')),
      );
    }
    urlCtrl.dispose();
    keyCtrl.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final width = MediaQuery.of(context).size.width;
    final isWide = width >= 820;

    final pages = [
      OverviewScreen(
        apiClient: widget.apiClient,
        onJumpToSessions: _jumpToSessions,
      ),
      SessionsScreen(
        apiClient: widget.apiClient,
        initialFilter: _sessionsFilter,
      ),
      DebuggerScreen(apiClient: widget.apiClient),
      KnowledgeEvalScreen(apiClient: widget.apiClient),
    ];

    if (isWide) {
      return Scaffold(
        body: Row(
          children: [
            Container(
              width: 224,
              color: AdminTokens.sidebarBg,
              child: SafeArea(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Padding(
                      padding: const EdgeInsets.fromLTRB(18, 20, 16, 18),
                      child: Row(
                        children: [
                          Container(
                            padding: const EdgeInsets.all(7),
                            decoration: BoxDecoration(
                              color: AdminTokens.emergencyRed,
                              borderRadius: BorderRadius.circular(10),
                            ),
                            child: const Icon(
                              Icons.medical_services_rounded,
                              size: 18,
                              color: Colors.white,
                            ),
                          ),
                          const SizedBox(width: 10),
                          const Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                  'FirstAid Ops',
                                  style: TextStyle(
                                    fontSize: 15,
                                    fontWeight: FontWeight.w700,
                                    color: Colors.white,
                                  ),
                                ),
                                Text(
                                  '관리자 · 의료 QA 콘솔',
                                  style: TextStyle(
                                    fontSize: 11,
                                    color: AdminTokens.sidebarText,
                                  ),
                                ),
                              ],
                            ),
                          ),
                        ],
                      ),
                    ),
                    const Divider(color: Color(0xFF1E293B), height: 1),
                    const SizedBox(height: 10),
                    ..._navItems.asMap().entries.map((entry) {
                      final idx = entry.key;
                      final (icon, label) = entry.value;
                      final active = _selectedIndex == idx;
                      return Padding(
                        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 3),
                        child: Material(
                          color: active ? AdminTokens.sidebarActive : Colors.transparent,
                          borderRadius: BorderRadius.circular(10),
                          child: InkWell(
                            borderRadius: BorderRadius.circular(10),
                            onTap: () => setState(() => _selectedIndex = idx),
                            child: Padding(
                              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 11),
                              child: Row(
                                children: [
                                  Icon(
                                    icon,
                                    size: 19,
                                    color: active
                                        ? AdminTokens.brandBlue
                                        : AdminTokens.sidebarText,
                                  ),
                                  const SizedBox(width: 10),
                                  Text(
                                    label,
                                    style: TextStyle(
                                      fontSize: 13,
                                      fontWeight: active ? FontWeight.w700 : FontWeight.w500,
                                      color: active
                                          ? AdminTokens.sidebarTextActive
                                          : AdminTokens.sidebarText,
                                    ),
                                  ),
                                ],
                              ),
                            ),
                          ),
                        ),
                      );
                    }),
                    const Spacer(),
                    Padding(
                      padding: const EdgeInsets.all(12),
                      child: OutlinedButton.icon(
                        onPressed: _openConnectionSettings,
                        style: OutlinedButton.styleFrom(
                          foregroundColor: AdminTokens.sidebarText,
                          side: const BorderSide(color: Color(0xFF334155)),
                        ),
                        icon: const Icon(Icons.settings_outlined, size: 16),
                        label: const Text('서버 연결 설정', style: TextStyle(fontSize: 12)),
                      ),
                    ),
                  ],
                ),
              ),
            ),
            Expanded(
              child: IndexedStack(index: _selectedIndex, children: pages),
            ),
          ],
        ),
      );
    }

    // 모바일/좁은 화면 대응 레이아웃
    return Scaffold(
      appBar: AppBar(
        backgroundColor: AdminTokens.sidebarBg,
        foregroundColor: Colors.white,
        title: const Text(
          'FirstAid Ops 관리자',
          style: TextStyle(fontSize: 15.5, fontWeight: FontWeight.w700),
        ),
        actions: [
          IconButton(
            tooltip: '서버 연결 설정',
            onPressed: _openConnectionSettings,
            icon: const Icon(Icons.settings_outlined),
          ),
        ],
      ),
      body: IndexedStack(index: _selectedIndex, children: pages),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _selectedIndex,
        onDestinationSelected: (idx) => setState(() => _selectedIndex = idx),
        destinations: _navItems
            .map(
              (item) => NavigationDestination(
                icon: Icon(item.$1),
                label: item.$2,
              ),
            )
            .toList(),
      ),
    );
  }
}
