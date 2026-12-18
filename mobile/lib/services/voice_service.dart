import 'package:flutter/foundation.dart';
import 'package:flutter_tts/flutter_tts.dart';
import 'package:record/record.dart';

import 'audio_io_helper.dart';

/// 녹음 완료 결과 (메모리 바이트 + 확장자 포함 파일명).
typedef RecordedAudioData = ({Uint8List bytes, String filename});

/// Push-to-Talk 녹음 및 기기 내장 한국어 TTS 추상 인터페이스 (테스트 주입 가능).
abstract class VoiceController {
  Future<bool> hasMicPermission();
  Future<void> startRecording();
  Future<RecordedAudioData?> stopRecording();
  Future<void> cancelRecording();
  Future<void> speak(String text, {VoidCallback? onComplete});
  Future<void> stopSpeaking();
  Future<void> dispose();
}

/// 실제 기기 마이크(`record`) + 온디바이스 한국어 음성합성(`flutter_tts`) 구현체.
class DeviceVoiceController implements VoiceController {
  final AudioRecorder _recorder = AudioRecorder();
  final FlutterTts _tts = FlutterTts();

  bool _ttsInitialized = false;
  String? _activeRecordingPath;
  VoidCallback? _onSpeakComplete;

  Future<void> _ensureTtsReady() async {
    if (_ttsInitialized) return;
    _ttsInitialized = true;
    try {
      await _tts.setLanguage('ko-KR');
      // Android는 0.50이 자연스러운 기본 속도, Web Speech API는 1.0이 기본 속도
      await _tts.setSpeechRate(kIsWeb ? 0.98 : 0.50);
      await _tts.setPitch(1.0);
      await _tts.setVolume(1.0);
      await _tts.awaitSpeakCompletion(false);
    } catch (_) {
      // 일부 에뮬레이터/브라우저에서 설정 일부 미지원 시 기본값 유지
    }
    _tts.setCompletionHandler(() {
      final cb = _onSpeakComplete;
      _onSpeakComplete = null;
      cb?.call();
    });
    _tts.setCancelHandler(() {
      final cb = _onSpeakComplete;
      _onSpeakComplete = null;
      cb?.call();
    });
    _tts.setErrorHandler((_) {
      final cb = _onSpeakComplete;
      _onSpeakComplete = null;
      cb?.call();
    });
  }

  @override
  Future<bool> hasMicPermission() async {
    return _recorder.hasPermission();
  }

  @override
  Future<void> startRecording() async {
    await stopSpeaking();
    final path = await createTempRecordingPath();
    _activeRecordingPath = path;

    final config = kIsWeb
        ? const RecordConfig(
            encoder: AudioEncoder.opus,
            sampleRate: 16000,
            bitRate: 32000,
            echoCancel: true,
            noiseSuppress: true,
            autoGain: true,
          )
        : const RecordConfig(
            encoder: AudioEncoder.aacLc,
            sampleRate: 16000,
            numChannels: 1,
            bitRate: 32000,
            echoCancel: true,
            noiseSuppress: true,
            autoGain: true,
          );

    await _recorder.start(config, path: path);
  }

  @override
  Future<RecordedAudioData?> stopRecording() async {
    final recordedPath = await _recorder.stop();
    final targetPath = (recordedPath != null && recordedPath.isNotEmpty)
        ? recordedPath
        : _activeRecordingPath;
    _activeRecordingPath = null;
    if (targetPath == null || targetPath.isEmpty) {
      return null;
    }
    return readAndPurgeRecording(targetPath);
  }

  @override
  Future<void> cancelRecording() async {
    try {
      if (await _recorder.isRecording()) {
        await _recorder.cancel();
      }
    } catch (_) {
      // 이미 중지된 경우 무시
    }
    await deleteTempRecording(_activeRecordingPath);
    _activeRecordingPath = null;
  }

  @override
  Future<void> speak(String text, {VoidCallback? onComplete}) async {
    final cleaned = text.trim();
    if (cleaned.isEmpty) {
      onComplete?.call();
      return;
    }
    await _ensureTtsReady();
    await _tts.stop();
    _onSpeakComplete = onComplete;
    final result = await _tts.speak(cleaned);
    // 일부 웹 브라우저에서 speak가 즉시 실패 코드(0)를 반환하면 완료 콜백 호출
    if (result == 0) {
      final cb = _onSpeakComplete;
      _onSpeakComplete = null;
      cb?.call();
    }
  }

  @override
  Future<void> stopSpeaking() async {
    _onSpeakComplete = null;
    if (!_ttsInitialized) return;
    try {
      await _tts.stop();
    } catch (_) {
      // 무시
    }
  }

  @override
  Future<void> dispose() async {
    await cancelRecording();
    await stopSpeaking();
    try {
      await _recorder.dispose();
    } catch (_) {
      // 무시
    }
  }
}

/// 응급처치 마크다운 답변을 한국어 음성 안내(TTS)에 최적화된 문장으로 정제합니다.
String sanitizeForKoreanSpeech(
  String markdown, {
  bool call119 = false,
  bool skipRepeated119Lead = false,
  List<String> redFlags = const [],
}) {
  var text = markdown;

  // 마크다운 링크 [텍스트](URL) -> 텍스트
  text = text.replaceAllMapped(
    RegExp(r'\[([^\]]+)\]\([^\)]+\)'),
    (m) => m.group(1) ?? '',
  );
  // 출처 태그 및 URL 제거
  text = text.replaceAll(RegExp(r'\[출처[^\]]*\]'), '');
  text = text.replaceAll(RegExp(r'https?://\S+'), '');
  // 마크다운 기호(#, *, _, `, >) 제거
  text = text.replaceAll(RegExp(r'^#{1,6}\s*', multiLine: true), '');
  text = text.replaceAll(RegExp(r'[*_`~>]+'), '');
  // 불릿 기호(- , • )를 자연스러운 문장 구분으로 변환
  text = text.replaceAll(RegExp(r'^\s*[-•]\s+', multiLine: true), '');
  // 줄바꿈을 마침표/쉼표 느낌의 휴지로 변환
  text = text.replaceAll(RegExp(r'\n+'), '. ');
  text = text.replaceAll(RegExp(r'\.\s*\.+'), '.');
  text = text.replaceAll(RegExp(r'\s{2,}'), ' ').trim();

  // 이미 119가 안내·신고된 세션의 후속 턴에서는 서두의 반복 119 문구를 건너뛰고 바로 처치 단계부터 읽어줍니다 (ADR-38).
  if (skipRepeated119Lead) {
    final trimmedLead = text.replaceFirst(
      RegExp(
        r'^(?:즉시\s*확인(?:\s*\/\s*119\s*신고\s*기준)?\.?\s*)?(?:지금\s*)?(?:즉시\s*)?119에\s*신고하세요\.?\s*',
      ),
      '',
    ).trim();
    if (trimmedLead.length >= 15) {
      text = trimmedLead;
    }
  }

  final buffer = StringBuffer();
  if (call119 &&
      !skipRepeated119Lead &&
      !text.startsWith('119') &&
      !text.contains('지금 즉시 119')) {
    buffer.write('긴급 안내입니다. 지금 즉시 119에 신고하세요. ');
  }
  buffer.write(text);

  final spoken = buffer.toString().trim();
  // Android TTS 안정성을 위해 과도하게 긴 본문은 핵심 앞부분으로 제한
  const maxChars = 900;
  if (spoken.length <= maxChars) return spoken;
  return '${spoken.substring(0, maxChars)}... 자세한 내용은 화면을 확인하세요.';
}
