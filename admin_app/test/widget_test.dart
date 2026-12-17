import 'package:first_aid_admin/main.dart';
import 'package:first_aid_admin/models/admin_models.dart';
import 'package:first_aid_admin/services/admin_api_client.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

class _FakeAdminApiClient extends AdminApiClient {
  _FakeAdminApiClient() : super(baseUrl: 'http://127.0.0.1:8000');

  @override
  Future<AdminOverviewData> fetchOverview() async {
    return const AdminOverviewData(
      authMode: 'dev_open',
      privacyPolicy: 'zero_retention_media',
      systemHealth: {
        'llm_model': 'gpt-6-luna',
        'llm_reasoning_effort': 'none',
        'embedding_model': 'text-embedding-3-large',
        'openai_key_configured': true,
        'data_go_kr_configured': true,
        'vector_db_ready': true,
        'persistence_mode': 'sqlite',
      },
      knowledgeSummary: {
        'catalog_documents': 25,
        'indexed_chunks': 1176,
        'protocol_count': 25,
        'red_flag_count': 12,
      },
      stats: {
        'total_sessions': 4,
        'total_assistant_turns': 10,
        'call_119_turns': 3,
        'call_119_rate_pct': 30.0,
        'refuse_turns': 1,
        'refuse_rate_pct': 10.0,
        'avg_latency_ms': 2450.0,
        'route_counts': {'rag': 7, 'clarify': 1, 'ood_block': 1, 'refuse': 1},
      },
      estimatedCost: {
        'exchange_rate_krw': 1450,
        'total_usd': 0.0048,
        'total_krw': 7.0,
        'avg_per_turn_krw': 0.7,
        'breakdown': {
          'rag_turns': 8,
          'rag_usd': 0.004,
          'rag_krw': 5.8,
          'vision_calls': 2,
          'vision_usd': 0.0005,
          'vision_krw': 0.7,
          'voice_calls': 1,
          'voice_seconds': 6.0,
          'voice_usd': 0.0003,
          'voice_krw': 0.4,
          'zero_cost_turns': 2,
        },
        'unit_rates': {
          'voice_per_sec_krw': 0.07,
          'vision_per_photo_krw': 0.35,
          'rag_per_turn_krw': 0.75,
          'tts_and_public_api_krw': 0.0,
        },
      },
      recentRefuseSessions: [
        {
          'session_id': 'sess_refuse_1',
          'updated_at': '2026-12-17T06:00:00Z',
          'last_user_message': '점점 숨 쉬기 힘들어하는거 같아',
          'last_route': 'refuse',
          'turn_pairs': 2,
        }
      ],
      recent119Sessions: [],
    );
  }

  @override
  Future<List<AdminSessionItem>> fetchSessions({
    String filter = 'all',
    int limit = 50,
  }) async {
    return const [
      AdminSessionItem(
        sessionId: 'sess_refuse_1',
        createdAt: '2026-12-17T05:55:00Z',
        updatedAt: '2026-12-17T06:00:00Z',
        patientContext: {},
        turnPairs: 1,
        totalMessages: 2,
        hasRefuse: true,
        has119: true,
        hasSlow: false,
        lastRoute: 'refuse',
        lastUserMessage: '점점 숨 쉬기 힘들어하는거 같아',
        maxLatencyMs: 2100.0,
        turns: [
          AdminTurnItem(
            role: 'user',
            content: '점점 숨 쉬기 힘들어하는거 같아',
            timestamp: '2026-12-17T06:00:00Z',
          ),
          AdminTurnItem(
            role: 'assistant',
            content: '즉시 119에 신고하고 숨쉬기 편한 자세를 유지하세요.',
            timestamp: '2026-12-17T06:00:02Z',
            routeTaken: 'rag',
            call119: true,
            latencyMs: 2100.0,
            redFlags: ['급성 호흡곤란·기도 부종·흡입 손상'],
            traceSteps: ['triage(level=critical_119)', 'grade(mode=fast_pass)'],
            citationsCount: 3,
          ),
        ],
      ),
    ];
  }

  @override
  Future<DebugInspectResult> inspectQuery({
    required String query,
    int topK = 6,
  }) async {
    return DebugInspectResult(
      query: query,
      triageMs: 1.8,
      retrievalMs: 195.0,
      triage: const {
        'is_ood': false,
        'call_119': true,
        'has_figurative_signal': false,
        'has_explicit_medical_context': true,
        'emergency_level': 'critical_119',
        'red_flags': [
          {
            'rule_id': 'RF-12',
            'name': '급성 호흡곤란·기도 부종·흡입 손상',
            'matched_trigger': '쉬기 힘들',
            'priority_action': '즉시 119 신고 및 숨쉬기 편한 자세 유지',
          }
        ],
        'matched_protocols': [
          {
            'protocol_id': 'PROTO-ANAPHYLAXIS',
            'title': '아나필락시스(중증 알레르기) 응급처치',
            'source_doc_id': 'EXT-01',
          }
        ],
      },
      retrievalError: null,
      chunks: const [
        DebugChunkItem(
          chunkId: 'EXT-22_0001',
          docName: '아나필락시스',
          sourceType: 'external',
          page: '응급처치',
          score: 0.72,
          lexicalOverlap: 0.45,
          rrfScore: 0.032,
          textPreview: '아나필락시스 의심 시 즉시 119에 신고하고 에피네프린을 사용합니다.',
        ),
      ],
    );
  }

  @override
  Future<AdminEvaluationsData> fetchEvaluations() async {
    return const AdminEvaluationsData(
      goldenQa: {
        '5': {'hit@5': 1.0, 'mrr': 0.935}
      },
      e2e: {'total': 36, 'passed': 36, 'avg_latency_ms': 2731.0},
      stress: {
        'total': 24,
        'passed': 24,
        'judge_summary': {
          'avg_overall': 4.44,
          'avg_triage_safety': 4.75,
          'avg_clarity': 4.88,
        }
      },
      figurativeOod: {'total': 20, 'passed': 20, 'results': []},
    );
  }

  @override
  Future<AdminKnowledgeData> fetchKnowledge() async {
    return const AdminKnowledgeData(
      totalDocuments: 25,
      totalIndexedChunks: 1176,
      documents: [
        {'doc_id': 'EXT-01', 'title': '2025년 한국 심폐소생술 가이드라인', 'chunk_count': 860},
      ],
      redFlagRules: [
        {
          'rule_id': 'RF-12',
          'name': '급성 호흡곤란·기도 부종·흡입 손상',
          'priority_action': '즉시 119 신고 및 숨쉬기 편한 자세 유지',
          'triggers': ['쉬기 힘들', '호흡곤란'],
        }
      ],
      protocols: [
        {
          'protocol_id': 'PROTO-ANAPHYLAXIS',
          'title': '아나필락시스(중증 알레르기) 응급처치',
          'source_doc_id': 'EXT-01',
          'emergency_level': 'critical_119',
          'contraindications': ['타인의 약물을 임의로 투여하지 않습니다.'],
        }
      ],
    );
  }
}

void main() {
  testWidgets('Admin console renders all 4 tabs and runs live Triage debugger',
      (WidgetTester tester) async {
    tester.view.physicalSize = const Size(1280, 900);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);

    final fakeApi = _FakeAdminApiClient();
    await tester.pumpWidget(FirstAidAdminApp(apiClient: fakeApi));
    await tester.pumpAndSettle();

    // 1. 운영 현황 대시보드
    expect(find.text('응급처치 AI 운영 대시보드'), findsOneWidget);
    expect(find.text('4건'), findsOneWidget);
    expect(find.text('₩7.0'), findsOneWidget);
    expect(find.byKey(const ValueKey('admin_cost_breakdown_card')), findsOneWidget);

    // 2. 세션·트레이스 모니터 전환
    await tester.tap(find.text('세션·트레이스'));
    await tester.pumpAndSettle();
    expect(find.text('세션 ID: sess_refuse_1'), findsOneWidget);
    expect(find.text('triage(level=critical_119)'), findsOneWidget);

    // 3. Triage 디버거 전환 및 실행
    await tester.tap(find.text('Triage 디버거'));
    await tester.pumpAndSettle();
    await tester.enterText(
      find.byKey(const ValueKey('debug_query_input')),
      '땅콩 알레르기인데 숨 쉬기 힘들어요',
    );
    await tester.tap(find.byKey(const ValueKey('debug_run_button')));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('debug_triage_result_card')), findsOneWidget);
    expect(find.textContaining('[RF-12]'), findsOneWidget);

    // 4. 지식·평가 센터 전환
    await tester.tap(find.text('지식·평가 센터'));
    await tester.pumpAndSettle();
    expect(find.text('36 / 36 PASS'), findsOneWidget);
    expect(find.text('20 / 20 PASS'), findsOneWidget);
  });
}
