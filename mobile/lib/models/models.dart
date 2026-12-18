import 'dart:typed_data';

/// FastAPI REST/SSE 응답 및 UI 상태 모델 모음.
class CitationItem {
  const CitationItem({
    required this.docName,
    required this.sourceType,
    this.chunkId,
    this.page,
    this.score,
    this.snippet,
  });

  final String docName;
  final String sourceType;
  final String? chunkId;
  final String? page;
  final double? score;
  final String? snippet;

  factory CitationItem.fromJson(Map<String, dynamic> json) {
    return CitationItem(
      docName: (json['doc_name'] ?? '공식 응급처치 문서').toString(),
      sourceType: (json['source_type'] ?? 'external').toString(),
      chunkId: json['chunk_id']?.toString(),
      page: json['page']?.toString(),
      score: (json['score'] is num) ? (json['score'] as num).toDouble() : null,
      snippet: json['snippet']?.toString(),
    );
  }
}

/// SSE `event: triage` (0.02초 선표시 이벤트) 모델.
class TriageEventData {
  const TriageEventData({
    required this.emergencyLevel,
    required this.call119,
    required this.redFlags,
    required this.needsClarification,
    this.detectedSituations = const [],
    this.elapsedMs,
  });

  final String emergencyLevel;
  final bool call119;
  final List<String> redFlags;
  final bool needsClarification;
  final List<String> detectedSituations;
  final double? elapsedMs;

  factory TriageEventData.fromJson(Map<String, dynamic> json) {
    final rawFlags = json['red_flags'];
    final flags = <String>[];
    if (rawFlags is List) {
      for (final f in rawFlags) {
        flags.add(f.toString());
      }
    }
    final rawSits = json['detected_situations'];
    final sits = <String>[];
    if (rawSits is List) {
      for (final s in rawSits) {
        sits.add(s.toString());
      }
    }
    return TriageEventData(
      emergencyLevel: (json['emergency_level'] ?? 'standard').toString(),
      call119: json['call_119'] == true,
      redFlags: flags,
      needsClarification: json['needs_clarification'] == true,
      detectedSituations: sits,
      elapsedMs:
          (json['elapsed_ms'] is num) ? (json['elapsed_ms'] as num).toDouble() : null,
    );
  }
}

/// 상황별 다음 예상 증상·확인 1탭 버튼 모델 (ADR-37/39).
class FollowupSuggestion {
  const FollowupSuggestion({
    required this.label,
    required this.query,
    this.urgent = false,
    this.category = 'action',
  });

  final String label;
  final String query;
  final bool urgent;
  final String category; // 'worsen' | 'action' | 'caution'

  factory FollowupSuggestion.fromJson(Map<String, dynamic> json) {
    return FollowupSuggestion(
      label: (json['label'] ?? '').toString().trim(),
      query: (json['query'] ?? '').toString().trim(),
      urgent: json['urgent'] == true,
      category: (json['category'] ?? (json['urgent'] == true ? 'worsen' : 'action'))
          .toString()
          .trim(),
    );
  }

  Map<String, dynamic> toJson() => {
        'label': label,
        'query': query,
        'urgent': urgent,
        'category': category,
      };
}

/// FastAPI `QAResponse` 모델.
class QAResponseModel {
  const QAResponseModel({
    required this.question,
    required this.answer,
    required this.citations,
    required this.routeTaken,
    required this.emergencyLevel,
    required this.call119,
    required this.isRefused,
    required this.needsClarification,
    required this.redFlags,
    required this.contraindications,
    this.detectedSituations = const [],
    this.suggestedFollowups = const [],
    this.latencyMs,
    this.modelName,
  });

  final String question;
  final String answer;
  final List<CitationItem> citations;
  final String routeTaken;
  final String emergencyLevel;
  final bool call119;
  final bool isRefused;
  final bool needsClarification;
  final List<String> redFlags;
  final List<String> contraindications;
  final List<String> detectedSituations;
  final List<FollowupSuggestion> suggestedFollowups;
  final double? latencyMs;
  final String? modelName;

  factory QAResponseModel.fromJson(Map<String, dynamic> json) {
    final rawCites = json['citations'];
    final cites = <CitationItem>[];
    if (rawCites is List) {
      for (final item in rawCites) {
        if (item is Map<String, dynamic>) {
          cites.add(CitationItem.fromJson(item));
        }
      }
    }
    final rawFollowups = json['suggested_followups'];
    final followups = <FollowupSuggestion>[];
    if (rawFollowups is List) {
      for (final item in rawFollowups) {
        if (item is Map<String, dynamic>) {
          final parsed = FollowupSuggestion.fromJson(item);
          if (parsed.label.isNotEmpty && parsed.query.isNotEmpty) {
            followups.add(parsed);
          }
        }
      }
    }
    List<String> strList(dynamic raw) {
      if (raw is! List) return const [];
      return raw.map((e) => e.toString()).toList();
    }

    return QAResponseModel(
      question: (json['question'] ?? '').toString(),
      answer: (json['answer'] ?? '').toString(),
      citations: cites,
      routeTaken: (json['route_taken'] ?? 'rag').toString(),
      emergencyLevel: (json['emergency_level'] ?? 'standard').toString(),
      call119: json['call_119'] == true,
      isRefused: json['is_refused'] == true,
      needsClarification: json['needs_clarification'] == true,
      redFlags: strList(json['red_flags']),
      contraindications: strList(json['contraindications']),
      detectedSituations: strList(json['detected_situations']),
      suggestedFollowups: followups,
      latencyMs:
          (json['latency_ms'] is num) ? (json['latency_ms'] as num).toDouble() : null,
      modelName: json['model_name']?.toString(),
    );
  }
}

/// `POST /api/v1/vision/analyze` 스냅샷 사진 Visual Triage 분석 결과.
class VisionAnalysisResult {
  const VisionAnalysisResult({
    required this.isMedicalRelevant,
    required this.visualSummary,
    required this.observedSigns,
    required this.suspectedCategory,
    required this.severityHint,
    required this.confidence,
    required this.ragQuery,
    required this.cautionNote,
    this.model,
    this.elapsedMs,
  });

  final bool isMedicalRelevant;
  final String visualSummary;
  final List<String> observedSigns;
  final String suspectedCategory;
  final String severityHint;
  final String confidence;
  final String ragQuery;
  final String cautionNote;
  final String? model;
  final double? elapsedMs;

  factory VisionAnalysisResult.fromJson(Map<String, dynamic> json) {
    final rawSigns = json['observed_signs'];
    final signs = rawSigns is List
        ? rawSigns.map((e) => e.toString()).where((s) => s.trim().isNotEmpty).toList()
        : const <String>[];
    return VisionAnalysisResult(
      isMedicalRelevant: json['is_medical_relevant'] == true,
      visualSummary: (json['visual_summary'] ?? '').toString(),
      observedSigns: signs,
      suspectedCategory: (json['suspected_category'] ?? 'other_injury').toString(),
      severityHint: (json['severity_hint'] ?? 'standard').toString(),
      confidence: (json['confidence'] ?? 'medium').toString(),
      ragQuery: (json['rag_query'] ?? '').toString(),
      cautionNote: (json['caution_note'] ??
              '사진 관찰은 참고용이며 의학적 진단이 아닙니다. 위급 시 즉시 119에 신고하세요.')
          .toString(),
      model: json['model']?.toString(),
      elapsedMs:
          (json['elapsed_ms'] is num) ? (json['elapsed_ms'] as num).toDouble() : null,
    );
  }
}

/// 채팅 화면의 단일 대화 턴(스트리밍 중 상태 및 스냅샷 사진 관찰 결과 포함).
class ChatTurn {
  ChatTurn({
    required this.userQuestion,
    this.imageBytes,
    this.visionResult,
    this.streamingAnswer = '',
    this.statusLabel,
    this.triagePreview,
    this.finalResponse,
    this.isStreaming = false,
    this.errorMessage,
  });

  final String userQuestion;
  final Uint8List? imageBytes;
  VisionAnalysisResult? visionResult;
  String streamingAnswer;
  String? statusLabel;
  TriageEventData? triagePreview;
  QAResponseModel? finalResponse;
  bool isStreaming;
  String? errorMessage;

  bool get call119 =>
      (finalResponse?.call119 ?? triagePreview?.call119 ?? false) ||
      (visionResult != null &&
          visionResult!.isMedicalRelevant &&
          visionResult!.severityHint == 'critical_119');

  String get emergencyLevel {
    if (call119) return 'critical_119';
    return finalResponse?.emergencyLevel ??
        triagePreview?.emergencyLevel ??
        (visionResult != null && visionResult!.isMedicalRelevant
            ? visionResult!.severityHint
            : 'standard');
  }

  List<String> get redFlags =>
      finalResponse?.redFlags ?? triagePreview?.redFlags ?? const [];

  List<String> get detectedSituations =>
      finalResponse?.detectedSituations ??
      triagePreview?.detectedSituations ??
      const [];

  List<FollowupSuggestion> get suggestedFollowups =>
      finalResponse?.suggestedFollowups ?? const [];

  bool get isPanicRescue => detectedSituations.contains('panic_rescue');
}

/// `01-A` 상담 시작 전 목격자가 눈앞에서 1초 안에 선택하는 관찰 컨텍스트.
class PreChatObservation {
  const PreChatObservation({
    this.ageGroup = '모름',
    this.observedSigns = const [],
    this.knownConditions = '',
    this.knownAllergies = '',
  });

  final String ageGroup;
  final List<String> observedSigns;
  final String knownConditions;
  final String knownAllergies;

  Map<String, dynamic> toPatientContext() {
    final ctx = <String, dynamic>{};
    if (ageGroup != '모름' && ageGroup.isNotEmpty) {
      ctx['age_group'] = ageGroup;
    }
    if (knownConditions.trim().isNotEmpty) {
      ctx['conditions'] = knownConditions.trim();
    }
    if (knownAllergies.trim().isNotEmpty) {
      ctx['allergies'] = knownAllergies.trim();
    }
    if (observedSigns.isNotEmpty) {
      ctx['notes'] = '눈앞 관찰: ${observedSigns.join(', ')}';
    }
    return ctx;
  }

  String buildInitialQuestion() {
    final parts = <String>[];
    if (ageGroup != '모름' && ageGroup.isNotEmpty) {
      parts.add('$ageGroup 환자가');
    } else {
      parts.add('환자가');
    }
    if (observedSigns.isNotEmpty) {
      parts.add('${observedSigns.join(', ')} 상태입니다.');
    }
    parts.add('지금 당장 해야 할 응급처치를 알려주세요.');
    return parts.join(' ');
  }

  String summaryLabel() {
    final tags = <String>[];
    if (ageGroup != '모름' && ageGroup.isNotEmpty) tags.add(ageGroup);
    if (observedSigns.isNotEmpty) tags.addAll(observedSigns.take(2));
    if (knownAllergies.trim().isNotEmpty) tags.add('알레르기: ${knownAllergies.trim()}');
    if (tags.isEmpty) return '일반 응급 상담 세션 · FastAPI SSE';
    return '눈앞 관찰 반영: ${tags.join(' · ')}';
  }
}

class RedFlagRuleModel {
  const RedFlagRuleModel({
    required this.ruleId,
    required this.name,
    required this.priorityAction,
    this.sourceDocId = '',
  });

  final String ruleId;
  final String name;
  final String priorityAction;
  final String sourceDocId;

  factory RedFlagRuleModel.fromJson(Map<String, dynamic> json) {
    return RedFlagRuleModel(
      ruleId: (json['rule_id'] ?? '').toString(),
      name: (json['name'] ?? '').toString(),
      priorityAction: (json['priority_action'] ?? '').toString(),
      sourceDocId: (json['source_doc_id'] ?? '').toString(),
    );
  }
}

class EmergencyProtocolModel {
  const EmergencyProtocolModel({
    required this.protocolId,
    required this.situation,
    required this.title,
    required this.emergencyLevel,
    required this.call119,
    required this.sourceDocId,
    required this.sourceDoc,
    required this.steps,
    required this.contraindications,
    required this.keyMetrics,
  });

  final String protocolId;
  final String situation;
  final String title;
  final String emergencyLevel;
  final bool call119;
  final String sourceDocId;
  final String sourceDoc;
  final List<String> steps;
  final List<String> contraindications;
  final Map<String, String> keyMetrics;

  factory EmergencyProtocolModel.fromJson(Map<String, dynamic> json) {
    final metrics = <String, String>{};
    if (json['key_metrics'] is Map) {
      (json['key_metrics'] as Map).forEach((k, v) {
        metrics[k.toString()] = v.toString();
      });
    }
    List<String> strList(dynamic raw) {
      if (raw is! List) return const [];
      return raw.map((e) => e.toString()).toList();
    }

    return EmergencyProtocolModel(
      protocolId: (json['protocol_id'] ?? '').toString(),
      situation: (json['situation'] ?? '').toString(),
      title: (json['title'] ?? '').toString(),
      emergencyLevel: (json['emergency_level'] ?? 'urgent').toString(),
      call119: json['call_119'] == true,
      sourceDocId: (json['source_doc_id'] ?? '').toString(),
      sourceDoc: (json['source_doc'] ?? '').toString(),
      steps: strList(json['steps']),
      contraindications: strList(json['contraindications']),
      keyMetrics: metrics,
    );
  }
}

class ProtocolsPayload {
  const ProtocolsPayload({
    required this.redFlags,
    required this.protocols,
  });

  final List<RedFlagRuleModel> redFlags;
  final List<EmergencyProtocolModel> protocols;
}

class EmergencyRoomItem {
  const EmergencyRoomItem({
    required this.name,
    required this.tel,
    required this.address,
    this.telUri,
    this.lat,
    this.lon,
    this.distanceKm,
    this.distanceM,
    this.availableErBeds,
    this.ctAvailable,
    this.mriAvailable,
    this.updatedAt,
    this.kakaoMapUrl,
    this.naverMapUrl,
  });

  final String name;
  final String tel;
  final String address;
  final String? telUri;
  final double? lat;
  final double? lon;
  final double? distanceKm;
  final int? distanceM;
  final int? availableErBeds;
  final String? ctAvailable;
  final String? mriAvailable;
  final String? updatedAt;
  final String? kakaoMapUrl;
  final String? naverMapUrl;

  factory EmergencyRoomItem.fromJson(Map<String, dynamic> json) {
    return EmergencyRoomItem(
      name: (json['name'] ?? '').toString(),
      tel: (json['tel'] ?? '').toString(),
      address: (json['address'] ?? '').toString(),
      telUri: json['tel_uri']?.toString(),
      lat: (json['lat'] is num) ? (json['lat'] as num).toDouble() : null,
      lon: (json['lon'] is num) ? (json['lon'] as num).toDouble() : null,
      distanceKm:
          (json['distance_km'] is num) ? (json['distance_km'] as num).toDouble() : null,
      distanceM: (json['distance_m'] is num) ? (json['distance_m'] as num).toInt() : null,
      availableErBeds: (json['available_er_beds'] is num)
          ? (json['available_er_beds'] as num).toInt()
          : null,
      ctAvailable: json['ct_available']?.toString(),
      mriAvailable: json['mri_available']?.toString(),
      updatedAt: json['updated_at']?.toString(),
      kakaoMapUrl: json['kakao_map_url']?.toString(),
      naverMapUrl: json['naver_map_url']?.toString(),
    );
  }
}

class AedItem {
  const AedItem({
    required this.org,
    required this.place,
    required this.address,
    required this.tel,
    this.telUri,
    this.lat,
    this.lon,
    this.distanceKm,
    this.distanceM,
    this.kakaoMapUrl,
    this.naverMapUrl,
  });

  final String org;
  final String place;
  final String address;
  final String tel;
  final String? telUri;
  final double? lat;
  final double? lon;
  final double? distanceKm;
  final int? distanceM;
  final String? kakaoMapUrl;
  final String? naverMapUrl;

  factory AedItem.fromJson(Map<String, dynamic> json) {
    return AedItem(
      org: (json['org'] ?? '').toString(),
      place: (json['place'] ?? '').toString(),
      address: (json['address'] ?? '').toString(),
      tel: (json['tel'] ?? '').toString(),
      telUri: json['tel_uri']?.toString(),
      lat: (json['lat'] is num) ? (json['lat'] as num).toDouble() : null,
      lon: (json['lon'] is num) ? (json['lon'] as num).toDouble() : null,
      distanceKm:
          (json['distance_km'] is num) ? (json['distance_km'] as num).toDouble() : null,
      distanceM: (json['distance_m'] is num) ? (json['distance_m'] as num).toInt() : null,
      kakaoMapUrl: json['kakao_map_url']?.toString(),
      naverMapUrl: json['naver_map_url']?.toString(),
    );
  }
}

class NearbyFacilitiesResult {
  const NearbyFacilitiesResult({
    required this.queryType,
    required this.erMode,
    required this.aedMode,
    required this.sido,
    required this.emergencyRooms,
    required this.aeds,
    required this.erNotice,
    required this.aedNotice,
    this.centerLat,
    this.centerLon,
  });

  final String queryType;
  final String erMode;
  final String aedMode;
  final String sido;
  final List<EmergencyRoomItem> emergencyRooms;
  final List<AedItem> aeds;
  final String erNotice;
  final String aedNotice;
  final double? centerLat;
  final double? centerLon;

  factory NearbyFacilitiesResult.fromJson(Map<String, dynamic> json) {
    final erBlock = (json['emergency_rooms'] as Map<String, dynamic>?) ?? {};
    final aedBlock = (json['aeds'] as Map<String, dynamic>?) ?? {};
    final center = json['center'] as Map<String, dynamic>?;

    final ers = <EmergencyRoomItem>[];
    if (erBlock['facilities'] is List) {
      for (final f in erBlock['facilities'] as List) {
        if (f is Map<String, dynamic>) ers.add(EmergencyRoomItem.fromJson(f));
      }
    }

    final aedList = <AedItem>[];
    if (aedBlock['aeds'] is List) {
      for (final a in aedBlock['aeds'] as List) {
        if (a is Map<String, dynamic>) aedList.add(AedItem.fromJson(a));
      }
    }

    return NearbyFacilitiesResult(
      queryType: (json['query_type'] ?? 'region').toString(),
      erMode: (erBlock['mode'] ?? 'directory_fallback').toString(),
      aedMode: (aedBlock['mode'] ?? 'directory_fallback').toString(),
      sido: (json['sido'] ?? erBlock['sido'] ?? '서울특별시').toString(),
      emergencyRooms: ers,
      aeds: aedList,
      erNotice: (erBlock['notice'] ?? '').toString(),
      aedNotice: (aedBlock['notice'] ?? '').toString(),
      centerLat:
          (center?['lat'] is num) ? (center!['lat'] as num).toDouble() : null,
      centerLon:
          (center?['lon'] is num) ? (center!['lon'] as num).toDouble() : null,
    );
  }
}

/// 오프라인/백엔드 미연결 시에도 홈 화면이 즉시 표시되도록 제공하는 핵심 정형 폴백 데이터.
class OfflineFallbackProtocols {
  static const List<RedFlagRuleModel> redFlags = [
    RedFlagRuleModel(
      ruleId: 'RF-01',
      name: '심정지·무호흡',
      priorityAction: '즉시 119 신고 및 AED 요청 후 가슴압박(약 5cm, 분당 100~120회) 시작',
      sourceDocId: 'EXT-01',
    ),
    RedFlagRuleModel(
      ruleId: 'RF-03',
      name: '심각한 기도폐쇄',
      priorityAction: '즉시 119 신고 요청, 등 두드리기 5회 + 복부/가슴 밀어내기 5회 교대',
      sourceDocId: 'EXT-02',
    ),
    RedFlagRuleModel(
      ruleId: 'RF-04',
      name: '대량 출혈',
      priorityAction: '즉시 119 신고, 깨끗한 거즈·수건으로 상처 부위 강하게 직접 압박(덧대기)',
      sourceDocId: 'EXT-07',
    ),
    RedFlagRuleModel(
      ruleId: 'RF-05',
      name: '뇌졸중·심근경색',
      priorityAction: '직접 운전하지 말고 즉시 119 신고, 음식·물·임의 약물 섭취 금지',
      sourceDocId: 'EXT-01',
    ),
    RedFlagRuleModel(
      ruleId: 'RF-06',
      name: '아나필락시스',
      priorityAction: '즉시 119 신고 및 본인 처방 에피네프린 자가주사기 사용 지원',
      sourceDocId: 'EXT-22',
    ),
  ];

  static const List<EmergencyProtocolModel> protocols = [
    EmergencyProtocolModel(
      protocolId: 'PROTO-CPR',
      situation: 'cpr',
      title: '심폐소생술 (CPR) · AED',
      emergencyLevel: 'critical_119',
      call119: true,
      sourceDocId: 'EXT-01',
      sourceDoc: '2025년 한국 심폐소생술 가이드라인',
      keyMetrics: {'성인 압박 깊이': '약 5cm', '압박 속도': '분당 100~120회'},
      steps: [
        '어깨를 두드리며 반응과 정상 호흡 여부를 확인합니다.',
        '반응·정상 호흡이 없으면 즉시 119 신고 및 AED를 요청합니다.',
        '가슴 중앙 복장뼈 아래 1/2 부위를 약 5cm 깊이, 분당 100~120회로 강하고 빠르게 압박합니다.',
      ],
      contraindications: ['가슴압박 중단을 최소화하고, AED 분석·충격 시 환자와 접촉하지 않습니다.'],
    ),
    EmergencyProtocolModel(
      protocolId: 'PROTO-CHOKING',
      situation: 'choking',
      title: '기도폐쇄 (이물질)',
      emergencyLevel: 'critical_119',
      call119: true,
      sourceDocId: 'EXT-02',
      sourceDoc: '심폐소생술(이물질에 의한 기도폐쇄의 처치)',
      keyMetrics: {'1세 이상': '등 5회 + 복부 밀어내기 5회', '1세 미만 영아': '등 5회 + 가슴 밀어내기 5회'},
      steps: [
        '스스로 기침할 수 없으면 주변에 119 신고를 요청합니다.',
        '1세 이상은 등 두드리기 5회와 복부 밀어내기 5회를 교대합니다(1세 미만 영아는 두 손가락 가슴 밀어내기).',
        '의식을 잃으면 즉시 바닥에 눕히고 심폐소생술을 시작합니다.',
      ],
      contraindications: ['1세 미만 영아에게 복부 밀어내기를 시행하지 않습니다.', '보이지 않는 이물질을 손가락으로 억지로 훑어내지 않습니다.'],
    ),
    EmergencyProtocolModel(
      protocolId: 'PROTO-BURNS',
      situation: 'burns',
      title: '화상 · 물집 대처',
      emergencyLevel: 'urgent',
      call119: false,
      sourceDocId: 'EXT-03',
      sourceDoc: '화상',
      keyMetrics: {'냉각 시간': '흐르는 찬물 20분 이상'},
      steps: [
        '화상 원인에서 벗어나 흐르는 찬물로 20분 이상 충분히 식힙니다.',
        '붓기 전에 반지·시계 등 장신구를 빼고 깨끗한 거즈로 덮습니다.',
      ],
      contraindications: ['물집을 터뜨리지 않습니다.', '치약·된장·버터 등 민간요법이나 얼음을 직접 대지 않습니다.'],
    ),
    EmergencyProtocolModel(
      protocolId: 'PROTO-BLEEDING',
      situation: 'bleeding',
      title: '대량 출혈 · 지혈',
      emergencyLevel: 'critical_119',
      call119: true,
      sourceDocId: 'EXT-07',
      sourceDoc: '열상',
      keyMetrics: {'핵심 처치': '깨끗한 거즈·수건 직접 강압박'},
      steps: [
        '출혈이 심하거나 멈추지 않으면 즉시 119에 신고합니다.',
        '깨끗한 거즈나 수건으로 상처 부위를 일정하고 강하게 직접 압박합니다.',
      ],
      contraindications: ['피가 배어 나와도 기존 거즈를 떼지 말고 새 거즈를 덧대어 압박합니다.'],
    ),
    EmergencyProtocolModel(
      protocolId: 'PROTO-ANAPHYLAXIS',
      situation: 'anaphylaxis',
      title: '아나필락시스 (중증 알레르기)',
      emergencyLevel: 'critical_119',
      call119: true,
      sourceDocId: 'EXT-22',
      sourceDoc: '아나필락시스',
      keyMetrics: {'최우선 조치': '즉시 119 + 본인 처방 에피네프린'},
      steps: [
        '입술·목 부종, 호흡곤란, 전신 두드러기 시 즉시 119에 신고합니다.',
        '본인 처방 에피네프린 자가주사기가 있으면 사용을 돕습니다.',
      ],
      contraindications: ['의식이 저하된 환자에게 물이나 약을 입으로 주지 않습니다.'],
    ),
    EmergencyProtocolModel(
      protocolId: 'PROTO-HYPOGLYCEMIA',
      situation: 'hypoglycemia',
      title: '저혈당 · 당뇨 급성',
      emergencyLevel: 'urgent',
      call119: false,
      sourceDocId: 'EXT-19',
      sourceDoc: '당뇨병 합병증(저혈당)',
      keyMetrics: {'의식 있을 때': '당질 15~20g 섭취 후 15분 휴식'},
      steps: [
        '의식이 명료하면 주스 반 잔·설탕 1큰술·사탕 3~4개 등 단순당 15~20g을 섭취합니다.',
        '의식이 없거나 삼킬 수 없으면 절대 먹이지 말고 즉시 119에 신고합니다.',
      ],
      contraindications: ['의식이 없는 저혈당 환자에게 주스·사탕을 억지로 먹이지 않습니다.'],
    ),
  ];
}
