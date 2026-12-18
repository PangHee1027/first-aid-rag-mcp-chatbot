import 'package:material_ui/material_ui.dart';

import '../models/models.dart';
import '../services/api_client.dart';
import '../theme/first_aid_tokens.dart';
import '../widgets/action_step_card.dart';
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
  List<EmergencyProtocolModel> _protocols = OfflineFallbackProtocols.protocols;
  String _selectedSituation = 'cpr';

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
          _protocols = data.protocols;
        });
      }
    } catch (_) {
      // 오프라인/백엔드 미실행 시 내장 핵심 프로토콜 유지
    }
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
    final guide = ParsedFirstAidGuide(
      immediateNote: proto.keyMetrics.values.isNotEmpty
          ? proto.keyMetrics.values.join(' · ')
          : '',
      steps: proto.steps,
      cautions: proto.contraindications,
      rawText: proto.steps.join('\n'),
    );

    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      backgroundColor: FirstAidTokens.surfaceCard,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(24)),
      ),
      builder: (context) {
        return DraggableScrollableSheet(
          initialChildSize: 0.78,
          maxChildSize: 0.94,
          minChildSize: 0.50,
          expand: false,
          builder: (context, scrollCtrl) {
            return ListView(
              controller: scrollCtrl,
              padding: const EdgeInsets.fromLTRB(20, 12, 20, 28),
              children: [
                Center(
                  child: Container(
                    width: 36,
                    height: 4,
                    decoration: BoxDecoration(
                      color: FirstAidTokens.borderDefault,
                      borderRadius: BorderRadius.circular(99),
                    ),
                  ),
                ),
                const SizedBox(height: 16),
                Align(
                  alignment: Alignment.centerLeft,
                  child: SeverityBadge(
                    emergencyLevel: proto.emergencyLevel,
                    call119: proto.call119,
                  ),
                ),
                const SizedBox(height: 10),
                Text(
                  proto.title,
                  style: const TextStyle(
                    fontSize: 27,
                    fontWeight: FontWeight.w700,
                    color: FirstAidTokens.textPrimary,
                    letterSpacing: -0.6,
                  ),
                ),
                const SizedBox(height: 16),
                if (proto.call119) ...[
                  SizedBox(
                    width: double.infinity,
                    height: 56,
                    child: FilledButton.icon(
                      onPressed: () =>
                          launchPhoneCall(context, '119', label: '119 긴급 신고'),
                      style: FilledButton.styleFrom(
                        backgroundColor: FirstAidTokens.emergencyRed,
                        foregroundColor: FirstAidTokens.textInverse,
                        elevation: 0,
                        shape: RoundedRectangleBorder(
                          borderRadius: BorderRadius.circular(16),
                        ),
                      ),
                      icon: const Icon(Icons.phone_in_talk_rounded, size: 22),
                      label: const Text(
                        '지금 바로 119 전화 연결',
                        style: TextStyle(fontSize: 19, fontWeight: FontWeight.w700),
                      ),
                    ),
                  ),
                  const SizedBox(height: 16),
                ],
                ActionStepGuideCard(
                  guide: guide,
                  isEmergency: proto.call119,
                ),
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
        borderRadius: BorderRadius.vertical(top: Radius.circular(24)),
      ),
      builder: (context) {
        return DraggableScrollableSheet(
          initialChildSize: 0.80,
          maxChildSize: 0.94,
          expand: false,
          builder: (context, scrollCtrl) {
            return Column(
              children: [
                const SizedBox(height: 12),
                Container(
                  width: 36,
                  height: 4,
                  decoration: BoxDecoration(
                    color: FirstAidTokens.borderDefault,
                    borderRadius: BorderRadius.circular(99),
                  ),
                ),
                const SizedBox(height: 14),
                Text(
                  '응급 가이드 (${_protocols.length}종)',
                  style: const TextStyle(
                    fontSize: 22,
                    fontWeight: FontWeight.w700,
                    color: FirstAidTokens.textPrimary,
                    letterSpacing: -0.4,
                  ),
                ),
                const SizedBox(height: 14),
                Expanded(
                  child: ListView.separated(
                    controller: scrollCtrl,
                    padding: const EdgeInsets.fromLTRB(20, 4, 20, 24),
                    itemCount: _protocols.length,
                    separatorBuilder: (_, _) => const SizedBox(height: 10),
                    itemBuilder: (context, idx) {
                      final p = _protocols[idx];
                      return Material(
                        color: FirstAidTokens.surfaceSubtle,
                        borderRadius: BorderRadius.circular(18),
                        clipBehavior: Clip.antiAlias,
                        child: ListTile(
                          contentPadding: const EdgeInsets.symmetric(
                            horizontal: 16,
                            vertical: 8,
                          ),
                          leading: Icon(
                            _iconForSituation(p.situation),
                            size: 26,
                            color: _accentForProtocol(p),
                          ),
                          title: Text(
                            p.title,
                            style: const TextStyle(
                              fontSize: 19,
                              fontWeight: FontWeight.w700,
                              color: FirstAidTokens.textPrimary,
                            ),
                          ),
                          trailing: const Icon(
                            Icons.chevron_right_rounded,
                            size: 24,
                            color: FirstAidTokens.textMuted,
                          ),
                          onTap: () {
                            Navigator.pop(context);
                            setState(() => _selectedSituation = p.situation);
                            _openProtocolSheet(p);
                          },
                        ),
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

    return Column(
      children: [
        EmergencyHeaderBar(
          title: '119 홈',
          trailingExtra: Tooltip(
            message: '서버 주소 설정',
            child: InkWell(
              borderRadius: BorderRadius.circular(FirstAidTokens.radiusPill),
              onTap: _openServerConfigDialog,
              child: Container(
                width: 40,
                height: 40,
                alignment: Alignment.center,
                decoration: const BoxDecoration(
                  color: FirstAidTokens.surfaceSubtle,
                  shape: BoxShape.circle,
                ),
                child: const Icon(
                  Icons.tune_rounded,
                  size: 20,
                  color: FirstAidTokens.textSecondary,
                ),
              ),
            ),
          ),
        ),
        Expanded(
          child: RefreshIndicator(
            onRefresh: _loadProtocols,
            child: ListView(
              padding: const EdgeInsets.fromLTRB(20, 18, 20, 24),
              children: [
                // 1. 초대형 119 히어로 카드 (장문 설명 제거 -> 1줄 큰 제목 + 대형 버튼)
                Container(
                  padding: const EdgeInsets.all(22),
                  decoration: BoxDecoration(
                    color: FirstAidTokens.emergencyRed,
                    borderRadius: BorderRadius.circular(24),
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const Text(
                        '생명이 위급한 상황인가요?',
                        style: TextStyle(
                          fontSize: 25,
                          fontWeight: FontWeight.w700,
                          color: FirstAidTokens.textInverse,
                          letterSpacing: -0.6,
                        ),
                      ),
                      const SizedBox(height: 18),
                      Row(
                        children: [
                          Expanded(
                            flex: 3,
                            child: SizedBox(
                              height: 56,
                              child: FilledButton(
                                onPressed: () => launchPhoneCall(
                                  context,
                                  '119',
                                  label: '119 긴급 신고',
                                ),
                                style: FilledButton.styleFrom(
                                  backgroundColor: FirstAidTokens.surfaceCard,
                                  foregroundColor: FirstAidTokens.emergencyRed,
                                  elevation: 0,
                                  shape: RoundedRectangleBorder(
                                    borderRadius: BorderRadius.circular(16),
                                  ),
                                ),
                                child: const Text(
                                  '119 전화',
                                  style: TextStyle(
                                    fontSize: 20,
                                    fontWeight: FontWeight.w700,
                                  ),
                                ),
                              ),
                            ),
                          ),
                          const SizedBox(width: 10),
                          Expanded(
                            flex: 2,
                            child: SizedBox(
                              height: 56,
                              child: FilledButton(
                                onPressed: widget.onNavigateToChat,
                                style: FilledButton.styleFrom(
                                  backgroundColor:
                                      Colors.white.withValues(alpha: 0.20),
                                  foregroundColor: FirstAidTokens.textInverse,
                                  elevation: 0,
                                  shape: RoundedRectangleBorder(
                                    borderRadius: BorderRadius.circular(16),
                                  ),
                                ),
                                child: const Text(
                                  '증상 입력',
                                  style: TextStyle(
                                    fontSize: 18,
                                    fontWeight: FontWeight.w700,
                                  ),
                                ),
                              ),
                            ),
                          ),
                        ],
                      ),
                    ],
                  ),
                ),
                const SizedBox(height: 26),

                // 2. 상황별 단계별 가이드 그리드 (큰 글씨 제목만 남기고 중복 카드·칩 제거)
                Row(
                  mainAxisAlignment: MainAxisAlignment.spaceBetween,
                  children: [
                    const Text(
                      '응급처치 가이드',
                      style: TextStyle(
                        fontSize: 21,
                        fontWeight: FontWeight.w700,
                        color: FirstAidTokens.textPrimary,
                        letterSpacing: -0.4,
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
                        '전체 ›',
                        style: TextStyle(
                          fontSize: 17.5,
                          fontWeight: FontWeight.w700,
                          color: FirstAidTokens.brandBlue,
                        ),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 14),
                GridView.builder(
                  shrinkWrap: true,
                  physics: const NeverScrollableScrollPhysics(),
                  itemCount: quickList.length,
                  gridDelegate: const SliverGridDelegateWithFixedCrossAxisCount(
                    crossAxisCount: 2,
                    mainAxisSpacing: 12,
                    crossAxisSpacing: 12,
                    childAspectRatio: 1.38,
                  ),
                  itemBuilder: (context, idx) {
                    final p = quickList[idx];
                    final isSelected = p.situation == _selectedSituation;
                    final accent = _accentForProtocol(p);

                    return Material(
                      color: isSelected
                          ? FirstAidTokens.emergencyRedSoft
                          : FirstAidTokens.surfaceCard,
                      borderRadius: BorderRadius.circular(22),
                      clipBehavior: Clip.antiAlias,
                      child: InkWell(
                        onTap: () {
                          setState(() => _selectedSituation = p.situation);
                          _openProtocolSheet(p);
                        },
                        child: Padding(
                          padding: const EdgeInsets.all(18),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            mainAxisAlignment: MainAxisAlignment.spaceBetween,
                            children: [
                              Row(
                                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                                children: [
                                  Icon(
                                    _iconForSituation(p.situation),
                                    size: 28,
                                    color: accent,
                                  ),
                                  Text(
                                    p.call119 ? '119' : '응급',
                                    style: TextStyle(
                                      fontSize: 15,
                                      fontWeight: FontWeight.w700,
                                      color: accent,
                                    ),
                                  ),
                                ],
                              ),
                              Text(
                                p.title,
                                maxLines: 2,
                                overflow: TextOverflow.ellipsis,
                                style: const TextStyle(
                                  fontSize: 19.5,
                                  height: 1.25,
                                  fontWeight: FontWeight.w700,
                                  color: FirstAidTokens.textPrimary,
                                  letterSpacing: -0.4,
                                ),
                              ),
                            ],
                          ),
                        ),
                      ),
                    );
                  },
                ),
              ],
            ),
          ),
        ),
      ],
    );
  }
}
