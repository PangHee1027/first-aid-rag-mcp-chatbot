import 'dart:io';
import 'dart:typed_data';

import 'package:path_provider/path_provider.dart';

Future<String> createPlatformTempRecordingPath() async {
  final dir = await getTemporaryDirectory();
  final ts = DateTime.now().millisecondsSinceEpoch;
  return '${dir.path}${Platform.pathSeparator}first_aid_ptt_$ts.m4a';
}

Future<({Uint8List bytes, String filename})> readAndPurgePlatformRecording(
  String path,
) async {
  final file = File(path);
  try {
    if (!await file.exists()) {
      throw Exception('녹음 파일을 찾을 수 없습니다.');
    }
    final bytes = await file.readAsBytes();
    final lower = path.toLowerCase();
    final filename = lower.endsWith('.wav')
        ? 'voice.wav'
        : lower.endsWith('.webm')
            ? 'voice.webm'
            : 'voice.m4a';
    return (bytes: bytes, filename: filename);
  } finally {
    try {
      if (await file.exists()) {
        await file.delete();
      }
    } catch (_) {
      // 임시 캐시 삭제 실패는 흐름을 막지 않음
    }
  }
}

Future<void> deletePlatformTempRecording(String? path) async {
  if (path == null || path.isEmpty) return;
  try {
    final file = File(path);
    if (await file.exists()) {
      await file.delete();
    }
  } catch (_) {
    // 무시
  }
}
