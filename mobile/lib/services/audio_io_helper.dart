import 'dart:typed_data';

import 'audio_io_helper_io.dart'
    if (dart.library.js_interop) 'audio_io_helper_web.dart';

/// 녹음 임시 파일 경로 생성 (모바일/데스크톱: 임시 캐시 경로, 웹: 빈 문자열).
Future<String> createTempRecordingPath() => createPlatformTempRecordingPath();

/// 녹음된 오디오 바이트를 메모리로 읽고, 기기 임시 파일은 즉시 삭제합니다 (ADR-15).
Future<({Uint8List bytes, String filename})> readAndPurgeRecording(String path) =>
    readAndPurgePlatformRecording(path);

/// 취소된 녹음 임시 파일을 즉시 정리합니다.
Future<void> deleteTempRecording(String? path) =>
    deletePlatformTempRecording(path);
