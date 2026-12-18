import 'dart:convert';

import '../models/models.dart';
import 'history_store_stub.dart'
    if (dart.library.io) 'history_store_io.dart' as platform_store;

/// 기기 내 로컬 저장용 단일 대화 턴 모델 (사진 원본 바이트는 저장하지 않음 — Privacy-First).
class SavedChatTurn {
  const SavedChatTurn({
    required this.userQuestion,
    required this.answer,
    required this.emergencyLevel,
    required this.call119,
    this.redFlags = const [],
    this.contraindications = const [],
    this.detectedSituations = const [],
    this.suggestedFollowups = const [],
    this.citations = const [],
    this.visionSummary,
    this.visionSigns = const [],
    this.isRefused = false,
    this.needsClarification = false,
  });

  final String userQuestion;
  final String answer;
  final String emergencyLevel;
  final bool call119;
  final List<String> redFlags;
  final List<String> contraindications;
  final List<String> detectedSituations;
  final List<FollowupSuggestion> suggestedFollowups;
  final List<CitationItem> citations;
  final String? visionSummary;
  final List<String> visionSigns;
  final bool isRefused;
  final bool needsClarification;

  Map<String, dynamic> toJson() => {
        'user_question': userQuestion,
        'answer': answer,
        'emergency_level': emergencyLevel,
        'call_119': call119,
        'red_flags': redFlags,
        'contraindications': contraindications,
        'detected_situations': detectedSituations,
        'suggested_followups':
            suggestedFollowups.map((f) => f.toJson()).toList(),
        'citations': citations
            .map(
              (c) => {
                'doc_name': c.docName,
                'source_type': c.sourceType,
                'chunk_id': c.chunkId,
                'page': c.page,
                'snippet': c.snippet,
              },
            )
            .toList(),
        'vision_summary': visionSummary,
        'vision_signs': visionSigns,
        'is_refused': isRefused,
        'needs_clarification': needsClarification,
      };

  factory SavedChatTurn.fromJson(Map<String, dynamic> json) {
    final rawCitations = (json['citations'] as List<dynamic>? ?? const [])
        .whereType<Map<String, dynamic>>()
        .map(CitationItem.fromJson)
        .toList();
    final rawFollowups = (json['suggested_followups'] as List<dynamic>? ?? const [])
        .whereType<Map<String, dynamic>>()
        .map(FollowupSuggestion.fromJson)
        .where((f) => f.label.isNotEmpty && f.query.isNotEmpty)
        .toList();
    return SavedChatTurn(
      userQuestion: (json['user_question'] ?? '').toString(),
      answer: (json['answer'] ?? '').toString(),
      emergencyLevel: (json['emergency_level'] ?? 'standard').toString(),
      call119: json['call_119'] == true,
      redFlags: (json['red_flags'] as List<dynamic>? ?? const [])
          .map((e) => e.toString())
          .toList(),
      contraindications:
          (json['contraindications'] as List<dynamic>? ?? const [])
              .map((e) => e.toString())
              .toList(),
      detectedSituations:
          (json['detected_situations'] as List<dynamic>? ?? const [])
              .map((e) => e.toString())
              .toList(),
      suggestedFollowups: rawFollowups,
      citations: rawCitations,
      visionSummary: json['vision_summary']?.toString(),
      visionSigns: (json['vision_signs'] as List<dynamic>? ?? const [])
          .map((e) => e.toString())
          .toList(),
      isRefused: json['is_refused'] == true,
      needsClarification: json['needs_clarification'] == true,
    );
  }

  /// 로컬 기록에서 화면 표시용 `ChatTurn`으로 복원합니다.
  ChatTurn toChatTurn() {
    final resp = QAResponseModel(
      question: userQuestion,
      answer: answer,
      citations: citations,
      routeTaken: isRefused ? 'refuse' : (needsClarification ? 'clarify' : 'rag'),
      emergencyLevel: emergencyLevel,
      call119: call119,
      isRefused: isRefused,
      needsClarification: needsClarification,
      redFlags: redFlags,
      contraindications: contraindications,
      detectedSituations: detectedSituations,
      suggestedFollowups: suggestedFollowups,
    );
    final vision = (visionSummary != null && visionSummary!.isNotEmpty)
        ? VisionAnalysisResult(
            isMedicalRelevant: true,
            visualSummary: visionSummary!,
            observedSigns: visionSigns,
            suspectedCategory: 'other',
            severityHint: call119 ? 'critical_119' : emergencyLevel,
            confidence: 'medium',
            ragQuery: userQuestion,
            cautionNote: '',
          )
        : null;
    return ChatTurn(
      userQuestion: userQuestion,
      streamingAnswer: answer,
      finalResponse: resp,
      visionResult: vision,
      isStreaming: false,
    );
  }

  static SavedChatTurn? fromChatTurn(ChatTurn turn) {
    final answerText = turn.streamingAnswer.trim();
    if (answerText.isEmpty || turn.isStreaming) return null;
    final resp = turn.finalResponse;
    return SavedChatTurn(
      userQuestion: turn.userQuestion,
      answer: answerText,
      emergencyLevel: turn.emergencyLevel,
      call119: turn.call119,
      redFlags: turn.redFlags,
      contraindications: resp?.contraindications ?? const [],
      detectedSituations: turn.detectedSituations,
      suggestedFollowups: turn.suggestedFollowups,
      citations: resp?.citations ?? const [],
      visionSummary: turn.visionResult?.isMedicalRelevant == true
          ? turn.visionResult!.visualSummary
          : null,
      visionSigns: turn.visionResult?.isMedicalRelevant == true
          ? turn.visionResult!.observedSigns
          : const [],
      isRefused: resp?.isRefused ?? false,
      needsClarification: resp?.needsClarification ?? false,
    );
  }
}

/// 로그인 없이 기기 내부에만 저장되는 상담 세션 기록 모델.
class SavedChatSession {
  const SavedChatSession({
    required this.sessionId,
    required this.title,
    required this.updatedAt,
    required this.emergencyLevel,
    required this.call119,
    required this.turns,
  });

  final String sessionId;
  final String title;
  final DateTime updatedAt;
  final String emergencyLevel;
  final bool call119;
  final List<SavedChatTurn> turns;

  Map<String, dynamic> toJson() => {
        'session_id': sessionId,
        'title': title,
        'updated_at': updatedAt.toIso8601String(),
        'emergency_level': emergencyLevel,
        'call_119': call119,
        'turns': turns.map((t) => t.toJson()).toList(),
      };

  factory SavedChatSession.fromJson(Map<String, dynamic> json) {
    final rawTurns = (json['turns'] as List<dynamic>? ?? const [])
        .whereType<Map<String, dynamic>>()
        .map(SavedChatTurn.fromJson)
        .toList();
    return SavedChatSession(
      sessionId: (json['session_id'] ?? '').toString(),
      title: (json['title'] ?? '응급 상담').toString(),
      updatedAt:
          DateTime.tryParse((json['updated_at'] ?? '').toString()) ?? DateTime.now(),
      emergencyLevel: (json['emergency_level'] ?? 'standard').toString(),
      call119: json['call_119'] == true,
      turns: rawTurns,
    );
  }
}

abstract class ChatHistoryStore {
  Future<List<SavedChatSession>> loadSessions();
  Future<void> saveSession(SavedChatSession session);
  Future<void> deleteSession(String sessionId);
  Future<void> clearAll();
}

/// Android/iOS 기기 문서 디렉터리(`first_aid_chat_history_v1.json`)에 최대 30개 세션을 영속 저장합니다.
class DeviceChatHistoryStore implements ChatHistoryStore {
  static const int _maxSessions = 30;
  List<SavedChatSession>? _cache;

  @override
  Future<List<SavedChatSession>> loadSessions() async {
    if (_cache != null) return List<SavedChatSession>.from(_cache!);
    final raw = await platform_store.readHistoryJson();
    if (raw == null || raw.trim().isEmpty) {
      _cache = <SavedChatSession>[];
      return <SavedChatSession>[];
    }
    try {
      final decoded = jsonDecode(raw);
      if (decoded is List) {
        final list = decoded
            .whereType<Map<String, dynamic>>()
            .map(SavedChatSession.fromJson)
            .where((s) => s.turns.isNotEmpty)
            .toList()
          ..sort((a, b) => b.updatedAt.compareTo(a.updatedAt));
        _cache = list;
        return List<SavedChatSession>.from(list);
      }
    } catch (_) {
      // 손상된 로컬 JSON 무시
    }
    _cache = <SavedChatSession>[];
    return <SavedChatSession>[];
  }

  Future<void> _persist(List<SavedChatSession> sessions) async {
    final trimmed = sessions.take(_maxSessions).toList();
    _cache = trimmed;
    final encoded = jsonEncode(trimmed.map((s) => s.toJson()).toList());
    await platform_store.writeHistoryJson(encoded);
  }

  @override
  Future<void> saveSession(SavedChatSession session) async {
    if (session.turns.isEmpty) return;
    final list = await loadSessions();
    list.removeWhere((s) => s.sessionId == session.sessionId);
    list.insert(0, session);
    await _persist(list);
  }

  @override
  Future<void> deleteSession(String sessionId) async {
    final list = await loadSessions();
    list.removeWhere((s) => s.sessionId == sessionId);
    await _persist(list);
  }

  @override
  Future<void> clearAll() async {
    await _persist(<SavedChatSession>[]);
  }
}

/// 위젯 테스트 및 웹 인메모리 용도의 상담 기록 저장소.
class InMemoryChatHistoryStore implements ChatHistoryStore {
  final List<SavedChatSession> _sessions = <SavedChatSession>[];

  @override
  Future<List<SavedChatSession>> loadSessions() async =>
      List<SavedChatSession>.from(_sessions);

  @override
  Future<void> saveSession(SavedChatSession session) async {
    if (session.turns.isEmpty) return;
    _sessions.removeWhere((s) => s.sessionId == session.sessionId);
    _sessions.insert(0, session);
  }

  @override
  Future<void> deleteSession(String sessionId) async {
    _sessions.removeWhere((s) => s.sessionId == sessionId);
  }

  @override
  Future<void> clearAll() async {
    _sessions.clear();
  }
}
