import 'dart:typed_data';

import 'package:first_aid_mobile/main.dart';
import 'package:first_aid_mobile/models/models.dart';
import 'package:first_aid_mobile/services/api_client.dart';
import 'package:first_aid_mobile/services/history_store.dart';
import 'package:first_aid_mobile/services/photo_service.dart';
import 'package:first_aid_mobile/services/voice_service.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

// 1x1 최소 유효 PNG 바이트 (위젯 테스트 썸네일 렌더링용)
final Uint8List _kTinyPngBytes = Uint8List.fromList([
  0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A, 0x00, 0x00, 0x00, 0x0D,
  0x49, 0x48, 0x44, 0x52, 0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x01,
  0x08, 0x02, 0x00, 0x00, 0x00, 0x90, 0x77, 0x53, 0xDE, 0x00, 0x00, 0x00,
  0x0C, 0x49, 0x44, 0x41, 0x54, 0x78, 0x9C, 0x63, 0xF8, 0xCF, 0xC0, 0x00,
  0x00, 0x03, 0x01, 0x01, 0x00, 0x18, 0xDD, 0x8D, 0xB0, 0x00, 0x00, 0x00,
  0x00, 0x49, 0x45, 0x4E, 0x44, 0xAE, 0x42, 0x60, 0x82,
]);

class _FakePhotoPickerController implements PhotoPickerController {
  PhotoPickSource? lastSource;

  @override
  Future<PickedPhotoData?> pickPhoto(PhotoPickSource source) async {
    lastSource = source;
    return (bytes: _kTinyPngBytes, filename: 'burn_hand.png');
  }
}

class _FakeVoiceController implements VoiceController {
  bool recording = false;
  bool speaking = false;
  final List<String> spokenTexts = <String>[];
  VoidCallback? _onComplete;

  @override
  Future<bool> hasMicPermission() async => true;

  @override
  Future<void> startRecording() async {
    recording = true;
  }

  @override
  Future<RecordedAudioData?> stopRecording() async {
    recording = false;
    return (
      bytes: Uint8List.fromList([1, 2, 3, 4, 5, 6, 7, 8]),
      filename: 'voice.m4a',
    );
  }

  @override
  Future<void> cancelRecording() async {
    recording = false;
  }

  @override
  Future<void> speak(String text, {VoidCallback? onComplete}) async {
    speaking = true;
    spokenTexts.add(text);
    _onComplete = onComplete;
  }

  @override
  Future<void> stopSpeaking() async {
    speaking = false;
    _onComplete = null;
  }

  @override
  Future<void> dispose() async {
    recording = false;
    speaking = false;
    _onComplete = null;
  }

  void finishSpeech() {
    speaking = false;
    final cb = _onComplete;
    _onComplete = null;
    cb?.call();
  }
}

class _FakeFirstAidApiClient extends FirstAidApiClient {
  _FakeFirstAidApiClient() : super(baseUrl: 'http://127.0.0.1:8000');

  final List<String> sentQueries = <String>[];

  @override
  Future<QAResponseModel> streamChat({
    required String query,
    required String sessionId,
    Map<String, dynamic> patientContext = const {},
    void Function(String label)? onStatus,
    void Function(TriageEventData triage)? onTriage,
    void Function(String delta)? onToken,
  }) async {
    sentQueries.add(query);
    if (query.contains('목에 뭐가 걸')) {
      const clarifyAnswer =
          '기도폐쇄는 연령과 의식 여부에 따라 처치가 다릅니다.\n'
          '1. 환자가 1세 미만 영아인가요, 아니면 1세 이상 소아·성인인가요?\n'
          '2. 지금 의식이 있고 스스로 기침이나 말을 할 수 있나요?';
      return QAResponseModel(
        question: query,
        answer: clarifyAnswer,
        citations: const [],
        routeTaken: 'clarify',
        emergencyLevel: 'critical_119',
        call119: true,
        isRefused: false,
        needsClarification: true,
        redFlags: const [],
        contraindications: const [],
        detectedSituations: const ['choking'],
        suggestedFollowups: const [
          FollowupSuggestion(
            label: '1세 미만 아기예요',
            query: '환자가 1세 미만 영아인데 목에 뭐가 걸렸어요',
            urgent: true,
            category: 'action',
          ),
        ],
        latencyMs: 18.0,
      );
    }
    final bool isPoisoning = query.contains('락스');
    final List<String> sits = isPoisoning ? const ['poisoning'] : const ['anaphylaxis'];
    final List<String> flags = isPoisoning
        ? const ['독극물·화학물질·유독가스 중독: 즉시 119 신고']
        : const ['아나필락시스(전신 알레르기 반응): 즉시 119 신고'];
    onStatus?.call('119 레드플래그 확인 완료');
    onTriage?.call(
      TriageEventData(
        emergencyLevel: 'critical_119',
        call119: true,
        redFlags: flags,
        needsClarification: false,
        detectedSituations: sits,
        elapsedMs: 21.0,
      ),
    );
    const mockAnswer =
        '### 즉시 확인\n**지금 즉시 119에 신고하세요.**\n\n'
        '### 단계별 응급처치 방법\n'
        '1. 환자를 편안히 눕히고 다리를 살짝 올려 주세요.\n'
        '2. 처방된 에피네프린 자가주사기가 있으면 허벅지 바깥쪽에 주사하세요.\n'
        '3. 호흡과 의식을 계속 확인하며 구급대를 기다리세요.';
    onToken?.call(mockAnswer);
    return QAResponseModel(
      question: query,
      answer: mockAnswer,
      citations: const [
        CitationItem(
          docName: '아나필락시스',
          sourceType: 'external',
          chunkId: 'EXT-22_0001',
          page: '응급처치',
          snippet: '즉시 119에 신고하고 에피네프린을 사용합니다.',
        ),
      ],
      routeTaken: 'rag',
      emergencyLevel: 'critical_119',
      call119: true,
      isRefused: false,
      needsClarification: false,
      redFlags: flags,
      contraindications: const ['의식이 흐린 환자에게 물이나 약을 먹이지 마세요.'],
      detectedSituations: sits,
      suggestedFollowups: const [
        FollowupSuggestion(
          label: '입술·목 더 부음',
          query: '입술과 얼굴, 목 부종이 점점 심해지고 있어요',
          urgent: true,
        ),
        FollowupSuggestion(
          label: '에피네프린 주사법',
          query: '에피네프린 자가주사기가 있는데 어떻게 사용하나요?',
          urgent: true,
        ),
      ],
      latencyMs: 1450.0,
    );
  }

  @override
  Future<String> transcribeVoice({
    required Uint8List audioBytes,
    String filename = 'voice.m4a',
    String language = 'ko',
  }) async {
    return '땅콩 먹고 목이 붓고 숨이 차요';
  }

  @override
  Future<VisionAnalysisResult> analyzeSnapshotPhoto({
    required Uint8List imageBytes,
    String filename = 'snapshot.jpg',
    String note = '',
  }) async {
    return const VisionAnalysisResult(
      isMedicalRelevant: true,
      visualSummary: '손등 부위에 피부 발적과 투명한 물집(수포)이 관찰됩니다.',
      observedSigns: ['피부 발적', '수포(물집) 형성'],
      suspectedCategory: 'burns',
      severityHint: 'urgent',
      confidence: 'high',
      ragQuery: '뜨거운 물에 데여 손등에 물집이 생겼을 때 응급처치 방법을 알려주세요.',
      cautionNote: '사진 관찰은 참고용이며 의학적 진단이 아닙니다.',
      model: 'gpt-6-luna',
      elapsedMs: 1420.0,
    );
  }

  @override
  Future<ProtocolsPayload> fetchProtocols() async {
    return const ProtocolsPayload(
      redFlags: OfflineFallbackProtocols.redFlags,
      protocols: OfflineFallbackProtocols.protocols,
    );
  }

  @override
  Future<NearbyFacilitiesResult> fetchNearbyFacilities({
    String? sido,
    String? sigungu,
    double? lat,
    double? lon,
    int limit = 6,
  }) async {
    return const NearbyFacilitiesResult(
      queryType: 'gps',
      erMode: 'live_openapi',
      aedMode: 'live_openapi',
      sido: '서울특별시',
      centerLat: 37.4979,
      centerLon: 127.0276,
      emergencyRooms: [
        EmergencyRoomItem(
          name: '연세대학교의과대학강남세브란스병원',
          tel: '02-2019-3114',
          address: '서울특별시 강남구 언주로 211',
          lat: 37.4928,
          lon: 127.0463,
          distanceKm: 1.75,
          distanceM: 1750,
          availableErBeds: 4,
          ctAvailable: 'Y',
          mriAvailable: 'Y',
        ),
      ],
      aeds: [
        AedItem(
          org: '2호선 강남역',
          place: '강남역 2호선 고객안전실 앞',
          address: '서울특별시 강남구 강남대로 지하396',
          tel: '02-6110-2221',
          lat: 37.4981,
          lon: 127.0283,
          distanceKm: 0.07,
          distanceM: 70,
        ),
      ],
      erNotice: '실시간 병상 정보는 수 분 지연될 수 있습니다.',
      aedNotice: '심정지 시 즉시 가슴압박을 시작하세요.',
    );
  }
}

void main() {
  testWidgets('Splash screen displays logo and transitions to main 3-tab app',
      (WidgetTester tester) async {
    tester.view.physicalSize = const Size(420, 900);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);

    final fakeClient = _FakeFirstAidApiClient();
    final fakeVoice = _FakeVoiceController();
    await tester.pumpWidget(
      FirstAidApp(
        apiClient: fakeClient,
        voiceController: fakeVoice,
        showSplash: true,
        enableMapTiles: false,
      ),
    );
    await tester.pump(const Duration(milliseconds: 200));

    expect(find.text('응급처치 AI'), findsOneWidget);
    expect(find.text('한 단계씩 안내할게요'), findsOneWidget);

    // 1.3초 후 자동 전환 확인
    await tester.pump(const Duration(milliseconds: 1400));
    await tester.pumpAndSettle();
    expect(find.text('어떤 상황인가요?'), findsOneWidget);
  });

  testWidgets('3-tab navigation, Pre-Chat triage, and interactive map marker click card',
      (WidgetTester tester) async {
    tester.view.physicalSize = const Size(420, 900);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);

    final fakeClient = _FakeFirstAidApiClient();
    final fakeVoice = _FakeVoiceController();
    await tester.pumpWidget(
      FirstAidApp(
        apiClient: fakeClient,
        voiceController: fakeVoice,
        showSplash: false,
        enableMapTiles: false,
      ),
    );
    await tester.pumpAndSettle();

    // 1. 01-A -> 01-B SSE 119 배너
    await tester.tap(find.text('호흡곤란'));
    await tester.pump();
    await tester.tap(find.byKey(const ValueKey('start_triage_cta')));
    await tester.pumpAndSettle();
    expect(find.text('지금 바로 119 전화 연결'), findsOneWidget);

    // 2. Tab 2 (119 홈)
    await tester.tap(find.text('119 홈'));
    await tester.pumpAndSettle();
    expect(find.text('생명이 위급한 상황인가요?'), findsOneWidget);

    // 3. Tab 3 (응급실·AED) 실제 지도 마커 클릭 → 상세 카드 표시 확인
    await tester.tap(find.text('응급실·AED'));
    await tester.pumpAndSettle();
    expect(find.text('연세대학교의과대학강남세브란스병원'), findsOneWidget);
    expect(find.byKey(const ValueKey('selected_pin_card')), findsNothing);

    // 지도 위 AED 마커 직접 클릭!
    final aedMarker = find.byKey(const ValueKey('marker_aed_2호선 강남역_강남역 2호선 고객안전실 앞'));
    expect(aedMarker, findsOneWidget);
    await tester.tap(aedMarker);
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('selected_pin_card')), findsOneWidget);
    expect(find.text('선택한 AED · 2호선 강남역'), findsOneWidget);
    expect(find.text('설치 위치: 강남역 2호선 고객안전실 앞'), findsOneWidget);
  });

  testWidgets('Push-to-Talk voice recording transcribes, triggers 119 SSE, and plays Korean TTS',
      (WidgetTester tester) async {
    tester.view.physicalSize = const Size(420, 900);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);

    final fakeClient = _FakeFirstAidApiClient();
    final fakeVoice = _FakeVoiceController();
    await tester.pumpWidget(
      FirstAidApp(
        apiClient: fakeClient,
        voiceController: fakeVoice,
        showSplash: false,
        enableMapTiles: false,
      ),
    );
    await tester.pumpAndSettle();

    // 1. 마이크 버튼 눌러 Push-to-Talk 녹음 시작
    await tester.tap(find.byKey(const ValueKey('ptt_mic_button')));
    await tester.pump();
    expect(fakeVoice.recording, isTrue);
    expect(find.byKey(const ValueKey('ptt_stop_send_button')), findsOneWidget);

    // 2. 완료 버튼 눌러 STT 변환 -> SSE 상담 자동 전송 -> 자동 한국어 TTS 재생
    await tester.tap(find.byKey(const ValueKey('ptt_stop_send_button')));
    await tester.pumpAndSettle();

    expect(fakeVoice.recording, isFalse);
    expect(find.text('땅콩 먹고 목이 붓고 숨이 차요'), findsOneWidget);
    expect(find.text('지금 바로 119 전화 연결'), findsOneWidget);
    expect(fakeVoice.spokenTexts.length, 1);
    expect(fakeVoice.spokenTexts.first, contains('지금 즉시 119에 신고하세요'));

    // 3. 음성 중지 버튼 표시 확인 후 눌러서 중지
    await tester.ensureVisible(find.byKey(const ValueKey('tts_turn_btn_0')));
    await tester.pumpAndSettle();
    expect(find.text('음성 중지'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('tts_turn_btn_0')));
    await tester.pump();
    expect(fakeVoice.speaking, isFalse);
    expect(find.text('음성 듣기'), findsOneWidget);
  });

  testWidgets('Snapshot photo Visual Triage attaches preview, analyzes photo, and streams RAG guidance',
      (WidgetTester tester) async {
    tester.view.physicalSize = const Size(420, 900);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);

    final fakeClient = _FakeFirstAidApiClient();
    final fakeVoice = _FakeVoiceController();
    final fakePhoto = _FakePhotoPickerController();
    await tester.pumpWidget(
      FirstAidApp(
        apiClient: fakeClient,
        voiceController: fakeVoice,
        photoPickerController: fakePhoto,
        showSplash: false,
        enableMapTiles: false,
      ),
    );
    await tester.pumpAndSettle();

    // 1. 카메라 버튼 탭 -> 바텀시트에서 '카메라로 바로 촬영' 선택
    await tester.tap(find.byKey(const ValueKey('photo_camera_button')));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('pick_photo_camera')), findsOneWidget);

    await tester.tap(find.byKey(const ValueKey('pick_photo_camera')));
    await tester.pumpAndSettle();
    expect(fakePhoto.lastSource, PhotoPickSource.camera);
    expect(find.byKey(const ValueKey('pending_photo_preview')), findsOneWidget);

    // 2. 전송 버튼 탭 -> Vision 관찰 소견 카드 + 공식 RAG 응답 표시 확인
    await tester.tap(find.byKey(const ValueKey('chat_send_button')));
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('pending_photo_preview')), findsNothing);
    expect(find.byKey(const ValueKey('vision_observation_card')), findsOneWidget);
    expect(find.text('사진 확인 · 피부 발적, 수포(물집) 형성'), findsOneWidget);
    expect(find.text('지금 바로 119 전화 연결'), findsOneWidget);
  });

  testWidgets('ActionStepGuideCard steps through guidance one action at a time and toggles full view',
      (WidgetTester tester) async {
    tester.view.physicalSize = const Size(420, 900);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);

    final fakeClient = _FakeFirstAidApiClient();
    final fakeVoice = _FakeVoiceController();
    await tester.pumpWidget(
      FirstAidApp(
        apiClient: fakeClient,
        voiceController: fakeVoice,
        showSplash: false,
        enableMapTiles: false,
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.text('호흡곤란'));
    await tester.pump();
    await tester.tap(find.byKey(const ValueKey('start_triage_cta')));
    await tester.pumpAndSettle();

    // 기본값: 패닉 모드 단계별 액션 카드 (1단계 / 3)
    expect(find.byKey(const ValueKey('action_step_focused_card')), findsOneWidget);
    final step1CardHeight =
        tester.getSize(find.byKey(const ValueKey('action_step_focused_card'))).height;
    expect(find.text('1 / 3'), findsOneWidget);
    expect(find.text('환자를 편안히 눕히고 다리를 살짝 올려 주세요.'), findsOneWidget);

    // 우측 화살표 탭 -> 2 / 3 전환 (텍스트 길이가 달라도 카드 높이 동일 유지)
    await tester.ensureVisible(find.byKey(const ValueKey('action_step_next_button')));
    await tester.tap(find.byKey(const ValueKey('action_step_next_button')));
    await tester.pumpAndSettle();
    final step2CardHeight =
        tester.getSize(find.byKey(const ValueKey('action_step_focused_card'))).height;
    expect(step2CardHeight, equals(step1CardHeight));
    expect(find.text('2 / 3'), findsOneWidget);
    expect(find.text('처방된 에피네프린 자가주사기가 있으면 허벅지 바깥쪽에 주사하세요.'), findsOneWidget);

    // 좌측 스와이프 -> 3 / 3 전환 확인
    await tester.drag(find.byKey(const ValueKey('action_step_page_view')), const Offset(-260, 0));
    await tester.pumpAndSettle();
    expect(find.text('3 / 3'), findsOneWidget);
    expect(find.text('호흡과 의식을 계속 확인하며 구급대를 기다리세요.'), findsOneWidget);

    // 좌측 화살표 탭 -> 2 / 3 복귀 확인
    await tester.tap(find.byKey(const ValueKey('action_step_prev_button')));
    await tester.pumpAndSettle();
    expect(find.text('2 / 3'), findsOneWidget);

    // 전체 보기 탭 전환 -> 모든 단계 동시 노출
    await tester.drag(find.byType(ListView).first, const Offset(0, 300));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.byKey(const ValueKey('action_card_show_all_tab')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('action_card_show_all_tab')));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('action_step_focused_card')), findsNothing);
    expect(find.text('호흡과 의식을 계속 확인하며 구급대를 기다리세요.'), findsOneWidget);
  });

  testWidgets('On-device chat history saves completed session and restores it without login',
      (WidgetTester tester) async {
    tester.view.physicalSize = const Size(420, 900);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);

    final fakeClient = _FakeFirstAidApiClient();
    final fakeVoice = _FakeVoiceController();
    final historyStore = InMemoryChatHistoryStore();
    await tester.pumpWidget(
      FirstAidApp(
        apiClient: fakeClient,
        voiceController: fakeVoice,
        historyStore: historyStore,
        showSplash: false,
        enableMapTiles: false,
      ),
    );
    await tester.pumpAndSettle();

    // 1. 상담 진행 -> 기기 내 로컬 히스토리에 자동 저장
    await tester.tap(find.text('호흡곤란'));
    await tester.pump();
    await tester.tap(find.byKey(const ValueKey('start_triage_cta')));
    await tester.pumpAndSettle();

    final saved = await historyStore.loadSessions();
    expect(saved.length, 1);
    expect(saved.first.call119, isTrue);

    // 2. 기록 버튼 탭 -> 최근 상담 기록 시트 표시 + 탭해서 복원
    await tester.tap(find.byKey(const ValueKey('chat_history_button')));
    await tester.pumpAndSettle();
    expect(find.text('최근 상담 기록'), findsOneWidget);
    expect(find.byKey(const ValueKey('history_session_0')), findsOneWidget);

    await tester.tap(find.byKey(const ValueKey('history_session_0')));
    await tester.pumpAndSettle();
    expect(find.text('지금 바로 119 전화 연결'), findsOneWidget);
    expect(find.byKey(const ValueKey('action_step_focused_card')), findsOneWidget);

    // 3. 다시 열어 삭제 확인
    await tester.tap(find.byKey(const ValueKey('chat_history_button')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('history_delete_0')));
    await tester.pumpAndSettle();
    expect(find.text('저장된 상담 기록이 없어요'), findsOneWidget);
  });

  testWidgets('Dynamic situation-aware predicted follow-up symptom buttons render and trigger next turn',
      (WidgetTester tester) async {
    tester.view.physicalSize = const Size(420, 900);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);

    final fakeClient = _FakeFirstAidApiClient();
    final fakeVoice = _FakeVoiceController();
    await tester.pumpWidget(
      FirstAidApp(
        apiClient: fakeClient,
        voiceController: fakeVoice,
        showSplash: false,
        enableMapTiles: false,
      ),
    );
    await tester.pumpAndSettle();

    // 1. 초기 증상 선택 후 답변 수신 -> 아나필락시스 맞춤형 예측 증상 버튼 노출
    await tester.tap(find.text('호흡곤란'));
    await tester.pump();
    await tester.tap(find.byKey(const ValueKey('start_triage_cta')));
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('dynamic_followup_section')), findsOneWidget);
    expect(find.text('지금 추가로 보이는 증상이 있나요?'), findsOneWidget);
    expect(find.text('입술·목 더 부음'), findsOneWidget);
    expect(find.text('에피네프린 주사법'), findsOneWidget);

    // 2. 예측 증상 버튼 1탭 -> 타이핑 없이 정확한 후속 증상 문장 자동 전송
    await tester.ensureVisible(find.text('입술·목 더 부음'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('입술·목 더 부음'));
    await tester.pumpAndSettle();

    expect(fakeClient.sentQueries.length, 2);
    expect(fakeClient.sentQueries.last, '입술과 얼굴, 목 부종이 점점 심해지고 있어요');
  });

  testWidgets('Hybrid Option C deduplicates repeated 119 banners and skips repeated 119 TTS lead',
      (WidgetTester tester) async {
    tester.view.physicalSize = const Size(420, 900);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);

    final fakeClient = _FakeFirstAidApiClient();
    final fakeVoice = _FakeVoiceController();
    await tester.pumpWidget(
      FirstAidApp(
        apiClient: fakeClient,
        voiceController: fakeVoice,
        showSplash: false,
        enableMapTiles: false,
      ),
    );
    await tester.pumpAndSettle();

    // 1. Turn 0 (최초 119 턴): 대형 119 블록 + '이미 119에 신고했어요' 노출
    await tester.tap(find.text('호흡곤란'));
    await tester.pump();
    await tester.tap(find.byKey(const ValueKey('start_triage_cta')));
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('full_119_banner_0')), findsOneWidget);
    expect(find.byKey(const ValueKey('mark_119_reported_button_0')), findsOneWidget);

    // 2. 아직 신고 버튼 안 누른 채 Turn 1 후속 질문 -> 대형 블록 대신 1줄 빨간 리마인더 바만 표시
    await tester.ensureVisible(find.text('입술·목 더 부음'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('입술·목 더 부음'));
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('full_119_banner_1')), findsNothing);
    expect(find.byKey(const ValueKey('compact_119_reminder_bar_1')), findsOneWidget);

    // 3. Turn 1 TTS 듣기 -> 반복 '지금 즉시 119에 신고하세요' 서두 없이 바로 처치 단계부터 읽기
    await tester.ensureVisible(find.byKey(const ValueKey('tts_turn_btn_1')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('tts_turn_btn_1')));
    await tester.pump();

    expect(fakeVoice.spokenTexts, isNotEmpty);
    expect(fakeVoice.spokenTexts.last, isNot(contains('지금 즉시 119에 신고하세요')));
    expect(fakeVoice.spokenTexts.last, contains('환자를 편안히 눕히고'));

    // 4. '신고함' 탭 -> '119 신고됨 · 구급대 대기 중' 1줄 상태바로 전환
    await tester.ensureVisible(find.byKey(const ValueKey('compact_mark_119_reported_1')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('compact_mark_119_reported_1')));
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('compact_119_reported_bar_1')), findsOneWidget);
    expect(find.text('119 신고됨 · 구급대 대기 중'), findsWidgets);
  });

  testWidgets('New disjoint red-flag topic pops up fresh full 119 banner even after prior episode reported',
      (WidgetTester tester) async {
    tester.view.physicalSize = const Size(420, 900);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);

    final fakeClient = _FakeFirstAidApiClient();
    final fakeVoice = _FakeVoiceController();
    await tester.pumpWidget(
      FirstAidApp(
        apiClient: fakeClient,
        voiceController: fakeVoice,
        showSplash: false,
        enableMapTiles: false,
      ),
    );
    await tester.pumpAndSettle();

    // 1. 첫 에피소드(anaphylaxis)에서 '이미 119에 신고했어요' 완료 처리
    await tester.tap(find.text('호흡곤란'));
    await tester.pump();
    await tester.tap(find.byKey(const ValueKey('start_triage_cta')));
    await tester.pumpAndSettle();

    await tester.ensureVisible(find.byKey(const ValueKey('mark_119_reported_button_0')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('mark_119_reported_button_0')));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('compact_119_reported_bar_0')), findsOneWidget);

    // 2. 같은 세션에서 완전히 다른 독립 위급 주제('락스' -> poisoning) 입력
    await tester.enterText(find.byType(TextField).last, '아이가 락스를 마셨어요');
    await tester.tap(find.byKey(const ValueKey('chat_send_button')));
    await tester.pumpAndSettle();

    // 3. 새 응급 에피소드(Turn 1)이므로 대형 빨간 119 전화 연결 버튼이 다시 표시되어야 함!
    expect(find.byKey(const ValueKey('full_119_banner_1')), findsOneWidget);
    // 위로 스크롤해 Turn 0(이전 에피소드)이 여전히 신고됨 상태바를 유지하는지도 확인
    await tester.drag(find.byType(ListView).first, const Offset(0, 900));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('compact_119_reported_bar_0')), findsOneWidget);
  });

  testWidgets('Clarification response renders as clean text instead of swipeable ActionStepGuideCard',
      (WidgetTester tester) async {
    tester.view.physicalSize = const Size(420, 900);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);

    final fakeClient = _FakeFirstAidApiClient();
    final fakeVoice = _FakeVoiceController();
    await tester.pumpWidget(
      FirstAidApp(
        apiClient: fakeClient,
        voiceController: fakeVoice,
        showSplash: false,
        enableMapTiles: false,
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.text('목에 걸림'));
    await tester.pump();
    await tester.tap(find.byKey(const ValueKey('start_triage_cta')));
    await tester.pumpAndSettle();

    // 번호 매긴 되묻기 질문이어도 스와이프 액션 카드(1 / 2)가 아닌 일반 안내 텍스트로 렌더링되어야 함
    expect(find.byKey(const ValueKey('action_step_focused_card')), findsNothing);
    expect(find.byKey(const ValueKey('markdown_ready_0')), findsOneWidget);
    expect(find.textContaining('1세 미만 영아인가요', findRichText: true), findsOneWidget);
    expect(find.text('해당하는 상태를 바로 선택해 주세요'), findsOneWidget);
    expect(find.text('1세 미만 아기예요'), findsOneWidget);
  });
}
