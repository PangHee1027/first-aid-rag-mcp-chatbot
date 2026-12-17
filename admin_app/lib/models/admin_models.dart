// FastAPI `/api/v1/admin/*` 응답 데이터 모델 모음.

class AdminOverviewData {
  const AdminOverviewData({
    required this.authMode,
    required this.privacyPolicy,
    required this.systemHealth,
    required this.knowledgeSummary,
    required this.stats,
    this.estimatedCost = const {},
    required this.recentRefuseSessions,
    required this.recent119Sessions,
  });

  final String authMode;
  final String privacyPolicy;
  final Map<String, dynamic> systemHealth;
  final Map<String, dynamic> knowledgeSummary;
  final Map<String, dynamic> stats;
  final Map<String, dynamic> estimatedCost;
  final List<Map<String, dynamic>> recentRefuseSessions;
  final List<Map<String, dynamic>> recent119Sessions;

  factory AdminOverviewData.fromJson(Map<String, dynamic> json) {
    List<Map<String, dynamic>> mapList(dynamic raw) {
      if (raw is! List) return const [];
      return raw.whereType<Map<String, dynamic>>().toList();
    }

    return AdminOverviewData(
      authMode: (json['auth_mode'] ?? 'dev_open').toString(),
      privacyPolicy: (json['privacy_policy'] ?? 'zero_retention_media').toString(),
      systemHealth: (json['system_health'] as Map<String, dynamic>?) ?? const {},
      knowledgeSummary: (json['knowledge_summary'] as Map<String, dynamic>?) ?? const {},
      stats: (json['stats'] as Map<String, dynamic>?) ?? const {},
      estimatedCost: (json['estimated_cost'] as Map<String, dynamic>?) ?? const {},
      recentRefuseSessions: mapList(json['recent_refuse_sessions']),
      recent119Sessions: mapList(json['recent_119_sessions']),
    );
  }
}

class AdminTurnItem {
  const AdminTurnItem({
    required this.role,
    required this.content,
    required this.timestamp,
    this.routeTaken,
    this.emergencyLevel,
    this.call119 = false,
    this.latencyMs,
    this.redFlags = const [],
    this.detectedSituations = const [],
    this.traceSteps = const [],
    this.citationsCount,
    this.isRefused,
  });

  final String role;
  final String content;
  final String timestamp;
  final String? routeTaken;
  final String? emergencyLevel;
  final bool call119;
  final double? latencyMs;
  final List<String> redFlags;
  final List<String> detectedSituations;
  final List<String> traceSteps;
  final int? citationsCount;
  final bool? isRefused;

  factory AdminTurnItem.fromJson(Map<String, dynamic> json) {
    List<String> strList(dynamic raw) {
      if (raw is! List) return const [];
      return raw.map((e) => e.toString()).toList();
    }

    return AdminTurnItem(
      role: (json['role'] ?? 'user').toString(),
      content: (json['content'] ?? '').toString(),
      timestamp: (json['timestamp'] ?? '').toString(),
      routeTaken: json['route_taken']?.toString(),
      emergencyLevel: json['emergency_level']?.toString(),
      call119: json['call_119'] == true,
      latencyMs: (json['latency_ms'] is num) ? (json['latency_ms'] as num).toDouble() : null,
      redFlags: strList(json['red_flags']),
      detectedSituations: strList(json['detected_situations']),
      traceSteps: strList(json['trace_steps']),
      citationsCount:
          (json['citations_count'] is num) ? (json['citations_count'] as num).toInt() : null,
      isRefused: json['is_refused'] is bool ? json['is_refused'] as bool : null,
    );
  }
}

class AdminSessionItem {
  const AdminSessionItem({
    required this.sessionId,
    required this.createdAt,
    required this.updatedAt,
    required this.patientContext,
    required this.turnPairs,
    required this.totalMessages,
    required this.hasRefuse,
    required this.has119,
    required this.hasSlow,
    required this.lastRoute,
    required this.lastUserMessage,
    required this.maxLatencyMs,
    required this.turns,
  });

  final String sessionId;
  final String createdAt;
  final String updatedAt;
  final Map<String, dynamic> patientContext;
  final int turnPairs;
  final int totalMessages;
  final bool hasRefuse;
  final bool has119;
  final bool hasSlow;
  final String? lastRoute;
  final String lastUserMessage;
  final double? maxLatencyMs;
  final List<AdminTurnItem> turns;

  factory AdminSessionItem.fromJson(Map<String, dynamic> json) {
    final rawTurns = json['turns'] is List ? json['turns'] as List : const [];
    return AdminSessionItem(
      sessionId: (json['session_id'] ?? '').toString(),
      createdAt: (json['created_at'] ?? '').toString(),
      updatedAt: (json['updated_at'] ?? '').toString(),
      patientContext: (json['patient_context'] as Map<String, dynamic>?) ?? const {},
      turnPairs: (json['turn_pairs'] is num) ? (json['turn_pairs'] as num).toInt() : 0,
      totalMessages: (json['total_messages'] is num) ? (json['total_messages'] as num).toInt() : 0,
      hasRefuse: json['has_refuse'] == true,
      has119: json['has_119'] == true,
      hasSlow: json['has_slow'] == true,
      lastRoute: json['last_route']?.toString(),
      lastUserMessage: (json['last_user_message'] ?? '').toString(),
      maxLatencyMs:
          (json['max_latency_ms'] is num) ? (json['max_latency_ms'] as num).toDouble() : null,
      turns: rawTurns
          .whereType<Map<String, dynamic>>()
          .map(AdminTurnItem.fromJson)
          .toList(),
    );
  }
}

class DebugChunkItem {
  const DebugChunkItem({
    required this.chunkId,
    required this.docName,
    required this.sourceType,
    required this.page,
    required this.score,
    required this.lexicalOverlap,
    required this.rrfScore,
    required this.textPreview,
  });

  final String chunkId;
  final String docName;
  final String sourceType;
  final String page;
  final double score;
  final double lexicalOverlap;
  final double rrfScore;
  final String textPreview;

  factory DebugChunkItem.fromJson(Map<String, dynamic> json) {
    return DebugChunkItem(
      chunkId: (json['chunk_id'] ?? '').toString(),
      docName: (json['doc_name'] ?? '').toString(),
      sourceType: (json['source_type'] ?? '').toString(),
      page: (json['page'] ?? '').toString(),
      score: (json['score'] is num) ? (json['score'] as num).toDouble() : 0.0,
      lexicalOverlap: (json['lexical_overlap'] is num)
          ? (json['lexical_overlap'] as num).toDouble()
          : 0.0,
      rrfScore: (json['rrf_score'] is num) ? (json['rrf_score'] as num).toDouble() : 0.0,
      textPreview: (json['text_preview'] ?? '').toString(),
    );
  }
}

class DebugInspectResult {
  const DebugInspectResult({
    required this.query,
    required this.triageMs,
    required this.retrievalMs,
    required this.triage,
    required this.retrievalError,
    required this.chunks,
  });

  final String query;
  final double triageMs;
  final double retrievalMs;
  final Map<String, dynamic> triage;
  final String? retrievalError;
  final List<DebugChunkItem> chunks;

  factory DebugInspectResult.fromJson(Map<String, dynamic> json) {
    final rawChunks = json['chunks'] is List ? json['chunks'] as List : const [];
    return DebugInspectResult(
      query: (json['query'] ?? '').toString(),
      triageMs: (json['triage_ms'] is num) ? (json['triage_ms'] as num).toDouble() : 0.0,
      retrievalMs: (json['retrieval_ms'] is num) ? (json['retrieval_ms'] as num).toDouble() : 0.0,
      triage: (json['triage'] as Map<String, dynamic>?) ?? const {},
      retrievalError: json['retrieval_error']?.toString(),
      chunks: rawChunks
          .whereType<Map<String, dynamic>>()
          .map(DebugChunkItem.fromJson)
          .toList(),
    );
  }
}

class AdminEvaluationsData {
  const AdminEvaluationsData({
    this.goldenQa,
    this.e2e,
    this.stress,
    this.figurativeOod,
  });

  final Map<String, dynamic>? goldenQa;
  final Map<String, dynamic>? e2e;
  final Map<String, dynamic>? stress;
  final Map<String, dynamic>? figurativeOod;

  factory AdminEvaluationsData.fromJson(Map<String, dynamic> json) {
    Map<String, dynamic>? optMap(dynamic v) => v is Map<String, dynamic> ? v : null;
    return AdminEvaluationsData(
      goldenQa: optMap(json['golden_qa']),
      e2e: optMap(json['e2e']),
      stress: optMap(json['stress']),
      figurativeOod: optMap(json['figurative_ood']),
    );
  }
}

class AdminKnowledgeData {
  const AdminKnowledgeData({
    required this.totalDocuments,
    required this.totalIndexedChunks,
    required this.documents,
    required this.redFlagRules,
    required this.protocols,
  });

  final int totalDocuments;
  final int totalIndexedChunks;
  final List<Map<String, dynamic>> documents;
  final List<Map<String, dynamic>> redFlagRules;
  final List<Map<String, dynamic>> protocols;

  factory AdminKnowledgeData.fromJson(Map<String, dynamic> json) {
    List<Map<String, dynamic>> mapList(dynamic raw) {
      if (raw is! List) return const [];
      return raw.whereType<Map<String, dynamic>>().toList();
    }

    final summary = (json['catalog_summary'] as Map<String, dynamic>?) ?? const {};
    return AdminKnowledgeData(
      totalDocuments: (summary['total_documents'] is num)
          ? (summary['total_documents'] as num).toInt()
          : 0,
      totalIndexedChunks: (summary['total_indexed_chunks'] is num)
          ? (summary['total_indexed_chunks'] as num).toInt()
          : 0,
      documents: mapList(json['documents']),
      redFlagRules: mapList(json['red_flag_rules']),
      protocols: mapList(json['protocols']),
    );
  }
}
