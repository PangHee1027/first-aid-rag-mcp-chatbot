import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;

import '../models/admin_models.dart';

const String _envAdminApiBaseUrl = String.fromEnvironment('API_BASE_URL');

/// FastAPI `/api/v1/admin/*` 전용 운영 API 클라이언트.
class AdminApiClient {
  AdminApiClient({
    String? baseUrl,
    String adminKey = '',
    http.Client? httpClient,
  })  : _baseUrl = (baseUrl ?? resolveDefaultBaseUrl()).replaceAll(RegExp(r'/+$'), ''),
        _adminKey = adminKey.trim(),
        _client = httpClient ?? http.Client();

  String _baseUrl;
  String _adminKey;
  final http.Client _client;

  String get baseUrl => _baseUrl;
  String get adminKey => _adminKey;

  void updateConfig({String? baseUrl, String? adminKey}) {
    if (baseUrl != null && baseUrl.trim().isNotEmpty) {
      _baseUrl = baseUrl.trim().replaceAll(RegExp(r'/+$'), '');
    }
    if (adminKey != null) {
      _adminKey = adminKey.trim();
    }
  }

  static String resolveDefaultBaseUrl() {
    if (_envAdminApiBaseUrl.trim().isNotEmpty) {
      return _envAdminApiBaseUrl.trim();
    }
    if (kIsWeb) {
      return 'http://127.0.0.1:8000';
    }
    if (defaultTargetPlatform == TargetPlatform.android) {
      return 'http://10.0.2.2:8000';
    }
    return 'http://127.0.0.1:8000';
  }

  Map<String, String> _headers({bool jsonBody = false}) {
    final h = <String, String>{};
    if (jsonBody) h['Content-Type'] = 'application/json';
    if (_adminKey.isNotEmpty) h['X-Admin-Key'] = _adminKey;
    return h;
  }

  Map<String, dynamic> _decodeResponse(http.Response resp) {
    final text = utf8.decode(resp.bodyBytes);
    if (resp.statusCode < 200 || resp.statusCode >= 300) {
      String detail = 'HTTP ${resp.statusCode}';
      try {
        final decoded = jsonDecode(text);
        if (decoded is Map<String, dynamic> && decoded['detail'] != null) {
          detail = decoded['detail'].toString();
        }
      } catch (_) {
        // 기본 메시지 유지
      }
      throw Exception(detail);
    }
    return jsonDecode(text) as Map<String, dynamic>;
  }

  Future<AdminOverviewData> fetchOverview() async {
    final uri = Uri.parse('$_baseUrl/api/v1/admin/overview');
    final resp = await _client.get(uri, headers: _headers()).timeout(const Duration(seconds: 10));
    return AdminOverviewData.fromJson(_decodeResponse(resp));
  }

  Future<List<AdminSessionItem>> fetchSessions({
    String filter = 'all',
    int limit = 50,
  }) async {
    final uri = Uri.parse('$_baseUrl/api/v1/admin/sessions').replace(
      queryParameters: {'filter': filter, 'limit': limit.toString()},
    );
    final resp = await _client.get(uri, headers: _headers()).timeout(const Duration(seconds: 10));
    final decoded = _decodeResponse(resp);
    final raw = decoded['sessions'] is List ? decoded['sessions'] as List : const [];
    return raw.whereType<Map<String, dynamic>>().map(AdminSessionItem.fromJson).toList();
  }

  Future<void> deleteSession(String sessionId) async {
    final uri = Uri.parse('$_baseUrl/api/v1/admin/sessions/$sessionId');
    final resp =
        await _client.delete(uri, headers: _headers()).timeout(const Duration(seconds: 10));
    _decodeResponse(resp);
  }

  Future<int> clearAllSessions() async {
    final uri = Uri.parse('$_baseUrl/api/v1/admin/sessions?confirm=true');
    final resp =
        await _client.delete(uri, headers: _headers()).timeout(const Duration(seconds: 10));
    final decoded = _decodeResponse(resp);
    return (decoded['deleted_count'] is num) ? (decoded['deleted_count'] as num).toInt() : 0;
  }

  Future<DebugInspectResult> inspectQuery({
    required String query,
    int topK = 6,
  }) async {
    final uri = Uri.parse('$_baseUrl/api/v1/admin/debug/inspect');
    final resp = await _client
        .post(
          uri,
          headers: _headers(jsonBody: true),
          body: jsonEncode({'query': query, 'top_k': topK}),
        )
        .timeout(const Duration(seconds: 25));
    return DebugInspectResult.fromJson(_decodeResponse(resp));
  }

  Future<AdminEvaluationsData> fetchEvaluations() async {
    final uri = Uri.parse('$_baseUrl/api/v1/admin/evaluations');
    final resp = await _client.get(uri, headers: _headers()).timeout(const Duration(seconds: 10));
    return AdminEvaluationsData.fromJson(_decodeResponse(resp));
  }

  Future<AdminKnowledgeData> fetchKnowledge() async {
    final uri = Uri.parse('$_baseUrl/api/v1/admin/knowledge');
    final resp = await _client.get(uri, headers: _headers()).timeout(const Duration(seconds: 10));
    return AdminKnowledgeData.fromJson(_decodeResponse(resp));
  }
}
