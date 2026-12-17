import 'package:material_ui/material_ui.dart';

import '../models/admin_models.dart';
import '../services/admin_api_client.dart';
import '../theme/admin_tokens.dart';

/// 관리자 탭 1: 운영 현황 대시보드 (KPI · 경로 분포 · 시스템 헬스 · 최근 이상치 바로가기).
class OverviewScreen extends StatefulWidget {
  const OverviewScreen({
    super.key,
    required this.apiClient,
    required this.onJumpToSessions,
  });

  final AdminApiClient apiClient;
  final void Function(String filter) onJumpToSessions;

  @override
  State<OverviewScreen> createState() => _OverviewScreenState();
}

class _OverviewScreenState extends State<OverviewScreen> {
  AdminOverviewData? _data;
  bool _loading = true;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final res = await widget.apiClient.fetchOverview();
      if (!mounted) return;
      setState(() {
        _data = res;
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

  @override
  Widget build(BuildContext context) {
    if (_loading) {
      return const Center(child: CircularProgressIndicator());
    }
    if (_error != null || _data == null) {
      return Center(
        child: Padding(
          padding: const EdgeInsets.all(24),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Icon(Icons.cloud_off_rounded, size: 42, color: AdminTokens.emergencyRed),
              const SizedBox(height: 10),
              Text(
                '백엔드 관리자 API(${widget.apiClient.baseUrl}) 연결 실패\n${_error ?? ''}',
                textAlign: TextAlign.center,
                style: const TextStyle(fontSize: 13, color: AdminTokens.textSecondary),
              ),
              const SizedBox(height: 14),
              FilledButton.icon(
                onPressed: _load,
                icon: const Icon(Icons.refresh_rounded, size: 18),
                label: const Text('다시 연결'),
              ),
            ],
          ),
        ),
      );
    }

    final data = _data!;
    final stats = data.stats;
    final cost = data.estimatedCost;
    final kn = data.knowledgeSummary;
    final health = data.systemHealth;
    final routeCounts = (stats['route_counts'] as Map<String, dynamic>?) ?? const {};
    final totalTurns = (stats['total_assistant_turns'] is num)
        ? (stats['total_assistant_turns'] as num).toInt()
        : 0;

    return RefreshIndicator(
      onRefresh: _load,
      child: ListView(
        padding: const EdgeInsets.all(20),
        children: [
          // 상단 헤더 & 새로고침
          Row(
            children: [
              const Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      '응급처치 AI 운영 대시보드',
                      style: TextStyle(
                        fontSize: 20,
                        fontWeight: FontWeight.w700,
                        color: AdminTokens.textPrimary,
                      ),
                    ),
                    SizedBox(height: 3),
                    Text(
                      'SQLite 영속 세션 · 실시간 트레이스 · Zero-Retention 프라이버시 준수',
                      style: TextStyle(fontSize: 12.5, color: AdminTokens.textMuted),
                    ),
                  ],
                ),
              ),
              FilledButton.tonalIcon(
                onPressed: _load,
                icon: const Icon(Icons.refresh_rounded, size: 17),
                label: const Text('새로고침'),
              ),
            ],
          ),
          const SizedBox(height: 18),

          // KPI 카드 그리드
          Wrap(
            spacing: 12,
            runSpacing: 12,
            children: [
              _KpiCard(
                title: '누적 상담 세션',
                value: '${stats['total_sessions'] ?? 0}건',
                subtitle: '응답 턴 총 $totalTurns회',
                icon: Icons.forum_outlined,
                accent: AdminTokens.brandBlue,
                bg: AdminTokens.brandBlueSoft,
              ),
              _KpiCard(
                title: '119 긴급 경보',
                value: '${stats['call_119_turns'] ?? 0}건',
                subtitle: '전체 응답 중 ${stats['call_119_rate_pct'] ?? 0}%',
                icon: Icons.emergency_outlined,
                accent: AdminTokens.emergencyRed,
                bg: AdminTokens.emergencyRedSoft,
              ),
              _KpiCard(
                title: '근거 부족 거절 (refuse)',
                value: '${stats['refuse_turns'] ?? 0}건',
                subtitle: '거절률 ${stats['refuse_rate_pct'] ?? 0}% · 이상치 점검 권장',
                icon: Icons.warning_amber_rounded,
                accent: AdminTokens.urgentAmber,
                bg: AdminTokens.urgentAmberSoft,
              ),
              _KpiCard(
                title: '평균 응답 속도',
                value: '${((stats['avg_latency_ms'] is num ? (stats['avg_latency_ms'] as num).toDouble() : 0.0) / 1000).toStringAsFixed(2)}s',
                subtitle: '${stats['avg_latency_ms'] ?? 0} ms',
                icon: Icons.speed_rounded,
                accent: AdminTokens.safeTeal,
                bg: AdminTokens.safeTealSoft,
              ),
              _KpiCard(
                title: '지식베이스 · 안전 규칙',
                value: '${kn['catalog_documents'] ?? 0}종 / ${kn['indexed_chunks'] ?? 0}',
                subtitle: '프로토콜 ${kn['protocol_count'] ?? 0}종 · 레드플래그 ${kn['red_flag_count'] ?? 0}종',
                icon: Icons.library_books_outlined,
                accent: AdminTokens.purpleAccent,
                bg: AdminTokens.purpleSoft,
              ),
              _KpiCard(
                title: '누적 추정 API 비용',
                value: '₩${cost['total_krw'] ?? 0}',
                subtitle:
                    '\$${(cost['total_usd'] is num ? (cost['total_usd'] as num).toDouble() : 0.0).toStringAsFixed(4)} · 턴당 평균 ₩${cost['avg_per_turn_krw'] ?? 0}',
                icon: Icons.payments_outlined,
                accent: AdminTokens.safeTeal,
                bg: AdminTokens.safeTealSoft,
              ),
            ],
          ),
          const SizedBox(height: 18),

          // 멀티모달 추정 비용 상세 분석 카드
          if (cost.isNotEmpty) ...[
            _buildCostBreakdownCard(cost),
            const SizedBox(height: 18),
          ],

          // 경로 분포 & 시스템 헬스 2열 배치 (좁은 화면은 자동 세로 스택)
          LayoutBuilder(
            builder: (context, constraints) {
              final isWide = constraints.maxWidth >= 780;
              final routeCard = _buildRouteDistributionCard(routeCounts, totalTurns);
              final healthCard = _buildSystemHealthCard(health, data.authMode);
              if (isWide) {
                return Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Expanded(flex: 5, child: routeCard),
                    const SizedBox(width: 14),
                    Expanded(flex: 5, child: healthCard),
                  ],
                );
              }
              return Column(
                children: [
                  routeCard,
                  const SizedBox(height: 14),
                  healthCard,
                ],
              );
            },
          ),
          const SizedBox(height: 18),

          // 최근 이상치(refuse) 및 119 경보 빠른 점검
          LayoutBuilder(
            builder: (context, constraints) {
              final isWide = constraints.maxWidth >= 780;
              final refusePanel = _buildQuickAnomalyCard(
                title: '최근 근거 부족 거절(refuse) 세션',
                badgeColor: AdminTokens.urgentAmber,
                badgeBg: AdminTokens.urgentAmberSoft,
                items: data.recentRefuseSessions,
                emptyText: '거절(refuse)이 발생한 세션이 없습니다.',
                onViewAll: () => widget.onJumpToSessions('refuse'),
              );
              final call119Panel = _buildQuickAnomalyCard(
                title: '최근 119 긴급 경보 세션',
                badgeColor: AdminTokens.emergencyRed,
                badgeBg: AdminTokens.emergencyRedSoft,
                items: data.recent119Sessions,
                emptyText: '119 경보가 발생한 세션이 없습니다.',
                onViewAll: () => widget.onJumpToSessions('119'),
              );
              if (isWide) {
                return Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Expanded(child: refusePanel),
                    const SizedBox(width: 14),
                    Expanded(child: call119Panel),
                  ],
                );
              }
              return Column(
                children: [
                  refusePanel,
                  const SizedBox(height: 14),
                  call119Panel,
                ],
              );
            },
          ),
        ],
      ),
    );
  }

  Widget _buildCostBreakdownCard(Map<String, dynamic> cost) {
    final bd = (cost['breakdown'] as Map<String, dynamic>?) ?? const {};
    final rates = (cost['unit_rates'] as Map<String, dynamic>?) ?? const {};

    Widget costChip(String label, String detail, Color fg, Color bg) {
      return Container(
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
        decoration: BoxDecoration(
          color: bg,
          borderRadius: BorderRadius.circular(10),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              label,
              style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w700, color: fg),
            ),
            const SizedBox(height: 3),
            Text(
              detail,
              style: const TextStyle(fontSize: 12, color: AdminTokens.textPrimary, fontWeight: FontWeight.w600),
            ),
          ],
        ),
      );
    }

    return Card(
      key: const ValueKey('admin_cost_breakdown_card'),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                const Icon(Icons.savings_outlined, size: 18, color: AdminTokens.safeTeal),
                const SizedBox(width: 7),
                const Expanded(
                  child: Text(
                    '멀티모달 API 추정 비용 분석 (ADR-15 최적화 기준)',
                    style: TextStyle(
                      fontSize: 14.5,
                      fontWeight: FontWeight.w700,
                      color: AdminTokens.textPrimary,
                    ),
                  ),
                ),
                Text(
                  '기준 환율 ₩${cost['exchange_rate_krw'] ?? 1450}/\$',
                  style: const TextStyle(fontSize: 11, color: AdminTokens.textMuted),
                ),
              ],
            ),
            const SizedBox(height: 12),
            Wrap(
              spacing: 10,
              runSpacing: 10,
              children: [
                costChip(
                  'RAG 텍스트 (${bd['rag_turns'] ?? 0}턴)',
                  '₩${bd['rag_krw'] ?? 0} (\$${bd['rag_usd'] ?? 0})',
                  AdminTokens.brandBlue,
                  AdminTokens.brandBlueSoft,
                ),
                costChip(
                  '스냅샷 사진 (${bd['vision_calls'] ?? 0}장)',
                  '₩${bd['vision_krw'] ?? 0} (\$${bd['vision_usd'] ?? 0})',
                  AdminTokens.purpleAccent,
                  AdminTokens.purpleSoft,
                ),
                costChip(
                  '음성 STT (${bd['voice_calls'] ?? 0}회 · ${bd['voice_seconds'] ?? 0}초)',
                  '₩${bd['voice_krw'] ?? 0} (\$${bd['voice_usd'] ?? 0})',
                  AdminTokens.urgentAmber,
                  AdminTokens.urgentAmberSoft,
                ),
                costChip(
                  '무료 경로 절감 (${bd['zero_cost_turns'] ?? 0}턴 + TTS·공공API)',
                  '₩0 (OOD · 되묻기 · 온디바이스 TTS)',
                  AdminTokens.safeTeal,
                  AdminTokens.safeTealSoft,
                ),
              ],
            ),
            const SizedBox(height: 10),
            Text(
              '단가 기준: 음성 STT 약 ${rates['voice_per_sec_krw'] ?? 0.07}원/초 · '
              '사진 Visual Triage(detail=low) 약 ${rates['vision_per_photo_krw'] ?? 0.35}원/장 · '
              'RAG 1턴 약 ${rates['rag_per_turn_krw'] ?? 0.75}원 · 한국어 TTS·응급실/AED·지도 0원',
              style: const TextStyle(fontSize: 11.5, color: AdminTokens.textMuted),
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildRouteDistributionCard(Map<String, dynamic> counts, int total) {
    final entries = [
      ('rag', '정상 근거 응답 (rag)', AdminTokens.safeTeal),
      ('clarify', '모호 조건 되묻기 (clarify)', AdminTokens.brandBlue),
      ('ood_block', '도메인 외 차단 (ood_block)', AdminTokens.purpleAccent),
      ('refuse', '근거 부족 거절 (refuse)', AdminTokens.urgentAmber),
    ];

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text(
              '실행 경로 분포 (전체 누적)',
              style: TextStyle(
                fontSize: 15,
                fontWeight: FontWeight.w700,
                color: AdminTokens.textPrimary,
              ),
            ),
            const SizedBox(height: 12),
            ...entries.map((entry) {
              final (key, label, color) = entry;
              final count = (counts[key] is num) ? (counts[key] as num).toInt() : 0;
              final ratio = total > 0 ? count / total : 0.0;
              return Padding(
                padding: const EdgeInsets.only(bottom: 11),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        Text(
                          label,
                          style: const TextStyle(
                            fontSize: 12.5,
                            fontWeight: FontWeight.w600,
                            color: AdminTokens.textSecondary,
                          ),
                        ),
                        Text(
                          '$count건 (${(ratio * 100).toStringAsFixed(1)}%)',
                          style: TextStyle(
                            fontSize: 12,
                            fontWeight: FontWeight.w700,
                            color: color,
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 5),
                    ClipRRect(
                      borderRadius: BorderRadius.circular(6),
                      child: LinearProgressIndicator(
                        value: ratio,
                        minHeight: 8,
                        backgroundColor: AdminTokens.surfaceSubtle,
                        valueColor: AlwaysStoppedAnimation<Color>(color),
                      ),
                    ),
                  ],
                ),
              );
            }),
          ],
        ),
      ),
    );
  }

  Widget _buildSystemHealthCard(Map<String, dynamic> health, String authMode) {
    Widget statusRow(String label, String value, bool ok) {
      return Padding(
        padding: const EdgeInsets.only(bottom: 9),
        child: Row(
          children: [
            Icon(
              ok ? Icons.check_circle_rounded : Icons.error_outline_rounded,
              size: 16,
              color: ok ? AdminTokens.safeTeal : AdminTokens.emergencyRed,
            ),
            const SizedBox(width: 8),
            Expanded(
              child: Text(
                label,
                style: const TextStyle(fontSize: 12.5, color: AdminTokens.textSecondary),
              ),
            ),
            Flexible(
              child: Text(
                value,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: const TextStyle(
                  fontSize: 12,
                  fontWeight: FontWeight.w600,
                  color: AdminTokens.textPrimary,
                ),
              ),
            ),
          ],
        ),
      );
    }

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text(
              '인프라 · 외부 API 상태',
              style: TextStyle(
                fontSize: 15,
                fontWeight: FontWeight.w700,
                color: AdminTokens.textPrimary,
              ),
            ),
            const SizedBox(height: 12),
            statusRow(
              'LLM 추론 엔진',
              '${health['llm_model'] ?? '-'} (reasoning=${health['llm_reasoning_effort'] ?? 'none'})',
              health['openai_key_configured'] == true,
            ),
            statusRow(
              '임베딩 · 벡터DB',
              '${health['embedding_model'] ?? '-'}',
              health['vector_db_ready'] == true,
            ),
            statusRow(
              '국립중앙의료원 OpenAPI (B552657)',
              health['data_go_kr_configured'] == true ? '실시간 연동 활성' : '오프라인 폴백 모드',
              health['data_go_kr_configured'] == true,
            ),
            statusRow(
              '세션 영속 저장소',
              '${health['persistence_mode'] ?? 'sqlite'}',
              true,
            ),
            statusRow(
              '미디어 프라이버시 정책',
              '사진·음성 Zero-Retention (디스크 미저장)',
              true,
            ),
            statusRow(
              '관리자 접근 보호',
              authMode == 'api_key' ? 'X-Admin-Key 인증 활성' : '로컬 개발 모드(dev_open)',
              true,
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildQuickAnomalyCard({
    required String title,
    required Color badgeColor,
    required Color badgeBg,
    required List<Map<String, dynamic>> items,
    required String emptyText,
    required VoidCallback onViewAll,
  }) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Expanded(
                  child: Text(
                    title,
                    style: const TextStyle(
                      fontSize: 14.5,
                      fontWeight: FontWeight.w700,
                      color: AdminTokens.textPrimary,
                    ),
                  ),
                ),
                TextButton(
                  onPressed: onViewAll,
                  child: const Text('전체 보기 →'),
                ),
              ],
            ),
            const SizedBox(height: 6),
            if (items.isEmpty)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 12),
                child: Text(
                  emptyText,
                  style: const TextStyle(fontSize: 12.5, color: AdminTokens.textMuted),
                ),
              )
            else
              ...items.map((s) {
                return Container(
                  margin: const EdgeInsets.only(bottom: 8),
                  padding: const EdgeInsets.all(10),
                  decoration: BoxDecoration(
                    color: AdminTokens.surfaceSubtle,
                    borderRadius: BorderRadius.circular(10),
                  ),
                  child: Row(
                    children: [
                      Container(
                        padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 3),
                        decoration: BoxDecoration(
                          color: badgeBg,
                          borderRadius: BorderRadius.circular(8),
                        ),
                        child: Text(
                          '${s['turn_pairs'] ?? 0}턴',
                          style: TextStyle(
                            fontSize: 11,
                            fontWeight: FontWeight.w700,
                            color: badgeColor,
                          ),
                        ),
                      ),
                      const SizedBox(width: 10),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              (s['last_user_message'] ?? '(메시지 없음)').toString(),
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: const TextStyle(
                                fontSize: 12.5,
                                fontWeight: FontWeight.w600,
                                color: AdminTokens.textPrimary,
                              ),
                            ),
                            Text(
                              '${s['session_id']} · route=${s['last_route'] ?? '-'}',
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: const TextStyle(
                                fontSize: 11,
                                color: AdminTokens.textMuted,
                              ),
                            ),
                          ],
                        ),
                      ),
                    ],
                  ),
                );
              }),
          ],
        ),
      ),
    );
  }
}

class _KpiCard extends StatelessWidget {
  const _KpiCard({
    required this.title,
    required this.value,
    required this.subtitle,
    required this.icon,
    required this.accent,
    required this.bg,
  });

  final String title;
  final String value;
  final String subtitle;
  final IconData icon;
  final Color accent;
  final Color bg;

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      width: 235,
      child: Card(
        child: Padding(
          padding: const EdgeInsets.all(15),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Container(
                    padding: const EdgeInsets.all(7),
                    decoration: BoxDecoration(
                      color: bg,
                      borderRadius: BorderRadius.circular(10),
                    ),
                    child: Icon(icon, size: 18, color: accent),
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Text(
                      title,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(
                        fontSize: 12,
                        fontWeight: FontWeight.w600,
                        color: AdminTokens.textSecondary,
                      ),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 12),
              Text(
                value,
                style: TextStyle(
                  fontSize: 22,
                  fontWeight: FontWeight.w700,
                  color: accent,
                ),
              ),
              const SizedBox(height: 4),
              Text(
                subtitle,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: const TextStyle(
                  fontSize: 11,
                  color: AdminTokens.textMuted,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
