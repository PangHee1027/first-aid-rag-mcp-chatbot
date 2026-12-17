import 'package:material_ui/material_ui.dart';

import '../models/admin_models.dart';
import '../services/admin_api_client.dart';
import '../theme/admin_tokens.dart';

/// 관리자 탭 3: Triage · RAG 검색 실시간 디버거 (세션 오염 없이 파이프라인 단계 해부).
class DebuggerScreen extends StatefulWidget {
  const DebuggerScreen({super.key, required this.apiClient});

  final AdminApiClient apiClient;

  @override
  State<DebuggerScreen> createState() => _DebuggerScreenState();
}

class _DebuggerScreenState extends State<DebuggerScreen> {
  final TextEditingController _queryController = TextEditingController();
  DebugInspectResult? _result;
  bool _running = false;
  String? _error;

  static const List<(String, String)> _presets = [
    ('비유 OOD 테스트', '지금 내 옆에 짝 사랑에게 선 그어져서 눈물을 흘리며 쓰러져 가는 사람이 있어.'),
    ('호흡곤란 RF-12', '땅콩 알레르기인데 점점 숨 쉬기 힘들어하는거 같아'),
    ('심정지 RF-01', '사람이 갑자기 쓰러져서 의식이 없고 숨을 안 쉬어요'),
    ('일상배경 뇌졸중', '주식 차트 보던 아버지가 갑자기 한쪽 팔에 힘이 빠지고 말이 어눌해요'),
    ('화상 물집', '뜨거운 물에 손등을 데여 물집이 생겼는데 터뜨려도 되나요?'),
  ];

  @override
  void dispose() {
    _queryController.dispose();
    super.dispose();
  }

  Future<void> _runInspect([String? overrideQuery]) async {
    final q = (overrideQuery ?? _queryController.text).trim();
    if (q.isEmpty || _running) return;
    if (overrideQuery != null) {
      _queryController.text = overrideQuery;
    }

    setState(() {
      _running = true;
      _error = null;
    });
    try {
      final res = await widget.apiClient.inspectQuery(query: q, topK: 6);
      if (!mounted) return;
      setState(() {
        _result = res;
        _running = false;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _error = e.toString().replaceFirst('Exception: ', '');
        _running = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    return ListView(
      padding: const EdgeInsets.all(20),
      children: [
        const Text(
          'Triage · RAG 검색 실시간 디버거',
          style: TextStyle(
            fontSize: 20,
            fontWeight: FontWeight.w700,
            color: AdminTokens.textPrimary,
          ),
        ),
        const SizedBox(height: 4),
        const Text(
          '사용자 세션을 오염시키지 않고 1단계 OOD/비유 신호, 12종 레드플래그, 25종 프로토콜, ChromaDB+BM25 Top-K 청크 유사도를 즉시 해부합니다.',
          style: TextStyle(fontSize: 12.5, color: AdminTokens.textMuted),
        ),
        const SizedBox(height: 14),

        // 입력 카드
        Card(
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Expanded(
                      child: TextField(
                        key: const ValueKey('debug_query_input'),
                        controller: _queryController,
                        onSubmitted: (_) => _runInspect(),
                        decoration: InputDecoration(
                          hintText: '검증할 응급 질문 또는 비유적 OOD 문장을 입력하세요...',
                          filled: true,
                          fillColor: AdminTokens.surfaceSubtle,
                          border: OutlineInputBorder(
                            borderRadius: BorderRadius.circular(10),
                            borderSide: BorderSide.none,
                          ),
                        ),
                      ),
                    ),
                    const SizedBox(width: 10),
                    FilledButton.icon(
                      key: const ValueKey('debug_run_button'),
                      onPressed: _running ? null : _runInspect,
                      icon: _running
                          ? const SizedBox(
                              width: 16,
                              height: 16,
                              child: CircularProgressIndicator(
                                strokeWidth: 2,
                                color: Colors.white,
                              ),
                            )
                          : const Icon(Icons.bug_report_outlined, size: 18),
                      label: const Text('분석 실행'),
                    ),
                  ],
                ),
                const SizedBox(height: 10),
                Wrap(
                  spacing: 6,
                  runSpacing: 6,
                  children: _presets.map((p) {
                    final (label, query) = p;
                    return ActionChip(
                      label: Text(label, style: const TextStyle(fontSize: 11.5)),
                      backgroundColor: AdminTokens.surfaceSubtle,
                      side: const BorderSide(color: AdminTokens.borderDefault),
                      onPressed: _running ? null : () => _runInspect(query),
                    );
                  }).toList(),
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 16),

        if (_error != null)
          Card(
            color: AdminTokens.emergencyRedSoft,
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Text(
                '디버그 실행 오류: $_error',
                style: const TextStyle(color: AdminTokens.emergencyRed),
              ),
            ),
          ),

        if (_result != null) ...[
          _buildTriageSummaryCard(_result!),
          const SizedBox(height: 14),
          _buildChunksCard(_result!),
        ],
      ],
    );
  }

  Widget _buildTriageSummaryCard(DebugInspectResult res) {
    final t = res.triage;
    final isOod = t['is_ood'] == true;
    final call119 = t['call_119'] == true;
    final figSig = t['has_figurative_signal'] == true;
    final expMed = t['has_explicit_medical_context'] == true;
    final redFlags = (t['red_flags'] as List?)?.whereType<Map<String, dynamic>>().toList() ?? const [];
    final protos =
        (t['matched_protocols'] as List?)?.whereType<Map<String, dynamic>>().toList() ?? const [];

    return Card(
      key: const ValueKey('debug_triage_result_card'),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                const Expanded(
                  child: Text(
                    '1단계 Triage · OOD · 레드플래그 판정',
                    style: TextStyle(
                      fontSize: 15,
                      fontWeight: FontWeight.w700,
                      color: AdminTokens.textPrimary,
                    ),
                  ),
                ),
                Text(
                  'Triage ${res.triageMs}ms · 검색 ${res.retrievalMs}ms',
                  style: const TextStyle(fontSize: 11.5, color: AdminTokens.textMuted),
                ),
              ],
            ),
            const SizedBox(height: 12),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                _flagPill(
                  isOod ? '1단계 OOD 차단됨' : '응급 도메인 통과',
                  isOod ? AdminTokens.purpleAccent : AdminTokens.safeTeal,
                  isOod ? AdminTokens.purpleSoft : AdminTokens.safeTealSoft,
                ),
                _flagPill(
                  call119 ? '119 신고 권고 (TRUE)' : '119 미해당 (FALSE)',
                  call119 ? AdminTokens.emergencyRed : AdminTokens.textSecondary,
                  call119 ? AdminTokens.emergencyRedSoft : AdminTokens.surfaceSubtle,
                ),
                _flagPill(
                  '비유 의심 신호: ${figSig ? 'ON (llm_guard 강제)' : 'OFF'}',
                  figSig ? AdminTokens.urgentAmber : AdminTokens.textMuted,
                  figSig ? AdminTokens.urgentAmberSoft : AdminTokens.surfaceSubtle,
                ),
                _flagPill(
                  '명시적 의료 단서: ${expMed ? 'ON (오차단 보호)' : 'OFF'}',
                  expMed ? AdminTokens.brandBlue : AdminTokens.textMuted,
                  expMed ? AdminTokens.brandBlueSoft : AdminTokens.surfaceSubtle,
                ),
                _flagPill(
                  '응급도: ${t['emergency_level'] ?? 'standard'}',
                  AdminTokens.textPrimary,
                  AdminTokens.surfaceSubtle,
                ),
              ],
            ),
            if (t['ood_reason'] != null) ...[
              const SizedBox(height: 10),
              Text(
                'OOD 차단 사유: ${t['ood_reason']}',
                style: const TextStyle(
                  fontSize: 12.5,
                  fontWeight: FontWeight.w600,
                  color: AdminTokens.purpleAccent,
                ),
              ),
            ],
            if (redFlags.isNotEmpty) ...[
              const SizedBox(height: 12),
              const Text(
                '매칭된 119 레드플래그',
                style: TextStyle(
                  fontSize: 12.5,
                  fontWeight: FontWeight.w700,
                  color: AdminTokens.emergencyRed,
                ),
              ),
              const SizedBox(height: 6),
              ...redFlags.map((rf) {
                return Container(
                  width: double.infinity,
                  margin: const EdgeInsets.only(bottom: 6),
                  padding: const EdgeInsets.all(10),
                  decoration: BoxDecoration(
                    color: AdminTokens.emergencyRedSoft,
                    borderRadius: BorderRadius.circular(10),
                    border: Border.all(color: AdminTokens.emergencyRedBorder),
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        '[${rf['rule_id']}] ${rf['name']}  (트리거: "${rf['matched_trigger']}")',
                        style: const TextStyle(
                          fontSize: 12,
                          fontWeight: FontWeight.w700,
                          color: AdminTokens.emergencyRed,
                        ),
                      ),
                      const SizedBox(height: 3),
                      Text(
                        (rf['priority_action'] ?? '').toString(),
                        style: const TextStyle(fontSize: 11.5, color: AdminTokens.textPrimary),
                      ),
                    ],
                  ),
                );
              }),
            ],
            if (protos.isNotEmpty) ...[
              const SizedBox(height: 10),
              const Text(
                '매칭된 정형 프로토콜',
                style: TextStyle(
                  fontSize: 12.5,
                  fontWeight: FontWeight.w700,
                  color: AdminTokens.brandBlue,
                ),
              ),
              const SizedBox(height: 6),
              Wrap(
                spacing: 6,
                runSpacing: 6,
                children: protos
                    .map(
                      (p) => _flagPill(
                        '${p['protocol_id']} · ${p['title']} (${p['source_doc_id']})',
                        AdminTokens.brandBlue,
                        AdminTokens.brandBlueSoft,
                      ),
                    )
                    .toList(),
              ),
            ],
          ],
        ),
      ),
    );
  }

  Widget _buildChunksCard(DebugInspectResult res) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              'ChromaDB + 한국어 BM25/RRF Top-${res.chunks.length} 검색 청크',
              style: const TextStyle(
                fontSize: 15,
                fontWeight: FontWeight.w700,
                color: AdminTokens.textPrimary,
              ),
            ),
            const SizedBox(height: 10),
            if (res.retrievalError != null)
              Text(
                '검색 오류: ${res.retrievalError}',
                style: const TextStyle(color: AdminTokens.emergencyRed),
              )
            else if (res.chunks.isEmpty)
              const Text(
                'OOD 차단되었거나 검색된 청크가 없습니다.',
                style: TextStyle(fontSize: 12.5, color: AdminTokens.textMuted),
              )
            else
              ...res.chunks.asMap().entries.map((entry) {
                final rank = entry.key + 1;
                final c = entry.value;
                return Container(
                  margin: const EdgeInsets.only(bottom: 10),
                  padding: const EdgeInsets.all(12),
                  decoration: BoxDecoration(
                    color: AdminTokens.surfaceSubtle,
                    borderRadius: BorderRadius.circular(10),
                    border: Border.all(color: AdminTokens.borderDefault),
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Wrap(
                        spacing: 8,
                        runSpacing: 4,
                        crossAxisAlignment: WrapCrossAlignment.center,
                        children: [
                          Text(
                            '#$rank  ${c.docName}${c.page.isNotEmpty ? ' (${c.page})' : ''}',
                            style: const TextStyle(
                              fontSize: 12.5,
                              fontWeight: FontWeight.w700,
                              color: AdminTokens.textPrimary,
                            ),
                          ),
                          _flagPill(
                            'Dense ${c.score.toStringAsFixed(3)}',
                            AdminTokens.brandBlue,
                            AdminTokens.brandBlueSoft,
                          ),
                          _flagPill(
                            'Lex ${c.lexicalOverlap.toStringAsFixed(2)}',
                            AdminTokens.safeTeal,
                            AdminTokens.safeTealSoft,
                          ),
                          _flagPill(
                            'RRF ${c.rrfScore.toStringAsFixed(4)}',
                            AdminTokens.purpleAccent,
                            AdminTokens.purpleSoft,
                          ),
                        ],
                      ),
                      const SizedBox(height: 6),
                      Text(
                        c.textPreview,
                        style: const TextStyle(
                          fontSize: 12,
                          height: 1.45,
                          color: AdminTokens.textSecondary,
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

  Widget _flagPill(String text, Color fg, Color bg) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 4),
      decoration: BoxDecoration(
        color: bg,
        borderRadius: BorderRadius.circular(16),
      ),
      child: Text(
        text,
        style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w700, color: fg),
      ),
    );
  }
}
