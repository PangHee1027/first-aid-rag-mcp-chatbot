import 'package:material_ui/material_ui.dart';

import '../models/models.dart';
import '../services/api_client.dart';
import '../theme/first_aid_tokens.dart';
import '../widgets/common_widgets.dart';

/// Tab 2: Figma `02. 홈 · 119 빠른 대응 (원클릭 프로토콜)` 구현.
class HomeScreen extends StatefulWidget {
  const HomeScreen({
    super.key,
    required this.apiClient,
    required this.onNavigateToChat,
  });

  final FirstAidApiClient apiClient;
  final VoidCallback onNavigateToChat;

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  List<RedFlagRuleModel> _redFlags = OfflineFallbackProtocols.redFlags;
  List<EmergencyProtocolModel> _protocols = OfflineFallbackProtocols.protocols;
  String _selectedSituation = 'cpr';
  bool _loadedFromApi = false;

  @override
  void initState() {
    super.initState();
    _loadProtocols();
  }

  Future<void> _loadProtocols() async {
    try {
      final data = await widget.apiClient.fetchProtocols();
      if (!mounted) return;
      if (data.protocols.isNotEmpty) {
        setState(() {
          _redFlags = data.redFlags.isNotEmpty ? data.redFlags : _redFlags;
          _protocols = data.protocols;
          _loadedFromApi = true;
        });
      }
    } catch (_) {
      // 오프라인/백엔드 미실행 시 내장 핵심 프로토콜 유지
    }
  }

  EmergencyProtocolModel get _selectedProtocol {
    return _protocols.firstWhere(
      (p) => p.situation == _selectedSituation,
      orElse: () => _protocols.first,
    );
  }

  IconData _iconForSituation(String sit) {
    switch (sit) {
      case 'cpr':
      case 'bleeding':
      case 'chest_pain':
        return Icons.favorite_border_rounded;
      case 'choking':
      case 'asthma':
        return Icons.air_rounded;
      case 'burns':
      case 'heat_illness':
        return Icons.local_fire_department_outlined;
      case 'stroke':
      case 'seizure':
      case 'head_trauma':
        return Icons.psychology_outlined;
      case 'drowning':
        return Icons.water_drop_outlined;
      default:
        return Icons.health_and_safety_outlined;
    }
  }

  Color _accentForProtocol(EmergencyProtocolModel p) {
    if (p.call119 || p.emergencyLevel == 'critical_119') {
      return FirstAidTokens.emergencyRed;
    }
    if (p.emergencyLevel == 'urgent') {
      return FirstAidTokens.urgentAmber;
    }
    return FirstAidTokens.safeTeal;
  }

  void _openProtocolSheet(EmergencyProtocolModel proto) {
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      backgroundColor: FirstAidTokens.surfaceCard,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(20)),
      ),
      builder: (context) {
        return DraggableScrollableSheet(
          initialChildSize: 0.72,
          maxChildSize: 0.92,
          minChildSize: 0.45,
          expand: false,
          builder: (context, scrollCtrl) {
            return ListView(
              controller: scrollCtrl,
              padding: const EdgeInsets.fromLTRB(20, 14, 20, 24),
              children: [
                Center(
                  child: Container(
                    width: 40,
                    height: 4,
                    decoration: BoxDecoration(
                      color: FirstAidTokens.borderDefault,
                      borderRadius: BorderRadius.circular(99),
                    ),
                  ),
                ),
                const SizedBox(height: 14),
                SeverityBadge(
                  emergencyLevel: proto.emergencyLevel,
                  call119: proto.call119,
                ),
                const SizedBox(height: 8),
                Text(
                  proto.title,
                  style: const TextStyle(
                    fontSize: 18,
                    fontWeight: FontWeight.w700,
                    color: FirstAidTokens.textPrimary,
                  ),
                ),
                const SizedBox(height: 2),
                Text(
                  '공식 출처: ${proto.sourceDocId} · ${proto.sourceDoc}',
                  style: const TextStyle(fontSize: 11.5, color: FirstAidTokens.textMuted),
                ),
                if (proto.keyMetrics.isNotEmpty) ...[
                  const SizedBox(height: 14),
                  Container(
                    padding: const EdgeInsets.all(12),
                    decoration: BoxDecoration(
                      color: FirstAidTokens.brandBlueSoft,
                      borderRadius: BorderRadius.circular(12),
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        const Text(
                          '핵심 기준 수치',
                          style: TextStyle(
                            fontSize: 12,
                            fontWeight: FontWeight.w700,
                            color: FirstAidTokens.brandBlue,
                          ),
                        ),
                        const SizedBox(height: 4),
                        ...proto.keyMetrics.entries.map(
                          (e) => Padding(
                            padding: const EdgeInsets.only(bottom: 3),
                            child: Text(
                              '• ${e.value}',
                              style: const TextStyle(
                                fontSize: 12,
                                color: FirstAidTokens.textPrimary,
                              ),
                            ),
                          ),
                        ),
                      ],
                    ),
                  ),
                ],
                const SizedBox(height: 14),
                const Text(
                  '단계별 응급처치',
                  style: TextStyle(
                    fontSize: 14,
                    fontWeight: FontWeight.w700,
                    color: FirstAidTokens.textPrimary,
                  ),
                ),
                const SizedBox(height: 6),
                ...proto.steps.asMap().entries.map(
                      (entry) => Padding(
                        padding: const EdgeInsets.only(bottom: 6),
                        child: Text(
                          '${entry.key + 1}. ${entry.value}',
                          style: const TextStyle(
                            fontSize: 13,
                            height: 1.45,
                            color: FirstAidTokens.textSecondary,
                          ),
                        ),
                      ),
                    ),
                if (proto.contraindications.isNotEmpty) ...[
                  const SizedBox(height: 12),
                  Container(
                    padding: const EdgeInsets.all(12),
                    decoration: BoxDecoration(
                      color: FirstAidTokens.urgentAmberSoft,
                      borderRadius: BorderRadius.circular(12),
                      border: Border.all(color: FirstAidTokens.urgentAmberBorder),
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        const Text(
                          '⚠️ 절대 금기 및 주의사항',
                          style: TextStyle(
                            fontSize: 12.5,
                            fontWeight: FontWeight.w700,
                            color: FirstAidTokens.urgentAmber,
                          ),
                        ),
                        const SizedBox(height: 6),
                        ...proto.contraindications.map(
                          (c) => Padding(
                            padding: const EdgeInsets.only(bottom: 4),
                            child: Text(
                              '• $c',
                              style: const TextStyle(
                                fontSize: 12,
                                height: 1.4,
                                color: FirstAidTokens.textPrimary,
                              ),
                            ),
                          ),
                        ),
                      ],
                    ),
                  ),
                ],
              ],
            );
          },
        );
      },
    );
  }

  void _openAllProtocolsDialog() {
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      backgroundColor: FirstAidTokens.surfaceCard,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(20)),
      ),
      builder: (context) {
        return DraggableScrollableSheet(
          initialChildSize: 0.78,
          maxChildSize: 0.94,
          expand: false,
          builder: (context, scrollCtrl) {
            return Column(
              children: [
                const SizedBox(height: 12),
                Text(
                  '공식 정형 응급 프로토콜 전체 (${_protocols.length}종)',
                  style: const TextStyle(
                    fontSize: 15,
                    fontWeight: FontWeight.w700,
                    color: FirstAidTokens.textPrimary,
                  ),
                ),
                const SizedBox(height: 8),
                Expanded(
                  child: ListView.separated(
                    controller: scrollCtrl,
                    padding: const EdgeInsets.fromLTRB(16, 4, 16, 20),
                    itemCount: _protocols.length,
                    separatorBuilder: (_, _) => const SizedBox(height: 8),
                    itemBuilder: (context, idx) {
                      final p = _protocols[idx];
                      return ListTile(
                        shape: RoundedRectangleBorder(
                          borderRadius: BorderRadius.circular(12),
                          side: const BorderSide(color: FirstAidTokens.borderDefault),
                        ),
                        tileColor: FirstAidTokens.surfaceBg,
                        leading: Icon(_iconForSituation(p.situation), color: _accentForProtocol(p)),
                        title: Text(
                          p.title,
                          style: const TextStyle(fontSize: 13, fontWeight: FontWeight.w700),
                        ),
                        subtitle: Text(
                          '${p.sourceDocId} · ${p.sourceDoc}',
                          style: const TextStyle(fontSize: 11),
                        ),
                        trailing: const Icon(Icons.chevron_right_rounded),
                        onTap: () {
                          Navigator.pop(context);
                          setState(() => _selectedSituation = p.situation);
                          _openProtocolSheet(p);
                        },
                      );
                    },
                  ),
                ),
              ],
            );
          },
        );
      },
    );
  }

  void _openServerConfigDialog() {
    final ctrl = TextEditingController(text: widget.apiClient.baseUrl);
    showDialog<void>(
      context: context,
      builder: (dialogCtx) => AlertDialog(
        title: const Text('FastAPI 백엔드 주소 설정', style: TextStyle(fontSize: 15, fontWeight: FontWeight.w700)),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text(
              '실기기 Wi-Fi 테스트 시 PC의 IP 주소를 입력하세요.\n(예: http://192.168.0.28:8000)',
              style: TextStyle(fontSize: 12, color: FirstAidTokens.textSecondary),
            ),
            const SizedBox(height: 10),
            TextField(
              controller: ctrl,
              style: const TextStyle(fontSize: 13),
              decoration: const InputDecoration(
                labelText: 'API Base URL',
                isDense: true,
                border: OutlineInputBorder(),
              ),
            ),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dialogCtx),
            child: const Text('취소'),
          ),
          FilledButton(
            onPressed: () {
              widget.apiClient.updateBaseUrl(ctrl.text);
              Navigator.pop(dialogCtx);
              _loadProtocols();
              ScaffoldMessenger.of(context).showSnackBar(
                SnackBar(content: Text('백엔드 주소 변경됨: ${widget.apiClient.baseUrl}')),
              );
            },
            child: const Text('적용'),
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final quickList = _protocols.take(6).toList();
    final selected = _selectedProtocol;

    return Column(
      children: [
        EmergencyHeaderBar(
          title: '119 빠른 응급 대응',
          subtitle: _loadedFromApi
              ? '공식 정형 프로토콜 ${_protocols.length}종 · 레드플래그 ${_redFlags.length}종'
              : 'LLM 대기 없이 0.01초 정형 기준 즉시 조회',
          trailingExtra: IconButton(
            tooltip: '백엔드 서버 주소 설정',
            onPressed: _openServerConfigDialog,
            icon: const Icon(
              Icons.dns_outlined,
              size: 20,
              color: FirstAidTokens.textSecondary,
            ),
          ),
        ),
        Expanded(
          child: RefreshIndicator(
            onRefresh: _loadProtocols,
            child: ListView(
              padding: const EdgeInsets.fromLTRB(16, 14, 16, 18),
              children: [
                // 1. 긴급 119 히어로 카드
                Container(
                  padding: const EdgeInsets.all(16),
                  decoration: BoxDecoration(
                    color: FirstAidTokens.emergencyRed,
                    borderRadius: BorderRadius.circular(18),
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const Text(
                        '생명이 위급한 상황인가요?',
                        style: TextStyle(
                          fontSize: 17,
                          fontWeight: FontWeight.w700,
                          color: FirstAidTokens.textInverse,
                        ),
                      ),
                      const SizedBox(height: 6),
                      const Text(
                        '의식 소실 · 무호흡 · 대량 출혈 · 가슴통증 · 뇌졸중 의심 시 지체 없이 119에 먼저 신고하세요.',
                        style: TextStyle(
                          fontSize: 12,
                          height: 1.45,
                          color: FirstAidTokens.textInverse,
                        ),
                      ),
                      const SizedBox(height: 12),
                      Row(
                        children: [
                          Expanded(
                            child: FilledButton(
                              onPressed: () => launchPhoneCall(
                                context,
                                '119',
                                label: '119 긴급 신고',
                              ),
                              style: FilledButton.styleFrom(
                                backgroundColor: FirstAidTokens.surfaceCard,
                                foregroundColor: FirstAidTokens.emergencyRed,
                                padding: const EdgeInsets.symmetric(vertical: 11),
                                shape: RoundedRectangleBorder(
                                  borderRadius: BorderRadius.circular(12),
                                ),
                              ),
                              child: const Text(
                                '119 즉시 전화 걸기',
                                style: TextStyle(
                                  fontSize: 13,
                                  fontWeight: FontWeight.w700,
                                ),
                              ),
                            ),
                          ),
                          const SizedBox(width: 8),
                          OutlinedButton(
                            onPressed: widget.onNavigateToChat,
                            style: OutlinedButton.styleFrom(
                              foregroundColor: FirstAidTokens.textInverse,
                              backgroundColor: Colors.white.withValues(alpha: 0.16),
                              side: BorderSide(color: Colors.white.withValues(alpha: 0.45)),
                              padding: const EdgeInsets.symmetric(
                                horizontal: 14,
                                vertical: 11,
                              ),
                              shape: RoundedRectangleBorder(
                                borderRadius: BorderRadius.circular(12),
                              ),
                            ),
                            child: const Text(
                              'AI 상황 입력',
                              style: TextStyle(
                                fontSize: 13,
                                fontWeight: FontWeight.w600,
                              ),
                            ),
                          ),
                        ],
                      ),
                    ],
                  ),
                ),
                const SizedBox(height: 14),

                // 2. 레드플래그 가로 칩
                Text(
                  '${_redFlags.length}종 119 레드플래그 즉시 기준',
                  style: const TextStyle(
                    fontSize: 13,
                    fontWeight: FontWeight.w700,
                    color: FirstAidTokens.textPrimary,
                  ),
                ),
                const SizedBox(height: 8),
                SizedBox(
                  height: 34,
                  child: ListView.separated(
                    scrollDirection: Axis.horizontal,
                    itemCount: _redFlags.length,
                    separatorBuilder: (_, _) => const SizedBox(width: 6),
                    itemBuilder: (context, idx) {
                      final rf = _redFlags[idx];
                      return ActionChip(
                        label: Text(rf.name),
                        labelStyle: const TextStyle(
                          fontSize: 11,
                          fontWeight: FontWeight.w600,
                          color: FirstAidTokens.emergencyRed,
                        ),
                        backgroundColor: FirstAidTokens.emergencyRedSoft,
                        side: const BorderSide(color: FirstAidTokens.emergencyRedBorder),
                        shape: RoundedRectangleBorder(
                          borderRadius:
                              BorderRadius.circular(FirstAidTokens.radiusPill),
                        ),
                        onPressed: () {
                          showDialog<void>(
                            context: context,
                            builder: (_) => AlertDialog(
                              title: Text('[${rf.ruleId}] ${rf.name}'),
                              content: Text(rf.priorityAction),
                              actions: [
                                TextButton(
                                  onPressed: () => Navigator.pop(context),
                                  child: const Text('닫기'),
                                ),
                                FilledButton(
                                  style: FilledButton.styleFrom(
                                    backgroundColor: FirstAidTokens.emergencyRed,
                                  ),
                                  onPressed: () {
                                    Navigator.pop(context);
                                    launchPhoneCall(context, '119');
                                  },
                                  child: const Text('119 전화'),
                                ),
                              ],
                            ),
                          );
                        },
                      );
                    },
                  ),
                ),
                const SizedBox(height: 14),

                // 3. 상황별 원클릭 프로토콜 그리드
                Row(
                  mainAxisAlignment: MainAxisAlignment.spaceBetween,
                  children: [
                    Text(
                      '상황별 원클릭 프로토콜 (${_protocols.length}종)',
                      style: const TextStyle(
                        fontSize: 13,
                        fontWeight: FontWeight.w700,
                        color: FirstAidTokens.textPrimary,
                      ),
                    ),
                    TextButton(
                      onPressed: _openAllProtocolsDialog,
                      style: TextButton.styleFrom(
                        padding: const EdgeInsets.symmetric(horizontal: 6),
                        minimumSize: Size.zero,
                        tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                      ),
                      child: const Text(
                        '전체 보기 ›',
                        style: TextStyle(
                          fontSize: 12,
                          fontWeight: FontWeight.w700,
                          color: FirstAidTokens.brandBlue,
                        ),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 8),
                GridView.builder(
                  shrinkWrap: true,
                  physics: const NeverScrollableScrollPhysics(),
                  itemCount: quickList.length,
                  gridDelegate: const SliverGridDelegateWithFixedCrossAxisCount(
                    crossAxisCount: 2,
                    mainAxisSpacing: 10,
                    crossAxisSpacing: 10,
                    childAspectRatio: 1.55,
                  ),
                  itemBuilder: (context, idx) {
                    final p = quickList[idx];
                    final isSelected = p.situation == _selectedSituation;
                    final accent = _accentForProtocol(p);
                    final firstMetric = p.keyMetrics.values.isNotEmpty
                        ? p.keyMetrics.values.first
                        : p.sourceDoc;

                    return InkWell(
                      borderRadius: BorderRadius.circular(14),
                      onTap: () => setState(() => _selectedSituation = p.situation),
                      child: Container(
                        padding: const EdgeInsets.all(12),
                        decoration: BoxDecoration(
                          color: isSelected
                              ? FirstAidTokens.emergencyRedSoft
                              : FirstAidTokens.surfaceCard,
                          borderRadius: BorderRadius.circular(14),
                          border: Border.all(
                            color: isSelected
                                ? FirstAidTokens.emergencyRed
                                : FirstAidTokens.borderDefault,
                            width: isSelected ? 1.5 : 1,
                          ),
                        ),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          mainAxisAlignment: MainAxisAlignment.spaceBetween,
                          children: [
                            Row(
                              mainAxisAlignment: MainAxisAlignment.spaceBetween,
                              children: [
                                Icon(_iconForSituation(p.situation), size: 20, color: accent),
                                Text(
                                  p.call119 ? '119 최우선' : '신속 대응',
                                  style: TextStyle(
                                    fontSize: 10,
                                    fontWeight: FontWeight.w700,
                                    color: accent,
                                  ),
                                ),
                              ],
                            ),
                            Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                  p.title,
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                  style: const TextStyle(
                                    fontSize: 12.5,
                                    fontWeight: FontWeight.w700,
                                    color: FirstAidTokens.textPrimary,
                                  ),
                                ),
                                const SizedBox(height: 2),
                                Text(
                                  firstMetric,
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                  style: const TextStyle(
                                    fontSize: 10.5,
                                    color: FirstAidTokens.textSecondary,
                                  ),
                                ),
                              ],
                            ),
                          ],
                        ),
                      ),
                    );
                  },
                ),
                const SizedBox(height: 12),

                // 4. 선택 프로토콜 하단 요약 카드 (탭하면 상세 바텀시트)
                InkWell(
                  borderRadius: BorderRadius.circular(14),
                  onTap: () => _openProtocolSheet(selected),
                  child: Container(
                    padding: const EdgeInsets.all(14),
                    decoration: BoxDecoration(
                      color: FirstAidTokens.surfaceCard,
                      borderRadius: BorderRadius.circular(14),
                      border: Border.all(color: FirstAidTokens.borderDefault),
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Row(
                          mainAxisAlignment: MainAxisAlignment.spaceBetween,
                          children: [
                            Expanded(
                              child: Text(
                                '선택됨: ${selected.title} · ${selected.sourceDocId}',
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                                style: const TextStyle(
                                  fontSize: 12,
                                  fontWeight: FontWeight.w700,
                                  color: FirstAidTokens.emergencyRed,
                                ),
                              ),
                            ),
                            const Text(
                              '상세 보기 ›',
                              style: TextStyle(
                                fontSize: 11,
                                fontWeight: FontWeight.w600,
                                color: FirstAidTokens.brandBlue,
                              ),
                            ),
                          ],
                        ),
                        const SizedBox(height: 4),
                        Text(
                          selected.steps.isNotEmpty
                              ? selected.steps.first
                              : selected.sourceDoc,
                          maxLines: 2,
                          overflow: TextOverflow.ellipsis,
                          style: const TextStyle(
                            fontSize: 11.5,
                            height: 1.45,
                            color: FirstAidTokens.textSecondary,
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              ],
            ),
          ),
        ),
      ],
    );
  }
}
