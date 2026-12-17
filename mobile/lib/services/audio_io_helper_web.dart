import 'dart:typed_data';

import 'package:http/http.dart' as http;

Future<String> createPlatformTempRecordingPath() async => '';

Future<({Uint8List bytes, String filename})> readAndPurgePlatformRecording(
  String path,
) async {
  final resp = await http.get(Uri.parse(path));
  if (resp.statusCode < 200 || resp.statusCode >= 300) {
    throw Exception('브라우저 녹음 데이터를 읽지 못했습니다.');
  }
  final ct = (resp.headers['content-type'] ?? '').toLowerCase();
  final filename = ct.contains('wav')
      ? 'voice.wav'
      : ct.contains('ogg')
          ? 'voice.ogg'
          : ct.contains('mp4') || ct.contains('m4a')
              ? 'voice.m4a'
              : 'voice.webm';
  return (bytes: resp.bodyBytes, filename: filename);
}

Future<void> deletePlatformTempRecording(String? path) async {
  // 웹 blob URL은 별도 파일 삭제 불필요
}
