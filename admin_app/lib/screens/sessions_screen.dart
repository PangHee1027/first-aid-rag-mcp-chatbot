import 'package:material_ui/material_ui.dart';

import '../models/admin_models.dart';
import '../services/admin_api_client.dart';
import '../theme/admin_tokens.dart';

/// 관리자 탭 2: 실시간 상담 세션 & 턴 트레이스 모니터 (거절/119/지연 이상치 필터 지원).
class SessionsScreen extends StatefulWidget {
  const SessionsScreen({
    super.key,
    required this.apiClient,
    this.initialFilter = 'all',
  });

  final AdminApiClient apiClient;
  final String initialFilter;

  @override
  State<SessionsScreen> createState() => _SessionsScreenState();
}

class _SessionsScreenState extends State<SessionsScreen> {
  late String _filter;
  List<AdminSessionItem> _sessions = const [];
  String? _selectedSessionId;
  bool _loading = true;
  String? _error;

  static const List<(String, String)> _filters = [
    ('all', '전체 세션'),
    ('refuse', '거절(refuse) 포함'),
    ('119', '119 경보 포함'),
    ('slow', '지연(4초+)'),
  ];

  @override
  void initState() {
    super.initState();
    _filter = widget.initialFilter;
    _load();
  }

  @override
  void didUpdateWidget(covariant SessionsScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.initialFilter != widget.initialFilter &&
        widget.initialFilter != _filter) {
      _filter = widget.initialFilter;
      _load();
    }
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final list = await widget.apiClient.fetchSessions(filter: _filter, limit: 60);
      if (!mounted) return;
      setState(() {
        _sessions = list;
        if (list.isNotEmpty) {
          final stillExists = list.any((s) => s.sessionId == _selectedSessionId);
          _selectedSessionId = stillExists ? _selectedSessionId : list.first.sessionId;
        } else {
          _selectedSessionId = null;
        }
        _loading = false;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _error = e.toString().replaceFirst('Exception: ', '');
        _loading = false;
      });
    }
  }

  Future<void> _deleteSelected(AdminSessionItem session) async {
    try {
      await widget.apiClient.deleteSession(session.sessionId);
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('세션 ${session.sessionId} 삭제 완료')),
      );
      await _load();
    } catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('삭제 실패: $e')),
      );
    }
  }

  AdminSessionItem? get _selectedSession {
    for (final s in _sessions) {
      if (s.sessionId == _selectedSessionId) return s;
    }
    return null;
  }

  @override
  Widget build(BuildContext context) {
    return Column(
      children: [
        // 상단 필터 바
        Container(
          padding: const EdgeInsets.fromLTRB(20, 14, 20, 12),
          decoration: const BoxDecoration(
            color: AdminTokens.surfaceCard,
            border: Border(bottom: BorderSide(color: AdminTokens.borderDefault)),
          ),
          child: Wrap(
            spacing: 8,
            runSpacing: 8,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              const Text(
                '세션 · 트레이스 모니터',
                style: TextStyle(
                  fontSize: 17,
                  fontWeight: FontWeight.w700,
                  color: AdminTokens.textPrimary,
                ),
              ),
              const SizedBox(width: 8),
              ..._filters.map((item) {
                final (key, label) = item;
                final active = _filter == key;
                return ChoiceChip(
                  key: ValueKey('session_filter_$key'),
                  label: Text(label),
                  selected: active,
                  showCheckmark: false,
                  onSelected: (_) {
                    setState(() => _filter = key);
                    _load();
                  },
                  selectedColor: AdminTokens.brandBlue,
                  backgroundColor: AdminTokens.surfaceSubtle,
                  labelStyle: TextStyle(
                    fontSize: 12,
                    fontWeight: active ? FontWeight.w700 : FontWeight.w500,
                    color: active ? AdminTokens.textInverse : AdminTokens.textSecondary,
                  ),
                  side: BorderSide.none,
                );
              }),
              IconButton(
                tooltip: '새로고침',
                onPressed: _load,
                icon: const Icon(Icons.refresh_rounded, size: 20),
              ),
            ],
          ),
        ),
        Expanded(
          child: _loading
              ? const Center(child: CircularProgressIndicator())
              : _error != null
                  ? Center(child: Text('세션 로드 오류: $_error'))
                  : _sessions.isEmpty
                      ? const Center(
                          child: Text(
                            '선택한 필터 조건에 해당하는 상담 세션이 없습니다.',
                            style: TextStyle(color: AdminTokens.textMuted),
                          ),
                        )
                      : LayoutBuilder(
                          builder: (context, constraints) {
                            final isWide = constraints.maxWidth >= 820;
                            if (isWide) {
                              return Row(
                                children: [
                                  SizedBox(
                                    width: 340,
                                    child: _buildSessionList(),
                                  ),
                                  const VerticalDivider(width: 1),
                                  Expanded(child: _buildSessionDetail(_selectedSession)),
                                ],
                              );
                            }
                            // 좁은 화면(모바일)에서는 상단 세션 선택 드롭다운 + 상세 타임라인
                            return Column(
                              children: [
                                Padding(
                                  padding: const EdgeInsets.fromLTRB(16, 10, 16, 6),
                                  child: DropdownButtonFormField<String>(
                                    initialValue: _selectedSessionId,
                                    isExpanded: true,
                                    decoration: const InputDecoration(
                                      labelText: '상담 세션 선택',
                                      isDense: true,
                                      border: OutlineInputBorder(),
                                    ),
                                    items: _sessions
                                        .map(
                                          (s) => DropdownMenuItem(
                                            value: s.sessionId,
                                            child: Text(
                                              '${s.sessionId} (${s.turnPairs}턴) · ${s.lastUserMessage}',
                                              overflow: TextOverflow.ellipsis,
                                              style: const TextStyle(fontSize: 12.5),
                                            ),
                                          ),
                                        )
                                        .toList(),
                                    onChanged: (v) => setState(() => _selectedSessionId = v),
                                  ),
                                ),
                                Expanded(child: _buildSessionDetail(_selectedSession)),
                              ],
                            );
                          },
                        ),
        ),
      ],
    );
  }

  Widget _buildSessionList() {
    return ListView.separated(
      padding: const EdgeInsets.all(12),
      itemCount: _sessions.length,
      separatorBuilder: (_, _) => const SizedBox(height: 8),
      itemBuilder: (context, index) {
        final s = _sessions[index];
        final selected = s.sessionId == _selectedSessionId;
        return Material(
          color: selected ? AdminTokens.brandBlueSoft : AdminTokens.surfaceCard,
          borderRadius: BorderRadius.circular(12),
          child: InkWell(
            borderRadius: BorderRadius.circular(12),
            onTap: () => setState(() => _selectedSessionId = s.sessionId),
            child: Container(
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                borderRadius: BorderRadius.circular(12),
                border: Border.all(
                  color: selected ? AdminTokens.brandBlue : AdminTokens.borderDefault,
                  width: selected ? 1.5 : 1,
                ),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Expanded(
                        child: Text(
                          s.sessionId,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: const TextStyle(
                            fontSize: 12,
                            fontWeight: FontWeight.w700,
                            color: AdminTokens.textPrimary,
                          ),
                        ),
                      ),
                      Text(
                        '${s.turnPairs}턴',
                        style: const TextStyle(
                          fontSize: 11,
                          fontWeight: FontWeight.w600,
                          color: AdminTokens.textMuted,
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 4),
                  Text(
                    s.lastUserMessage.isNotEmpty ? s.lastUserMessage : '(사용자 발화 없음)',
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(fontSize: 12, color: AdminTokens.textSecondary),
                  ),
                  const SizedBox(height: 8),
                  Wrap(
                    spacing: 5,
                    runSpacing: 4,
                    children: [
                      if (s.has119)
                        _miniTag('119 경보', AdminTokens.emergencyRed, AdminTokens.emergencyRedSoft),
                      if (s.hasRefuse)
                        _miniTag('refuse', AdminTokens.urgentAmber, AdminTokens.urgentAmberSoft),
                      if (s.hasSlow)
                        _miniTag('지연 ${((s.maxLatencyMs ?? 0) / 1000).toStringAsFixed(1)}s',
                            AdminTokens.purpleAccent, AdminTokens.purpleSoft),
                      if (s.lastRoute != null)
                        _miniTag(s.lastRoute!, AdminTokens.textSecondary, AdminTokens.surfaceSubtle),
                    ],
                  ),
                ],
              ),
            ),
          ),
        );
      },
    );
  }

  Widget _buildSessionDetail(AdminSessionItem? session) {
    if (session == null) {
      return const Center(child: Text('세션을 선택해 상세 트레이스를 확인하세요.'));
    }

    return ListView(
      padding: const EdgeInsets.all(18),
      children: [
        Card(
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Row(
              children: [
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        '세션 ID: ${session.sessionId}',
                        style: const TextStyle(
                          fontSize: 14.5,
                          fontWeight: FontWeight.w700,
                          color: AdminTokens.textPrimary,
                        ),
                      ),
                      const SizedBox(height: 3),
                      Text(
                        '최근 갱신: ${session.updatedAt} · 총 ${session.turnPairs}턴',
                        style: const TextStyle(fontSize: 11.5, color: AdminTokens.textMuted),
                      ),
                      if (session.patientContext.isNotEmpty) ...[
                        const SizedBox(height: 6),
                        Text(
                          '환자 컨텍스트: ${session.patientContext}',
                          style: const TextStyle(fontSize: 11.5, color: AdminTokens.brandBlue),
                        ),
                      ],
                    ],
                  ),
                ),
                OutlinedButton.icon(
                  onPressed: () => _deleteSelected(session),
                  style: OutlinedButton.styleFrom(
                    foregroundColor: AdminTokens.emergencyRed,
                    side: const BorderSide(color: AdminTokens.emergencyRedBorder),
                  ),
                  icon: const Icon(Icons.delete_outline_rounded, size: 17),
                  label: const Text('세션 삭제'),
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 12),
        ...session.turns.asMap().entries.map((entry) {
          final idx = entry.key;
          final turn = entry.value;
          final isUser = turn.role == 'user';
          final isRefuse = turn.routeTaken == 'refuse';
          return Container(
            margin: const EdgeInsets.only(bottom: 10),
            padding: const EdgeInsets.all(13),
            decoration: BoxDecoration(
              color: isUser
                  ? AdminTokens.brandBlueSoft
                  : isRefuse
                      ? AdminTokens.urgentAmberSoft
                      : AdminTokens.surfaceCard,
              borderRadius: BorderRadius.circular(12),
              border: Border.all(
                color: isUser
                    ? AdminTokens.brandBlue.withValues(alpha: 0.35)
                    : isRefuse
                        ? AdminTokens.urgentAmberBorder
                        : AdminTokens.borderDefault,
              ),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Wrap(
                  spacing: 6,
                  runSpacing: 4,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    Text(
                      isUser ? '#${idx + 1} 사용자 발화' : '#${idx + 1} AI 응답',
                      style: TextStyle(
                        fontSize: 12,
                        fontWeight: FontWeight.w700,
                        color: isUser ? AdminTokens.brandBlue : AdminTokens.textPrimary,
                      ),
                    ),
                    if (turn.routeTaken != null)
                      _miniTag(
                        'route=${turn.routeTaken}',
                        isRefuse ? AdminTokens.urgentAmber : AdminTokens.safeTeal,
                        isRefuse ? AdminTokens.surfaceCard : AdminTokens.safeTealSoft,
                      ),
                    if (turn.call119)
                      _miniTag('119 신고 권고', AdminTokens.emergencyRed, AdminTokens.emergencyRedSoft),
                    if (turn.latencyMs != null)
                      _miniTag(
                        '${(turn.latencyMs! / 1000).toStringAsFixed(2)}s',
                        AdminTokens.textSecondary,
                        AdminTokens.surfaceSubtle,
                      ),
                    if (turn.citationsCount != null)
                      _miniTag(
                        '출처 ${turn.citationsCount}건',
                        AdminTokens.brandBlue,
                        AdminTokens.brandBlueSoft,
                      ),
                  ],
                ),
                const SizedBox(height: 8),
                SelectableText(
                  turn.content,
                  style: const TextStyle(
                    fontSize: 12.5,
                    height: 1.45,
                    color: AdminTokens.textPrimary,
                  ),
                ),
                if (turn.redFlags.isNotEmpty) ...[
                  const SizedBox(height: 8),
                  Container(
                    width: double.infinity,
                    padding: const EdgeInsets.all(8),
                    decoration: BoxDecoration(
                      color: AdminTokens.emergencyRedSoft,
                      borderRadius: BorderRadius.circular(8),
                      border: Border.all(color: AdminTokens.emergencyRedBorder),
                    ),
                    child: Text(
                      '감지된 레드플래그: ${turn.redFlags.join(' | ')}',
                      style: const TextStyle(
                        fontSize: 11.5,
                        color: AdminTokens.emergencyRed,
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                  ),
                ],
                if (turn.traceSteps.isNotEmpty) ...[
                  const SizedBox(height: 8),
                  Wrap(
                    spacing: 5,
                    runSpacing: 5,
                    children: turn.traceSteps
                        .map(
                          (step) => _miniTag(
                            step,
                            AdminTokens.textSecondary,
                            AdminTokens.surfaceSubtle,
                          ),
                        )
                        .toList(),
                  ),
                ],
              ],
            ),
          );
        }),
      ],
    );
  }

  Widget _miniTag(String text, Color fg, Color bg) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 3),
      decoration: BoxDecoration(
        color: bg,
        borderRadius: BorderRadius.circular(8),
      ),
      child: Text(
        text,
        style: TextStyle(fontSize: 10.5, fontWeight: FontWeight.w700, color: fg),
      ),
    );
  }
}
