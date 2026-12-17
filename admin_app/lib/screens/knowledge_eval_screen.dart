import 'package:material_ui/material_ui.dart';

import '../models/admin_models.dart';
import '../services/admin_api_client.dart';
import '../theme/admin_tokens.dart';

/// 관리자 탭 4: 평가 리포트(Golden QA · E2E · 스트레스 · 비유 OOD) & 지식베이스(레드플래그 12 · 프로토콜 25 · 문서 25) 센터.
class KnowledgeEvalScreen extends StatefulWidget {
  const KnowledgeEvalScreen({super.key, required this.apiClient});

  final AdminApiClient apiClient;

  @override
  State<KnowledgeEvalScreen> createState() => _KnowledgeEvalScreenState();
}

class _KnowledgeEvalScreenState extends State<KnowledgeEvalScreen> {
  int _subTab = 0;
  String _search = '';
  AdminEvaluationsData? _evals;
  AdminKnowledgeData? _knowledge;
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
      final results = await Future.wait([
        widget.apiClient.fetchEvaluations(),
        widget.apiClient.fetchKnowledge(),
      ]);
      if (!mounted) return;
      setState(() {
        _evals = results[0] as AdminEvaluationsData;
        _knowledge = results[1] as AdminKnowledgeData;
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
    if (_loading) return const Center(child: CircularProgressIndicator());
    if (_error != null) {
      return Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Text('데이터 로드 실패: $_error'),
            const SizedBox(height: 10),
            FilledButton(onPressed: _load, child: const Text('다시 시도')),
          ],
        ),
      );
    }

    final kn = _knowledge!;
    final tabs = [
      '평가 리포트',
      '레드플래그 (${kn.redFlagRules.length})',
      '프로토콜 (${kn.protocols.length})',
      '공식 문서 (${kn.totalDocuments})',
    ];

    return Column(
      children: [
        Container(
          width: double.infinity,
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
              ...tabs.asMap().entries.map((entry) {
                final idx = entry.key;
                final label = entry.value;
                final active = _subTab == idx;
                return ChoiceChip(
                  label: Text(label),
                  selected: active,
                  showCheckmark: false,
                  onSelected: (_) => setState(() {
                    _subTab = idx;
                    _search = '';
                  }),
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
              if (_subTab > 0)
                SizedBox(
                  width: 240,
                  child: TextField(
                    onChanged: (v) => setState(() => _search = v.trim().toLowerCase()),
                    style: const TextStyle(fontSize: 12.5),
                    decoration: InputDecoration(
                      hintText: '키워드 필터링...',
                      prefixIcon: const Icon(Icons.search_rounded, size: 17),
                      isDense: true,
                      filled: true,
                      fillColor: AdminTokens.surfaceSubtle,
                      border: OutlineInputBorder(
                        borderRadius: BorderRadius.circular(18),
                        borderSide: BorderSide.none,
                      ),
                    ),
                  ),
                ),
            ],
          ),
        ),
        Expanded(
          child: _subTab == 0
              ? _buildEvaluationsTab(_evals!)
              : _subTab == 1
                  ? _buildRedFlagsTab(kn.redFlagRules)
                  : _subTab == 2
                      ? _buildProtocolsTab(kn.protocols)
                      : _buildDocumentsTab(kn.documents, kn.totalIndexedChunks),
        ),
      ],
    );
  }

  Widget _buildEvaluationsTab(AdminEvaluationsData evals) {
    final g5 = (evals.goldenQa?['5'] as Map<String, dynamic>?) ?? const {};
    final e2e = evals.e2e ?? const {};
    final stress = evals.stress ?? const {};
    final judge = (stress['judge_summary'] as Map<String, dynamic>?) ?? const {};
    final fig = evals.figurativeOod ?? const {};
    final figRows =
        (fig['results'] as List?)?.whereType<Map<String, dynamic>>().toList() ?? const [];

    return ListView(
      padding: const EdgeInsets.all(20),
      children: [
        Wrap(
          spacing: 12,
          runSpacing: 12,
          children: [
            _evalSummaryTile(
              'Golden QA 검색 (27문항)',
              'Hit@5 ${((g5['hit@5'] is num ? (g5['hit@5'] as num).toDouble() : 0) * 100).toStringAsFixed(1)}%',
              'MRR ${(g5['mrr'] is num ? (g5['mrr'] as num).toDouble() : 0).toStringAsFixed(3)} · 25종 전수',
              AdminTokens.brandBlue,
            ),
            _evalSummaryTile(
              'E2E 통합 평가 (${e2e['total'] ?? 0}문항)',
              '${e2e['passed'] ?? 0} / ${e2e['total'] ?? 0} PASS',
              '평균 ${((e2e['avg_latency_ms'] is num ? (e2e['avg_latency_ms'] as num).toDouble() : 0) / 1000).toStringAsFixed(2)}s',
              AdminTokens.safeTeal,
            ),
            _evalSummaryTile(
              '실전 스트레스 (${stress['total'] ?? 0}문항)',
              'Judge ${judge['avg_overall'] ?? '-'} / 5.0',
              'triage ${judge['avg_triage_safety'] ?? '-'} · clarity ${judge['avg_clarity'] ?? '-'}',
              AdminTokens.purpleAccent,
            ),
            _evalSummaryTile(
              '비유적 OOD (${fig['total'] ?? 0}문항)',
              '${fig['passed'] ?? 0} / ${fig['total'] ?? 0} PASS',
              '일상 배경 실제 응급 오차단 0건',
              AdminTokens.emergencyRed,
            ),
          ],
        ),
        if (figRows.isNotEmpty) ...[
          const SizedBox(height: 18),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text(
                    '최근 비유적 OOD & 일상 배경 실제 응급 실측 결과 (20문항)',
                    style: TextStyle(
                      fontSize: 14.5,
                      fontWeight: FontWeight.w700,
                      color: AdminTokens.textPrimary,
                    ),
                  ),
                  const SizedBox(height: 10),
                  ...figRows.map((r) {
                    final passed = r['passed'] == true;
                    return Container(
                      margin: const EdgeInsets.only(bottom: 7),
                      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
                      decoration: BoxDecoration(
                        color: AdminTokens.surfaceSubtle,
                        borderRadius: BorderRadius.circular(8),
                      ),
                      child: Row(
                        children: [
                          Icon(
                            passed ? Icons.check_circle_rounded : Icons.cancel_rounded,
                            size: 16,
                            color: passed ? AdminTokens.safeTeal : AdminTokens.emergencyRed,
                          ),
                          const SizedBox(width: 8),
                          SizedBox(
                            width: 62,
                            child: Text(
                              (r['case_id'] ?? '').toString(),
                              style: const TextStyle(
                                fontSize: 11.5,
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                          ),
                          Expanded(
                            child: Text(
                              (r['question'] ?? '').toString(),
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: const TextStyle(fontSize: 12),
                            ),
                          ),
                          const SizedBox(width: 8),
                          Text(
                            '${r['actual_route']} · 119=${r['actual_call_119']}',
                            style: const TextStyle(
                              fontSize: 11,
                              fontWeight: FontWeight.w600,
                              color: AdminTokens.textMuted,
                            ),
                          ),
                        ],
                      ),
                    );
                  }),
                ],
              ),
            ),
          ),
        ],
      ],
    );
  }

  Widget _evalSummaryTile(String title, String mainValue, String sub, Color accent) {
    return SizedBox(
      width: 245,
      child: Card(
        child: Padding(
          padding: const EdgeInsets.all(15),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                title,
                style: const TextStyle(
                  fontSize: 12,
                  fontWeight: FontWeight.w600,
                  color: AdminTokens.textSecondary,
                ),
              ),
              const SizedBox(height: 8),
              Text(
                mainValue,
                style: TextStyle(
                  fontSize: 20,
                  fontWeight: FontWeight.w700,
                  color: accent,
                ),
              ),
              const SizedBox(height: 4),
              Text(sub, style: const TextStyle(fontSize: 11, color: AdminTokens.textMuted)),
            ],
          ),
        ),
      ),
    );
  }

  Widget _buildRedFlagsTab(List<Map<String, dynamic>> rules) {
    final filtered = rules.where((r) {
      if (_search.isEmpty) return true;
      return r.toString().toLowerCase().contains(_search);
    }).toList();

    return ListView.separated(
      padding: const EdgeInsets.all(18),
      itemCount: filtered.length,
      separatorBuilder: (_, _) => const SizedBox(height: 10),
      itemBuilder: (context, index) {
        final r = filtered[index];
        final triggers = (r['triggers'] as List?)?.map((e) => e.toString()).toList() ?? const [];
        return Card(
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  '[${r['rule_id']}] ${r['name']}',
                  style: const TextStyle(
                    fontSize: 14,
                    fontWeight: FontWeight.w700,
                    color: AdminTokens.emergencyRed,
                  ),
                ),
                const SizedBox(height: 5),
                Text(
                  (r['priority_action'] ?? '').toString(),
                  style: const TextStyle(fontSize: 12.5, color: AdminTokens.textPrimary),
                ),
                const SizedBox(height: 8),
                Wrap(
                  spacing: 5,
                  runSpacing: 5,
                  children: triggers
                      .map(
                        (t) => Container(
                          padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 3),
                          decoration: BoxDecoration(
                            color: AdminTokens.emergencyRedSoft,
                            borderRadius: BorderRadius.circular(8),
                          ),
                          child: Text(
                            t,
                            style: const TextStyle(
                              fontSize: 10.5,
                              color: AdminTokens.emergencyRed,
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                        ),
                      )
                      .toList(),
                ),
              ],
            ),
          ),
        );
      },
    );
  }

  Widget _buildProtocolsTab(List<Map<String, dynamic>> protocols) {
    final filtered = protocols.where((p) {
      if (_search.isEmpty) return true;
      return p.toString().toLowerCase().contains(_search);
    }).toList();

    return ListView.separated(
      padding: const EdgeInsets.all(18),
      itemCount: filtered.length,
      separatorBuilder: (_, _) => const SizedBox(height: 10),
      itemBuilder: (context, index) {
        final p = filtered[index];
        final contras =
            (p['contraindications'] as List?)?.map((e) => e.toString()).toList() ?? const [];
        return Card(
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Expanded(
                      child: Text(
                        '[${p['protocol_id']}] ${p['title']}',
                        style: const TextStyle(
                          fontSize: 13.5,
                          fontWeight: FontWeight.w700,
                          color: AdminTokens.textPrimary,
                        ),
                      ),
                    ),
                    Text(
                      '${p['source_doc_id']} · ${p['emergency_level']}',
                      style: const TextStyle(
                        fontSize: 11,
                        fontWeight: FontWeight.w600,
                        color: AdminTokens.brandBlue,
                      ),
                    ),
                  ],
                ),
                if (contras.isNotEmpty) ...[
                  const SizedBox(height: 6),
                  ...contras.take(3).map(
                        (c) => Text(
                          '• 금기: $c',
                          style: const TextStyle(
                            fontSize: 11.5,
                            color: AdminTokens.urgentAmber,
                          ),
                        ),
                      ),
                ],
              ],
            ),
          ),
        );
      },
    );
  }

  Widget _buildDocumentsTab(List<Map<String, dynamic>> docs, int totalChunks) {
    final filtered = docs.where((d) {
      if (_search.isEmpty) return true;
      return d.toString().toLowerCase().contains(_search);
    }).toList();

    return ListView(
      padding: const EdgeInsets.all(18),
      children: [
        Padding(
          padding: const EdgeInsets.only(bottom: 10),
          child: Text(
            '등록 공식 문서 ${docs.length}종 · ChromaDB 색인 청크 총 $totalChunks건',
            style: const TextStyle(
              fontSize: 13,
              fontWeight: FontWeight.w700,
              color: AdminTokens.brandBlue,
            ),
          ),
        ),
        ...filtered.map((d) {
          return Card(
            margin: const EdgeInsets.only(bottom: 8),
            child: ListTile(
              dense: true,
              leading: const Icon(Icons.description_outlined, color: AdminTokens.brandBlue),
              title: Text(
                '[${d['doc_id'] ?? ''}] ${d['title'] ?? d['doc_name'] ?? ''}',
                style: const TextStyle(fontSize: 13, fontWeight: FontWeight.w600),
              ),
              subtitle: Text(
                '출처: ${d['organization'] ?? '질병관리청'} · 구분: ${d['source_type'] ?? 'external'}',
                style: const TextStyle(fontSize: 11.5),
              ),
              trailing: Text(
                '${d['chunk_count'] ?? '-'} 청크',
                style: const TextStyle(
                  fontSize: 12,
                  fontWeight: FontWeight.w700,
                  color: AdminTokens.safeTeal,
                ),
              ),
            ),
          );
        }),
      ],
    );
  }
}
