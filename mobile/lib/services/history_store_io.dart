import 'dart:io';

import 'package:path_provider/path_provider.dart';

const String _kHistoryFileName = 'first_aid_chat_history_v1.json';

Future<File> _resolveFile() async {
  final dir = await getApplicationDocumentsDirectory();
  return File('${dir.path}${Platform.pathSeparator}$_kHistoryFileName');
}

Future<String?> readHistoryJson() async {
  try {
    final file = await _resolveFile();
    if (!await file.exists()) return null;
    return await file.readAsString();
  } catch (_) {
    return null;
  }
}

Future<void> writeHistoryJson(String content) async {
  try {
    final file = await _resolveFile();
    await file.writeAsString(content, flush: true);
  } catch (_) {
    // 디스크 쓰기 실패 시 앱 크래시 방지
  }
}
