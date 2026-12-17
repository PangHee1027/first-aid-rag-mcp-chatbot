import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;

import '../models/models.dart';
import 'http_client_factory.dart';

const String _envApiBaseUrl = String.fromEnvironment('API_BASE_URL');

/// FastAPI REST & SSE 백엔드 클라이언트.
class FirstAidApiClient {
  FirstAidApiClient({
    String? baseUrl,
    http.Client? httpClient,
  })  : _baseUrl = (baseUrl ?? resolveDefaultBaseUrl()).replaceAll(RegExp(r'/+$'), ''),
        _client = httpClient ?? createStreamingHttpClient();

  String _baseUrl;
  final http.Client _client;

  String get baseUrl => _baseUrl;

  void updateBaseUrl(String nextUrl) {
    final cleaned = nextUrl.trim().replaceAll(RegExp(r'/+$'), '');
    if (cleaned.isNotEmpty) {
      _baseUrl = cleaned;
    }
  }

  static String resolveDefaultBaseUrl() {
    if (_envApiBaseUrl.trim().isNotEmpty) {
      return _envApiBaseUrl.trim();
    }
    if (kIsWeb) {
      return 'http://127.0.0.1:8000';
    }
    if (defaultTargetPlatform == TargetPlatform.android) {
      return 'http://10.0.2.2:8000';
    }
    return 'http://127.0.0.1:8000';
  }

  /// `POST /api/v1/chat/stream` SSE 호출 (0.02초 `triage` 선표시 + 실시간 `token` 스트리밍).
  Future<QAResponseModel> streamChat({
    required String query,
    required String sessionId,
    Map<String, dynamic> patientContext = const {},
    void Function(String label)? onStatus,
    void Function(TriageEventData triage)? onTriage,
    void Function(String delta)? onToken,
  }) async {
    final uri = Uri.parse('$baseUrl/api/v1/chat/stream');
    final request = http.Request('POST', uri)
      ..headers['Content-Type'] = 'application/json'
      ..headers['Accept'] = 'text/event-stream'
      ..body = jsonEncode({
        'query': query,
        'session_id': sessionId,
        'model_mode': 'base',
        'use_stdio_mcp': false,
        'enable_llm_grading': true,
        'patient_context': patientContext,
      });

    try {
      final streamed = await _client.send(request).timeout(const Duration(seconds: 90));
      if (streamed.statusCode < 200 || streamed.statusCode >= 300) {
        throw Exception('HTTP ${streamed.statusCode}');
      }

      String currentEvent = 'message';
      QAResponseModel? finalAnswer;
      String? streamError;

      final lines = streamed.stream
          .transform(utf8.decoder)
          .transform(const LineSplitter());

      await for (final rawLine in lines) {
        final line = rawLine.trim();
        if (line.isEmpty) continue;
        if (line.startsWith('event:')) {
          currentEvent = line.substring(6).trim();
          continue;
        }
        if (!line.startsWith('data:')) continue;
        final dataStr = line.substring(5).trim();
        if (dataStr.isEmpty) continue;

        Map<String, dynamic> parsed;
        try {
          final decoded = jsonDecode(dataStr);
          if (decoded is! Map<String, dynamic>) continue;
          parsed = decoded;
        } catch (_) {
          continue;
        }

        if (currentEvent == 'status') {
          final label = (parsed['label'] ?? parsed['stage'] ?? '').toString();
          if (label.isNotEmpty) onStatus?.call(label);
        } else if (currentEvent == 'triage') {
          onTriage?.call(TriageEventData.fromJson(parsed));
        } else if (currentEvent == 'token') {
          final delta = (parsed['delta'] ?? '').toString();
          if (delta.isNotEmpty) onToken?.call(delta);
        } else if (currentEvent == 'answer') {
          finalAnswer = QAResponseModel.fromJson(parsed);
        } else if (currentEvent == 'error') {
          streamError = (parsed['message'] ?? '응답 생성 중 오류가 발생했습니다.').toString();
        }
      }

      if (finalAnswer != null) return finalAnswer;
      throw Exception(streamError ?? 'SSE 응답에서 최종 답변을 받지 못했습니다.');
    } catch (_) {
      // SSE 스트림 실패 시 단일 JSON 엔드포인트로 안전 폴백
      return _postChatFallback(
        query: query,
        sessionId: sessionId,
        patientContext: patientContext,
      );
    }
  }

  Future<QAResponseModel> _postChatFallback({
    required String query,
    required String sessionId,
    Map<String, dynamic> patientContext = const {},
  }) async {
    final uri = Uri.parse('$baseUrl/api/v1/chat');
    final resp = await _client
        .post(
          uri,
          headers: {'Content-Type': 'application/json'},
          body: jsonEncode({
            'query': query,
            'session_id': sessionId,
            'model_mode': 'base',
            'use_stdio_mcp': false,
            'enable_llm_grading': true,
            'patient_context': patientContext,
          }),
        )
        .timeout(const Duration(seconds: 60));
    if (resp.statusCode < 200 || resp.statusCode >= 300) {
      throw Exception('백엔드 연결 오류 (HTTP ${resp.statusCode})');
    }
    final decoded = jsonDecode(utf8.decode(resp.bodyBytes)) as Map<String, dynamic>;
    return QAResponseModel.fromJson(decoded);
  }

  /// `GET /api/v1/protocols` — 11종 레드플래그 + 25종 정형 응급 프로토콜 로드.
  Future<ProtocolsPayload> fetchProtocols() async {
    final uri = Uri.parse('$baseUrl/api/v1/protocols');
    final resp = await _client.get(uri).timeout(const Duration(seconds: 10));
    if (resp.statusCode < 200 || resp.statusCode >= 300) {
      throw Exception('프로토콜 조회 실패 (HTTP ${resp.statusCode})');
    }
    final json = jsonDecode(utf8.decode(resp.bodyBytes)) as Map<String, dynamic>;
    final rfList = <RedFlagRuleModel>[];
    if (json['red_flag_rules'] is List) {
      for (final item in json['red_flag_rules'] as List) {
        if (item is Map<String, dynamic>) rfList.add(RedFlagRuleModel.fromJson(item));
      }
    }
    final protoList = <EmergencyProtocolModel>[];
    if (json['protocols'] is List) {
      for (final item in json['protocols'] as List) {
        if (item is Map<String, dynamic>) {
          protoList.add(EmergencyProtocolModel.fromJson(item));
        }
      }
    }
    return ProtocolsPayload(redFlags: rfList, protocols: protoList);
  }

  /// `GET /api/v1/facilities/nearby` — 단일 호출로 주변 응급실(실시간 병상) + AED 동시 조회.
  Future<NearbyFacilitiesResult> fetchNearbyFacilities({
    String? sido,
    String? sigungu,
    double? lat,
    double? lon,
    int limit = 6,
  }) async {
    final params = <String, String>{'limit': limit.toString()};
    if (lat != null && lon != null) {
      params['lat'] = lat.toStringAsFixed(6);
      params['lon'] = lon.toStringAsFixed(6);
    } else if (sido != null && sido.trim().isNotEmpty) {
      params['sido'] = sido.trim();
      if (sigungu != null && sigungu.trim().isNotEmpty) {
        params['sigungu'] = sigungu.trim();
      }
    }
    final uri = Uri.parse('$baseUrl/api/v1/facilities/nearby')
        .replace(queryParameters: params);
    final resp = await _client.get(uri).timeout(const Duration(seconds: 12));
    if (resp.statusCode < 200 || resp.statusCode >= 300) {
      throw Exception('주변 응급실·AED 조회 실패 (HTTP ${resp.statusCode})');
    }
    final json = jsonDecode(utf8.decode(resp.bodyBytes)) as Map<String, dynamic>;
    return NearbyFacilitiesResult.fromJson(json);
  }

  /// `POST /api/v1/voice/transcribe` — Push-to-Talk 음성을 인메모리 STT로 한국어 텍스트 변환.
  Future<String> transcribeVoice({
    required Uint8List audioBytes,
    String filename = 'voice.m4a',
    String language = 'ko',
  }) async {
    final uri = Uri.parse('$baseUrl/api/v1/voice/transcribe');
    final request = http.MultipartRequest('POST', uri)
      ..fields['language'] = language
      ..files.add(
        http.MultipartFile.fromBytes(
          'file',
          audioBytes,
          filename: filename,
        ),
      );

    final streamed = await _client.send(request).timeout(const Duration(seconds: 30));
    final resp = await http.Response.fromStream(streamed);
    final bodyStr = utf8.decode(resp.bodyBytes);

    if (resp.statusCode < 200 || resp.statusCode >= 300) {
      String detail = '음성 인식 실패 (HTTP ${resp.statusCode})';
      try {
        final decoded = jsonDecode(bodyStr);
        if (decoded is Map<String, dynamic> && decoded['detail'] != null) {
          detail = decoded['detail'].toString();
        }
      } catch (_) {
        // 기본 메시지 유지
      }
      throw Exception(detail);
    }

    final decoded = jsonDecode(bodyStr) as Map<String, dynamic>;
    final text = (decoded['text'] ?? '').toString().trim();
    if (text.isEmpty) {
      throw Exception('음성이 인식되지 않았습니다. 조금 더 또렷하게 말씀해 주세요.');
    }
    return text;
  }

  /// `POST /api/v1/vision/analyze` — 스냅샷 사진을 디스크 저장 없이 인메모리 Visual Triage 분석.
  Future<VisionAnalysisResult> analyzeSnapshotPhoto({
    required Uint8List imageBytes,
    String filename = 'snapshot.jpg',
    String note = '',
  }) async {
    final uri = Uri.parse('$baseUrl/api/v1/vision/analyze');
    final request = http.MultipartRequest('POST', uri)
      ..fields['note'] = note.trim()
      ..files.add(
        http.MultipartFile.fromBytes(
          'file',
          imageBytes,
          filename: filename,
        ),
      );

    final streamed = await _client.send(request).timeout(const Duration(seconds: 45));
    final resp = await http.Response.fromStream(streamed);
    final bodyStr = utf8.decode(resp.bodyBytes);

    if (resp.statusCode < 200 || resp.statusCode >= 300) {
      String detail = '사진 분석 실패 (HTTP ${resp.statusCode})';
      try {
        final decoded = jsonDecode(bodyStr);
        if (decoded is Map<String, dynamic> && decoded['detail'] != null) {
          detail = decoded['detail'].toString();
        }
      } catch (_) {
        // 기본 메시지 유지
      }
      throw Exception(detail);
    }

    final decoded = jsonDecode(bodyStr) as Map<String, dynamic>;
    return VisionAnalysisResult.fromJson(decoded);
  }

  /// `DELETE /api/v1/sessions/{sessionId}` — 멀티턴 세션 초기화.
  Future<void> resetSession(String sessionId) async {
    try {
      final uri = Uri.parse('$baseUrl/api/v1/sessions/$sessionId');
      await _client.delete(uri).timeout(const Duration(seconds: 5));
    } catch (_) {
      // 초기화 실패는 UI 흐름을 막지 않음
    }
  }
}
