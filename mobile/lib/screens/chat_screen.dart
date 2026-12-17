import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../models/models.dart';
import '../services/api_client.dart';
import '../services/photo_service.dart';
import '../services/voice_service.dart';
import '../theme/first_aid_tokens.dart';
import '../widgets/common_widgets.dart';

/// Tab 1: `01-A` 상담 시작(눈앞 관찰 1초 체크) + `01-B` AI 응급 상담(SSE + 0.02초 119 선표시 + 음성 STT/TTS + 사진 Visual Triage).
class ChatScreen extends StatefulWidget {
  const ChatScreen({
    super.key,
    required this.apiClient,
    required this.onNavigateToFacilities,
    this.voiceController,
    this.photoPickerController,
  });

  final FirstAidApiClient apiClient;
  final VoidCallback onNavigateToFacilities;
  final VoiceController? voiceController;
  final PhotoPickerController? photoPickerController;

  @override
  State<ChatScreen> createState() => _ChatScreenState();
}

class _ChatScreenState extends State<ChatScreen> {
  final TextEditingController _inputController = TextEditingController();
  final TextEditingController _conditionsController = TextEditingController();
  final TextEditingController _allergiesController = TextEditingController();
  final ScrollController _scrollController = ScrollController();

  String _sessionId = 'flutter_${DateTime.now().millisecondsSinceEpoch}';
  String _selectedAge = '모름';
  final Set<String> _selectedSigns = <String>{};
  bool _showOptionalHistory = false;
  bool _isBusy = false;
  final List<ChatTurn> _turns = <ChatTurn>[];

  late final VoiceController _voice;
  late final bool _ownsVoiceController;
  late final PhotoPickerController _photoPicker;
  PickedPhotoData? _pendingPhoto;
  bool _isRecording = false;
  bool _isTranscribing = false;
  int _recordingSeconds = 0;
  Timer? _recordingTimer;
  bool _autoSpeak = false;
  int? _speakingTurnIndex;

  static const int _maxRecordingSeconds = 60;

  @override
  void initState() {
    super.initState();
    _ownsVoiceController = widget.voiceController == null;
    _voice = widget.voiceController ?? DeviceVoiceController();
    _photoPicker = widget.photoPickerController ?? DevicePhotoPickerController();
  }

  static const List<String> _ageOptions = ['모름', '성인', '소아 1세+', '영아 1세미만'];

  static const List<(String, String)> _observableSigns = [
    ('의식·반응 없음', '119 긴급'),
    ('숨을 안 쉬어요', '119 긴급'),
    ('목에 뭐가 걸림', '기도폐쇄'),
    ('피가 멈추지 않음', '대량출혈'),
    ('호흡곤란 · 목 부종', '알레르기·기도'),
    ('화상 · 골절 · 외상', '일반응급'),
  ];

  PreChatObservation get _observation => PreChatObservation(
        ageGroup: _selectedAge,
        observedSigns: _selectedSigns.toList(),
        knownConditions: _conditionsController.text,
        knownAllergies: _allergiesController.text,
      );

  @override
  void dispose() {
    _recordingTimer?.cancel();
    if (_ownsVoiceController) {
      unawaited(_voice.dispose());
    } else {
      unawaited(_voice.stopSpeaking());
    }
    _inputController.dispose();
    _conditionsController.dispose();
    _allergiesController.dispose();
    _scrollController.dispose();
    super.dispose();
  }

  Future<void> _stopSpeaking() async {
    await _voice.stopSpeaking();
    if (mounted && _speakingTurnIndex != null) {
      setState(() => _speakingTurnIndex = null);
    }
  }

  Future<void> _speakTurn(int turnIndex, ChatTurn turn) async {
    if (_speakingTurnIndex == turnIndex) {
      await _stopSpeaking();
      return;
    }
    final spokenText = sanitizeForKoreanSpeech(
      turn.streamingAnswer,
      call119: turn.call119 || turn.emergencyLevel == 'critical_119',
      redFlags: turn.redFlags,
    );
    if (spokenText.isEmpty) return;

    setState(() => _speakingTurnIndex = turnIndex);
    try {
      await _voice.speak(
        spokenText,
        onComplete: () {
          if (mounted && _speakingTurnIndex == turnIndex) {
            setState(() => _speakingTurnIndex = null);
          }
        },
      );
    } catch (_) {
      if (mounted) {
        setState(() => _speakingTurnIndex = null);
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text('기기 음성 안내(TTS)를 실행하지 못했습니다. 기기 음성 엔진 설정을 확인해 주세요.'),
          ),
        );
      }
    }
  }

  Future<void> _handleMicTap() async {
    if (_isBusy || _isTranscribing) return;
    if (_isRecording) {
      await _finishRecordingAndTranscribe();
    } else {
      await _startVoiceRecording();
    }
  }

  Future<void> _startVoiceRecording() async {
    try {
      final hasPermission = await _voice.hasMicPermission();
      if (!hasPermission) {
        if (!mounted) return;
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text('마이크 권한이 필요합니다. 기기 설정에서 마이크 접근을 허용해 주세요.'),
          ),
        );
        return;
      }

      await _stopSpeaking();
      await _voice.startRecording();
      if (!mounted) return;

      _recordingTimer?.cancel();
      setState(() {
        _isRecording = true;
        _recordingSeconds = 0;
      });
      _recordingTimer = Timer.periodic(const Duration(seconds: 1), (timer) {
        if (!mounted || !_isRecording) {
          timer.cancel();
          return;
        }
        final next = _recordingSeconds + 1;
        setState(() => _recordingSeconds = next);
        if (next >= _maxRecordingSeconds) {
          unawaited(_finishRecordingAndTranscribe());
        }
      });
    } catch (_) {
      _recordingTimer?.cancel();
      if (!mounted) return;
      setState(() => _isRecording = false);
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text('음성 녹음을 시작하지 못했습니다. 마이크 상태를 확인해 주세요.'),
        ),
      );
    }
  }

  Future<void> _cancelVoiceRecording() async {
    _recordingTimer?.cancel();
    await _voice.cancelRecording();
    if (!mounted) return;
    setState(() {
      _isRecording = false;
      _recordingSeconds = 0;
    });
  }

  Future<void> _finishRecordingAndTranscribe() async {
    if (!_isRecording) return;
    _recordingTimer?.cancel();
    setState(() {
      _isRecording = false;
      _isTranscribing = true;
    });

    try {
      final recorded = await _voice.stopRecording();
      if (recorded == null || recorded.bytes.isEmpty) {
        if (!mounted) return;
        setState(() => _isTranscribing = false);
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text('녹음된 음성이 너무 짧습니다. 마이크 버튼을 누르고 천천히 말씀해 주세요.'),
          ),
        );
        return;
      }

      final transcribedText = await widget.apiClient.transcribeVoice(
        audioBytes: recorded.bytes,
        filename: recorded.filename,
        language: 'ko',
      );
      if (!mounted) return;
      setState(() => _isTranscribing = false);
      await _sendQuery(transcribedText, fromVoice: true);
    } catch (e) {
      if (!mounted) return;
      setState(() => _isTranscribing = false);
      final rawMsg = e.toString().replaceFirst('Exception: ', '');
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text('음성 인식 오류: $rawMsg'),
        ),
      );
    }
  }

  void _scrollToBottom() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (_scrollController.hasClients) {
        _scrollController.animateTo(
          _scrollController.position.maxScrollExtent,
          duration: const Duration(milliseconds: 220),
          curve: Curves.easeOut,
        );
      }
    });
  }

  Future<void> _handlePhotoButtonTap() async {
    if (_isBusy || _isRecording || _isTranscribing) return;

    final source = await showModalBottomSheet<PhotoPickSource>(
      context: context,
      backgroundColor: FirstAidTokens.surfaceCard,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(20)),
      ),
      builder: (sheetContext) {
        return SafeArea(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(16, 14, 16, 16),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text(
                  '스냅샷 사진 첨부 (Visual Triage)',
                  style: TextStyle(
                    fontSize: 15,
                    fontWeight: FontWeight.w700,
                    color: FirstAidTokens.textPrimary,
                  ),
                ),
                const SizedBox(height: 4),
                const Text(
                  '사진은 서버 디스크에 저장되지 않고 분석 즉시 폐기되며, 참고용 관찰 소견으로 공식 응급처치 문서를 검색합니다.',
                  style: TextStyle(
                    fontSize: 11.5,
                    height: 1.4,
                    color: FirstAidTokens.textMuted,
                  ),
                ),
                const SizedBox(height: 12),
                ListTile(
                  key: const ValueKey('pick_photo_camera'),
                  contentPadding: const EdgeInsets.symmetric(horizontal: 8),
                  leading: Container(
                    padding: const EdgeInsets.all(9),
                    decoration: BoxDecoration(
                      color: FirstAidTokens.brandBlueSoft,
                      borderRadius: BorderRadius.circular(10),
                    ),
                    child: const Icon(
                      Icons.photo_camera_rounded,
                      color: FirstAidTokens.brandBlue,
                      size: 20,
                    ),
                  ),
                  title: const Text(
                    '카메라로 바로 촬영',
                    style: TextStyle(fontSize: 13.5, fontWeight: FontWeight.w600),
                  ),
                  subtitle: const Text(
                    '화상·상처·부종·두드러기 등 부위를 밝게 촬영하세요',
                    style: TextStyle(fontSize: 11.5),
                  ),
                  onTap: () => Navigator.of(sheetContext).pop(PhotoPickSource.camera),
                ),
                ListTile(
                  key: const ValueKey('pick_photo_gallery'),
                  contentPadding: const EdgeInsets.symmetric(horizontal: 8),
                  leading: Container(
                    padding: const EdgeInsets.all(9),
                    decoration: BoxDecoration(
                      color: FirstAidTokens.safeTealSoft,
                      borderRadius: BorderRadius.circular(10),
                    ),
                    child: const Icon(
                      Icons.photo_library_rounded,
                      color: FirstAidTokens.safeTeal,
                      size: 20,
                    ),
                  ),
                  title: const Text(
                    '갤러리에서 사진 선택',
                    style: TextStyle(fontSize: 13.5, fontWeight: FontWeight.w600),
                  ),
                  subtitle: const Text(
                    '이미 촬영해 둔 사진을 선택해 분석합니다',
                    style: TextStyle(fontSize: 11.5),
                  ),
                  onTap: () => Navigator.of(sheetContext).pop(PhotoPickSource.gallery),
                ),
              ],
            ),
          ),
        );
      },
    );

    if (source == null || !mounted) return;
    try {
      final picked = await _photoPicker.pickPhoto(source);
      if (picked == null || !mounted) return;
      setState(() => _pendingPhoto = picked);
    } catch (_) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text('사진을 불러오지 못했습니다. 카메라·사진 권한을 확인해 주세요.'),
        ),
      );
    }
  }

  void _handleSubmitInput() {
    if (_pendingPhoto != null) {
      final photo = _pendingPhoto!;
      final note = _inputController.text.trim();
      unawaited(_sendPhotoQuery(photo, note: note));
      return;
    }
    unawaited(_sendQuery(_inputController.text));
  }

  Future<void> _sendPhotoQuery(
    PickedPhotoData photo, {
    String note = '',
  }) async {
    if (_isBusy) return;

    await _stopSpeaking();
    _inputController.clear();
    final displayText = note.isNotEmpty
        ? note
        : '첨부한 사진을 관찰하고 공식 응급처치 방법을 알려주세요.';

    final turn = ChatTurn(
      userQuestion: displayText,
      imageBytes: photo.bytes,
      statusLabel: '사진 관찰 소견 분석 중 (서버 미저장)...',
      isStreaming: true,
    );

    final turnIndex = _turns.length;
    setState(() {
      _pendingPhoto = null;
      _turns.add(turn);
      _isBusy = true;
    });
    _scrollToBottom();

    try {
      final vision = await widget.apiClient.analyzeSnapshotPhoto(
        imageBytes: photo.bytes,
        filename: photo.filename,
        note: note,
      );
      if (!mounted) return;
      setState(() => turn.visionResult = vision);
      _scrollToBottom();

      // 응급처치와 무관한 일반 사진(풍경·음식·문서 등)은 즉시 도메인 외 안내
      if (!vision.isMedicalRelevant) {
        setState(() {
          turn.streamingAnswer =
              '### 응급처치 관련 사진이 확인되지 않았습니다\n'
              '${vision.visualSummary}\n\n'
              '화상, 출혈, 상처, 부종, 두드러기 등 응급처치가 필요한 부위의 사진을 다시 촬영하거나 '
              '텍스트·음성으로 상황을 알려주세요.';
          turn.isStreaming = false;
          turn.statusLabel = null;
          _isBusy = false;
        });
        _scrollToBottom();
        return;
      }

      setState(() => turn.statusLabel = '관찰 소견으로 공식 25종 근거 검색 중...');
      final mergedContext = Map<String, dynamic>.from(_observation.toPatientContext());
      mergedContext['visual_observation'] = vision.visualSummary;
      if (vision.observedSigns.isNotEmpty) {
        mergedContext['observed_visual_signs'] = vision.observedSigns.join(', ');
      }

      final ragQuery = vision.ragQuery.trim().isNotEmpty
          ? vision.ragQuery.trim()
          : '${vision.visualSummary} $displayText';

      final finalResp = await widget.apiClient.streamChat(
        query: ragQuery,
        sessionId: _sessionId,
        patientContext: mergedContext,
        onStatus: (label) {
          if (!mounted) return;
          setState(() => turn.statusLabel = label);
        },
        onTriage: (triage) {
          if (!mounted) return;
          setState(() => turn.triagePreview = triage);
          _scrollToBottom();
        },
        onToken: (delta) {
          if (!mounted) return;
          setState(() => turn.streamingAnswer += delta);
          _scrollToBottom();
        },
      );
      if (!mounted) return;
      setState(() {
        turn.finalResponse = finalResp;
        turn.streamingAnswer = finalResp.answer;
        turn.isStreaming = false;
        turn.statusLabel = null;
        _isBusy = false;
      });
      _scrollToBottom();

      if (_autoSpeak) {
        unawaited(_speakTurn(turnIndex, turn));
      }
    } catch (e) {
      if (!mounted) return;
      final rawMsg = e.toString().replaceFirst('Exception: ', '');
      setState(() {
        turn.isStreaming = false;
        turn.errorMessage =
            '사진 분석 중 오류가 발생했습니다: $rawMsg\n실제 응급상황이면 즉시 119에 신고하세요.';
        _isBusy = false;
      });
      _scrollToBottom();
    }
  }

  Future<void> _sendQuery(String rawText, {bool fromVoice = false}) async {
    final text = rawText.trim();
    if (text.isEmpty || _isBusy) return;

    await _stopSpeaking();
    _inputController.clear();
    final turn = ChatTurn(
      userQuestion: text,
      statusLabel: '119 위험 징후 확인 중...',
      isStreaming: true,
    );

    final turnIndex = _turns.length;
    setState(() {
      _turns.add(turn);
      _isBusy = true;
    });
    _scrollToBottom();

    try {
      final finalResp = await widget.apiClient.streamChat(
        query: text,
        sessionId: _sessionId,
        patientContext: _observation.toPatientContext(),
        onStatus: (label) {
          if (!mounted) return;
          setState(() => turn.statusLabel = label);
        },
        onTriage: (triage) {
          if (!mounted) return;
          setState(() => turn.triagePreview = triage);
          _scrollToBottom();
        },
        onToken: (delta) {
          if (!mounted) return;
          setState(() => turn.streamingAnswer += delta);
          _scrollToBottom();
        },
      );
      if (!mounted) return;
      setState(() {
        turn.finalResponse = finalResp;
        turn.streamingAnswer = finalResp.answer;
        turn.isStreaming = false;
        turn.statusLabel = null;
        _isBusy = false;
      });
      _scrollToBottom();

      // 음성 질문으로 시작했거나 자동 읽기 토글이 켜져 있으면 기기 내장 한국어 TTS로 즉시 읽어줍니다.
      if (fromVoice || _autoSpeak) {
        unawaited(_speakTurn(turnIndex, turn));
      }
    } catch (e) {
      if (!mounted) return;
      setState(() {
        turn.isStreaming = false;
        turn.errorMessage =
            '백엔드 서버(${widget.apiClient.baseUrl})와 통신하지 못했습니다. FastAPI 서버 실행 상태를 확인해 주세요.\n실제 응급상황이면 즉시 119에 신고하세요.';
        _isBusy = false;
      });
      _scrollToBottom();
    }
  }

  void _startWithObservation() {
    if (_selectedSigns.isEmpty && _selectedAge == '모름') {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text('눈앞의 증상을 하나 이상 선택하거나 아래 입력창에 바로 질문해 주세요.'),
        ),
      );
      return;
    }
    _sendQuery(_observation.buildInitialQuestion());
  }

  Future<void> _resetConversation() async {
    await _cancelVoiceRecording();
    await _stopSpeaking();
    final oldId = _sessionId;
    setState(() {
      _turns.clear();
      _pendingPhoto = null;
      _selectedAge = '모름';
      _selectedSigns.clear();
      _conditionsController.clear();
      _allergiesController.clear();
      _showOptionalHistory = false;
      _isBusy = false;
      _sessionId = 'flutter_${DateTime.now().millisecondsSinceEpoch}';
    });
    await widget.apiClient.resetSession(oldId);
  }

  @override
  Widget build(BuildContext context) {
    final bool isPreChat = _turns.isEmpty;

    return Column(
      children: [
        EmergencyHeaderBar(
          title: 'AI 응급처치 상담',
          subtitle: isPreChat
              ? '눈앞의 상태나 음성 버튼으로 바로 처치를 안내합니다'
              : '질병관리청 25종 공식 근거 · 음성 안내 지원',
          trailingExtra: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              Tooltip(
                message: _autoSpeak ? '음성 자동 읽기 켜짐 (눌러서 끄기)' : '음성 자동 읽기 꺼짐 (눌러서 켜기)',
                child: InkWell(
                  key: const ValueKey('tts_auto_toggle'),
                  borderRadius: BorderRadius.circular(18),
                  onTap: () {
                    final next = !_autoSpeak;
                    setState(() => _autoSpeak = next);
                    if (!next) {
                      unawaited(_stopSpeaking());
                    }
                    ScaffoldMessenger.of(context).showSnackBar(
                      SnackBar(
                        content: Text(
                          next
                              ? '응답 음성 자동 읽기가 켜졌습니다.'
                              : '응답 음성 자동 읽기가 꺼졌습니다. 카드별 듣기 버튼은 계속 사용할 수 있습니다.',
                        ),
                        duration: const Duration(seconds: 2),
                      ),
                    );
                  },
                  child: Container(
                    padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 6),
                    decoration: BoxDecoration(
                      color: _autoSpeak
                          ? FirstAidTokens.brandBlueSoft
                          : FirstAidTokens.surfaceSubtle,
                      borderRadius: BorderRadius.circular(18),
                      border: Border.all(
                        color: _autoSpeak
                            ? FirstAidTokens.brandBlue.withValues(alpha: 0.4)
                            : FirstAidTokens.borderDefault,
                      ),
                    ),
                    child: Icon(
                      _autoSpeak
                          ? Icons.volume_up_rounded
                          : Icons.volume_off_rounded,
                      size: 16,
                      color: _autoSpeak
                          ? FirstAidTokens.brandBlue
                          : FirstAidTokens.textMuted,
                    ),
                  ),
                ),
              ),
              if (!isPreChat) ...[
                const SizedBox(width: 4),
                IconButton(
                  tooltip: '새 상담 시작',
                  visualDensity: VisualDensity.compact,
                  padding: const EdgeInsets.all(6),
                  constraints: const BoxConstraints(),
                  onPressed: _isBusy ? null : _resetConversation,
                  icon: const Icon(
                    Icons.refresh_rounded,
                    size: 19,
                    color: FirstAidTokens.textSecondary,
                  ),
                ),
              ],
            ],
          ),
        ),
        Expanded(
          child: isPreChat ? _buildPreChatTriageView() : _buildActiveChatView(),
        ),
        MultimodalInputBar(
          controller: _inputController,
          hintText: isPreChat
              ? '사진·음성·텍스트로 바로 상황을 알려주세요...'
              : '증상이나 후속 상황을 입력/촬영/말하세요...',
          isBusy: _isBusy,
          isRecording: _isRecording,
          isTranscribing: _isTranscribing,
          recordingSeconds: _recordingSeconds,
          onMicTap: _handleMicTap,
          onCancelRecording: _cancelVoiceRecording,
          onCameraTap: _handlePhotoButtonTap,
          pendingPhotoBytes: _pendingPhoto?.bytes,
          onRemovePendingPhoto: () => setState(() => _pendingPhoto = null),
          onSubmit: _handleSubmitInput,
        ),
      ],
    );
  }

  /// Figma `01-A. AI 상담 시작 (눈앞 관찰 1초 체크)` 구현.
  Widget _buildPreChatTriageView() {
    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 14, 16, 16),
      children: [
        // 파란 안내 카드
        Container(
          padding: const EdgeInsets.all(14),
          decoration: BoxDecoration(
            color: FirstAidTokens.brandBlueSoft,
            borderRadius: BorderRadius.circular(FirstAidTokens.radiusLg),
            border: Border.all(color: FirstAidTokens.brandBlue.withValues(alpha: 0.35)),
          ),
          child: const Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Icon(Icons.visibility_outlined, size: 17, color: FirstAidTokens.brandBlue),
                  SizedBox(width: 6),
                  Text(
                    '지금 눈앞에 보이는 정보만 선택하세요',
                    style: TextStyle(
                      fontSize: 14,
                      fontWeight: FontWeight.w700,
                      color: FirstAidTokens.brandBlue,
                    ),
                  ),
                ],
              ),
              SizedBox(height: 6),
              Text(
                '모르는 항목은 건너뛰고 아래 입력창에 바로 질문하거나 음성 버튼을 눌러 말하셔도 됩니다.',
                style: TextStyle(
                  fontSize: 12,
                  height: 1.45,
                  color: FirstAidTokens.textPrimary,
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: 12),

        // 1. 눈으로 보이는 연령대
        Container(
          padding: const EdgeInsets.all(14),
          decoration: BoxDecoration(
            color: FirstAidTokens.surfaceCard,
            borderRadius: BorderRadius.circular(14),
            border: Border.all(color: FirstAidTokens.borderDefault),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const Text(
                '1. 눈으로 보이는 연령대 (선택)',
                style: TextStyle(
                  fontSize: 13,
                  fontWeight: FontWeight.w700,
                  color: FirstAidTokens.textPrimary,
                ),
              ),
              const SizedBox(height: 8),
              Wrap(
                spacing: 6,
                runSpacing: 6,
                children: _ageOptions.map((age) {
                  final active = _selectedAge == age;
                  return ChoiceChip(
                    label: Text(age),
                    selected: active,
                    showCheckmark: false,
                    onSelected: (_) => setState(() => _selectedAge = age),
                    labelStyle: TextStyle(
                      fontSize: 12,
                      fontWeight: active ? FontWeight.w700 : FontWeight.w500,
                      color: active
                          ? FirstAidTokens.textInverse
                          : FirstAidTokens.textSecondary,
                    ),
                    selectedColor: FirstAidTokens.brandBlue,
                    backgroundColor: FirstAidTokens.surfaceSubtle,
                    side: BorderSide.none,
                    shape: RoundedRectangleBorder(
                      borderRadius: BorderRadius.circular(10),
                    ),
                  );
                }).toList(),
              ),
            ],
          ),
        ),
        const SizedBox(height: 12),

        // 2. 지금 눈에 보이는 증상 (복수 선택)
        Container(
          padding: const EdgeInsets.all(14),
          decoration: BoxDecoration(
            color: FirstAidTokens.surfaceCard,
            borderRadius: BorderRadius.circular(14),
            border: Border.all(color: FirstAidTokens.borderDefault),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const Row(
                children: [
                  Expanded(
                    child: Text(
                      '2. 지금 눈에 보이는 증상 (복수 선택)',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(
                        fontSize: 13,
                        fontWeight: FontWeight.w700,
                        color: FirstAidTokens.textPrimary,
                      ),
                    ),
                  ),
                  SizedBox(width: 8),
                  Text(
                    '즉시 119 판정',
                    style: TextStyle(
                      fontSize: 10,
                      fontWeight: FontWeight.w700,
                      color: FirstAidTokens.emergencyRed,
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 10),
              GridView.builder(
                shrinkWrap: true,
                physics: const NeverScrollableScrollPhysics(),
                itemCount: _observableSigns.length,
                gridDelegate: const SliverGridDelegateWithFixedCrossAxisCount(
                  crossAxisCount: 2,
                  mainAxisSpacing: 8,
                  crossAxisSpacing: 8,
                  childAspectRatio: 2.45,
                ),
                itemBuilder: (context, index) {
                  final (label, sub) = _observableSigns[index];
                  final selected = _selectedSigns.contains(label);
                  return InkWell(
                    borderRadius: BorderRadius.circular(12),
                    onTap: () {
                      setState(() {
                        if (selected) {
                          _selectedSigns.remove(label);
                        } else {
                          _selectedSigns.add(label);
                        }
                      });
                    },
                    child: Container(
                      padding: const EdgeInsets.symmetric(horizontal: 11, vertical: 8),
                      decoration: BoxDecoration(
                        color: selected
                            ? FirstAidTokens.emergencyRedSoft
                            : FirstAidTokens.surfaceSubtle,
                        borderRadius: BorderRadius.circular(12),
                        border: Border.all(
                          color: selected
                              ? FirstAidTokens.emergencyRed
                              : FirstAidTokens.borderDefault,
                          width: selected ? 1.5 : 1,
                        ),
                      ),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        mainAxisAlignment: MainAxisAlignment.center,
                        children: [
                          Text(
                            label,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: TextStyle(
                              fontSize: 12,
                              fontWeight: FontWeight.w700,
                              color: selected
                                  ? FirstAidTokens.emergencyRed
                                  : FirstAidTokens.textPrimary,
                            ),
                          ),
                          const SizedBox(height: 2),
                          Text(
                            selected ? '선택됨 ✓' : sub,
                            style: TextStyle(
                              fontSize: 10,
                              fontWeight:
                                  selected ? FontWeight.w700 : FontWeight.w400,
                              color: selected
                                  ? FirstAidTokens.emergencyRed
                                  : FirstAidTokens.textMuted,
                            ),
                          ),
                        ],
                      ),
                    ),
                  );
                },
              ),
            ],
          ),
        ),
        const SizedBox(height: 12),

        // 3. 선택 아코디언: 아는 기저질환·알레르기 추가
        Container(
          decoration: BoxDecoration(
            color: FirstAidTokens.surfaceCard,
            borderRadius: BorderRadius.circular(12),
            border: Border.all(color: FirstAidTokens.borderDefault),
          ),
          child: Column(
            children: [
              InkWell(
                borderRadius: BorderRadius.circular(12),
                onTap: () =>
                    setState(() => _showOptionalHistory = !_showOptionalHistory),
                child: Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 11),
                  child: Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: [
                      const Row(
                        children: [
                          Icon(Icons.add_rounded, size: 16, color: FirstAidTokens.textMuted),
                          SizedBox(width: 6),
                          Text(
                            '아는 기저질환·알레르기 추가 (선택)',
                            style: TextStyle(
                              fontSize: 12,
                              fontWeight: FontWeight.w500,
                              color: FirstAidTokens.textSecondary,
                            ),
                          ),
                        ],
                      ),
                      Text(
                        _showOptionalHistory ? '접기 ▴' : '펼치기 ▾',
                        style: const TextStyle(
                          fontSize: 11,
                          color: FirstAidTokens.textMuted,
                        ),
                      ),
                    ],
                  ),
                ),
              ),
              if (_showOptionalHistory)
                Padding(
                  padding: const EdgeInsets.fromLTRB(12, 0, 12, 12),
                  child: Column(
                    children: [
                      TextField(
                        controller: _conditionsController,
                        style: const TextStyle(fontSize: 12),
                        decoration: InputDecoration(
                          labelText: '기저질환 (예: 천식, 당뇨, 뇌전증)',
                          labelStyle: const TextStyle(fontSize: 12),
                          isDense: true,
                          filled: true,
                          fillColor: FirstAidTokens.surfaceSubtle,
                          border: OutlineInputBorder(
                            borderRadius: BorderRadius.circular(10),
                            borderSide: BorderSide.none,
                          ),
                        ),
                      ),
                      const SizedBox(height: 8),
                      TextField(
                        controller: _allergiesController,
                        style: const TextStyle(fontSize: 12),
                        decoration: InputDecoration(
                          labelText: '알레르기 (예: 땅콩, 벌, 아스피린)',
                          labelStyle: const TextStyle(fontSize: 12),
                          isDense: true,
                          filled: true,
                          fillColor: FirstAidTokens.surfaceSubtle,
                          border: OutlineInputBorder(
                            borderRadius: BorderRadius.circular(10),
                            borderSide: BorderSide.none,
                          ),
                        ),
                      ),
                    ],
                  ),
                ),
            ],
          ),
        ),
        const SizedBox(height: 14),

        // 4. Primary Start CTA
        SizedBox(
          width: double.infinity,
          child: FilledButton.icon(
            onPressed: _isBusy ? null : _startWithObservation,
            style: FilledButton.styleFrom(
              backgroundColor: FirstAidTokens.brandBlue,
              foregroundColor: FirstAidTokens.textInverse,
              padding: const EdgeInsets.symmetric(vertical: 14),
              shape: RoundedRectangleBorder(
                borderRadius: BorderRadius.circular(14),
              ),
            ),
            icon: const Icon(Icons.arrow_forward_rounded, size: 18),
            iconAlignment: IconAlignment.end,
            label: const Text(
              '선택한 상황으로 AI 응급 상담 시작',
              style: TextStyle(fontSize: 13.5, fontWeight: FontWeight.w700),
            ),
          ),
        ),
      ],
    );
  }

  /// Figma `01-B. AI 응급 상담 (SSE + 0.02초 119 선표시)` 구현.
  Widget _buildActiveChatView() {
    return ListView.builder(
      controller: _scrollController,
      padding: const EdgeInsets.fromLTRB(16, 12, 16, 16),
      itemCount: _turns.length + 1,
      itemBuilder: (context, index) {
        if (index == 0) {
          return Padding(
            padding: const EdgeInsets.only(bottom: 12),
            child: Container(
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 7),
              decoration: BoxDecoration(
                color: FirstAidTokens.brandBlueSoft,
                borderRadius: BorderRadius.circular(10),
              ),
              child: Text(
                _observation.summaryLabel(),
                style: const TextStyle(
                  fontSize: 11,
                  fontWeight: FontWeight.w600,
                  color: FirstAidTokens.brandBlue,
                ),
              ),
            ),
          );
        }
        final turnIndex = index - 1;
        final turn = _turns[turnIndex];
        final isLast = index == _turns.length;
        return _buildTurnBlock(turn, turnIndex: turnIndex, isLast: isLast);
      },
    );
  }

  Widget _buildTurnBlock(
    ChatTurn turn, {
    required int turnIndex,
    required bool isLast,
  }) {
    final resp = turn.finalResponse;
    final show119Banner = turn.call119 || turn.emergencyLevel == 'critical_119';
    final isSpeakingThis = _speakingTurnIndex == turnIndex;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        // 사용자 말풍선 (우측 정렬)
        Align(
          alignment: Alignment.centerRight,
          child: Container(
            constraints: const BoxConstraints(maxWidth: 280),
            padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
            decoration: const BoxDecoration(
              color: FirstAidTokens.brandBlue,
              borderRadius: BorderRadius.only(
                topLeft: Radius.circular(16),
                topRight: Radius.circular(16),
                bottomLeft: Radius.circular(16),
                bottomRight: Radius.circular(4),
              ),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.end,
              children: [
                if (turn.imageBytes != null && turn.imageBytes!.isNotEmpty) ...[
                  ClipRRect(
                    borderRadius: BorderRadius.circular(10),
                    child: Image.memory(
                      turn.imageBytes!,
                      width: 190,
                      height: 140,
                      fit: BoxFit.cover,
                    ),
                  ),
                  const SizedBox(height: 8),
                ],
                Text(
                  turn.userQuestion,
                  style: const TextStyle(
                    fontSize: 13,
                    height: 1.4,
                    fontWeight: FontWeight.w500,
                    color: FirstAidTokens.textInverse,
                  ),
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 10),

        // AI 응답 카드
        Container(
          padding: const EdgeInsets.all(14),
          decoration: BoxDecoration(
            color: FirstAidTokens.surfaceCard,
            borderRadius: BorderRadius.circular(FirstAidTokens.radiusLg),
            border: Border.all(color: FirstAidTokens.borderDefault),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              // 0.02초 119 선표시 배지 + 기기 내장 한국어 음성 듣기/중지 버튼
              if (turn.triagePreview != null ||
                  resp != null ||
                  (!turn.isStreaming && turn.streamingAnswer.isNotEmpty))
                Padding(
                  padding: const EdgeInsets.only(bottom: 10),
                  child: Wrap(
                    spacing: 8,
                    runSpacing: 6,
                    crossAxisAlignment: WrapCrossAlignment.center,
                    children: [
                      if (turn.triagePreview != null || resp != null)
                        SeverityBadge(
                          emergencyLevel: turn.emergencyLevel,
                          call119: turn.call119,
                          needsClarification: resp?.needsClarification ??
                              turn.triagePreview?.needsClarification ??
                              false,
                          triageElapsedMs: turn.triagePreview?.elapsedMs,
                        ),
                      if (!turn.isStreaming && turn.streamingAnswer.isNotEmpty)
                        InkWell(
                          key: ValueKey('tts_turn_btn_$turnIndex'),
                          borderRadius: BorderRadius.circular(FirstAidTokens.radiusPill),
                          onTap: () => _speakTurn(turnIndex, turn),
                          child: Container(
                            padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
                            decoration: BoxDecoration(
                              color: isSpeakingThis
                                  ? FirstAidTokens.emergencyRedSoft
                                  : FirstAidTokens.brandBlueSoft,
                              borderRadius: BorderRadius.circular(FirstAidTokens.radiusPill),
                              border: Border.all(
                                color: isSpeakingThis
                                    ? FirstAidTokens.emergencyRedBorder
                                    : FirstAidTokens.brandBlue.withValues(alpha: 0.35),
                              ),
                            ),
                            child: Row(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                Icon(
                                  isSpeakingThis
                                      ? Icons.stop_rounded
                                      : Icons.volume_up_rounded,
                                  size: 14,
                                  color: isSpeakingThis
                                      ? FirstAidTokens.emergencyRed
                                      : FirstAidTokens.brandBlue,
                                ),
                                const SizedBox(width: 4),
                                Text(
                                  isSpeakingThis ? '음성 중지' : '음성 듣기',
                                  style: TextStyle(
                                    fontSize: 11,
                                    fontWeight: FontWeight.w700,
                                    color: isSpeakingThis
                                        ? FirstAidTokens.emergencyRed
                                        : FirstAidTokens.brandBlue,
                                  ),
                                ),
                              ],
                            ),
                          ),
                        ),
                    ],
                  ),
                ),

              // 스냅샷 사진 시각 관찰 소견 카드 (Visual Triage · 서버 미저장)
              if (turn.visionResult != null) ...[
                _buildVisionSummaryCard(turn.visionResult!),
                const SizedBox(height: 10),
              ],

              // 119 레드플래그 선표시 박스 (토큰 도착 전 20ms 내 즉시 노출!)
              if (show119Banner) ...[
                Container(
                  width: double.infinity,
                  padding: const EdgeInsets.all(12),
                  decoration: BoxDecoration(
                    color: FirstAidTokens.emergencyRedSoft,
                    borderRadius: BorderRadius.circular(12),
                    border: Border.all(color: FirstAidTokens.emergencyRedBorder),
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const Text(
                        '119 레드플래그 감지 · 최우선 신고 권고',
                        style: TextStyle(
                          fontSize: 12,
                          fontWeight: FontWeight.w700,
                          color: FirstAidTokens.emergencyRed,
                        ),
                      ),
                      if (turn.redFlags.isNotEmpty) ...[
                        const SizedBox(height: 4),
                        Text(
                          turn.redFlags.first,
                          style: const TextStyle(
                            fontSize: 12,
                            height: 1.4,
                            color: FirstAidTokens.textPrimary,
                          ),
                        ),
                      ],
                      const SizedBox(height: 10),
                      SizedBox(
                        width: double.infinity,
                        child: FilledButton.icon(
                          onPressed: () =>
                              launchPhoneCall(context, '119', label: '119 긴급 신고'),
                          style: FilledButton.styleFrom(
                            backgroundColor: FirstAidTokens.emergencyRed,
                            foregroundColor: FirstAidTokens.textInverse,
                            padding: const EdgeInsets.symmetric(vertical: 9),
                            shape: RoundedRectangleBorder(
                              borderRadius: BorderRadius.circular(10),
                            ),
                          ),
                          icon: const Icon(Icons.phone_in_talk_rounded, size: 16),
                          label: const Text(
                            '지금 바로 119 전화 연결',
                            style: TextStyle(fontSize: 12, fontWeight: FontWeight.w700),
                          ),
                        ),
                      ),
                    ],
                  ),
                ),
                const SizedBox(height: 10),
              ],

              // 진행 상태 (스트리밍 중 첫 토큰 대기)
              if (turn.isStreaming && turn.streamingAnswer.isEmpty)
                Row(
                  children: [
                    const SizedBox(
                      width: 14,
                      height: 14,
                      child: CircularProgressIndicator(strokeWidth: 2),
                    ),
                    const SizedBox(width: 8),
                    Text(
                      turn.statusLabel ?? '공식 응급처치 근거 검색 중...',
                      style: const TextStyle(
                        fontSize: 12,
                        color: FirstAidTokens.textMuted,
                      ),
                    ),
                  ],
                ),

              // 오류 메시지
              if (turn.errorMessage != null)
                Text(
                  turn.errorMessage!,
                  style: const TextStyle(
                    fontSize: 12.5,
                    height: 1.45,
                    color: FirstAidTokens.emergencyRed,
                  ),
                ),

              // 실시간 토큰 / 최종 답변 마크다운
              if (turn.streamingAnswer.isNotEmpty)
                CleanEmergencyMarkdown(text: turn.streamingAnswer),

              // 절대 금기사항 요약 박스
              if (resp != null &&
                  resp.contraindications.isNotEmpty &&
                  !resp.isRefused &&
                  !resp.needsClarification) ...[
                const SizedBox(height: 10),
                Container(
                  width: double.infinity,
                  padding: const EdgeInsets.all(10),
                  decoration: BoxDecoration(
                    color: FirstAidTokens.urgentAmberSoft,
                    borderRadius: BorderRadius.circular(10),
                    border: Border.all(color: FirstAidTokens.urgentAmberBorder),
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const Row(
                        children: [
                          Icon(
                            Icons.warning_amber_rounded,
                            size: 15,
                            color: FirstAidTokens.urgentAmber,
                          ),
                          SizedBox(width: 5),
                          Text(
                            '절대 주의 및 금기사항',
                            style: TextStyle(
                              fontSize: 11.5,
                              fontWeight: FontWeight.w700,
                              color: FirstAidTokens.urgentAmber,
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 4),
                      ...resp.contraindications.take(3).map(
                            (c) => Padding(
                              padding: const EdgeInsets.only(bottom: 2),
                              child: Text(
                                '• $c',
                                style: const TextStyle(
                                  fontSize: 11.5,
                                  height: 1.4,
                                  color: FirstAidTokens.textPrimary,
                                ),
                              ),
                            ),
                          ),
                    ],
                  ),
                ),
              ],

              // 공식 출처 펼치기 칩
              if (resp != null && resp.citations.isNotEmpty) ...[
                const SizedBox(height: 10),
                Theme(
                  data: Theme.of(context).copyWith(dividerColor: Colors.transparent),
                  child: Material(
                    color: FirstAidTokens.surfaceSubtle,
                    borderRadius: BorderRadius.circular(10),
                    clipBehavior: Clip.antiAlias,
                    child: ExpansionTile(
                      tilePadding: const EdgeInsets.symmetric(horizontal: 10),
                      childrenPadding: const EdgeInsets.fromLTRB(10, 0, 10, 10),
                      dense: true,
                      leading: const Icon(
                        Icons.menu_book_outlined,
                        size: 15,
                        color: FirstAidTokens.brandBlue,
                      ),
                      title: Text(
                        '[출처 ${resp.citations.length}건] ${resp.citations.first.docName}'
                        '${resp.latencyMs != null ? '  |  ${(resp.latencyMs! / 1000).toStringAsFixed(2)}s' : ''}',
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(
                          fontSize: 11,
                          fontWeight: FontWeight.w600,
                          color: FirstAidTokens.brandBlue,
                        ),
                      ),
                      children: resp.citations.map((c) {
                        return Padding(
                          padding: const EdgeInsets.only(top: 6),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                '${c.docName}${c.page != null ? ' (${c.page})' : ''}',
                                style: const TextStyle(
                                  fontSize: 11,
                                  fontWeight: FontWeight.w700,
                                  color: FirstAidTokens.textPrimary,
                                ),
                              ),
                              if (c.snippet != null)
                                Text(
                                  c.snippet!,
                                  maxLines: 3,
                                  overflow: TextOverflow.ellipsis,
                                  style: const TextStyle(
                                    fontSize: 10.5,
                                    color: FirstAidTokens.textSecondary,
                                  ),
                                ),
                            ],
                          ),
                        );
                      }).toList(),
                    ),
                  ),
                ),
              ],
            ],
          ),
        ),

        // 최신 턴 하단 멀티턴 빠른 후속 칩
        if (isLast && !turn.isStreaming) ...[
          const SizedBox(height: 8),
          Wrap(
            spacing: 6,
            runSpacing: 6,
            children: [
              ActionChip(
                label: const Text('의식을 잃었어요 (CPR 전환)'),
                labelStyle: const TextStyle(
                  fontSize: 11,
                  fontWeight: FontWeight.w600,
                  color: FirstAidTokens.emergencyRed,
                ),
                backgroundColor: FirstAidTokens.emergencyRedSoft,
                side: const BorderSide(color: FirstAidTokens.emergencyRedBorder),
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(FirstAidTokens.radiusPill),
                ),
                onPressed: () =>
                    _sendQuery('방금 환자가 의식을 잃고 숨을 안 쉬어요!'),
              ),
              ActionChip(
                label: const Text('주의·금기 더 보기'),
                labelStyle: const TextStyle(
                  fontSize: 11,
                  fontWeight: FontWeight.w600,
                  color: FirstAidTokens.textPrimary,
                ),
                backgroundColor: FirstAidTokens.surfaceCard,
                side: const BorderSide(color: FirstAidTokens.borderDefault),
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(FirstAidTokens.radiusPill),
                ),
                onPressed: () =>
                    _sendQuery('그 다음 주의할 점과 병원 가야 하는 기준이 뭐예요?'),
              ),
              ActionChip(
                label: const Text('주변 응급실 보기 →'),
                labelStyle: const TextStyle(
                  fontSize: 11,
                  fontWeight: FontWeight.w600,
                  color: FirstAidTokens.brandBlue,
                ),
                backgroundColor: FirstAidTokens.brandBlueSoft,
                side: BorderSide.none,
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(FirstAidTokens.radiusPill),
                ),
                onPressed: widget.onNavigateToFacilities,
              ),
            ],
          ),
        ],
        const SizedBox(height: 14),
      ],
    );
  }

  Widget _buildVisionSummaryCard(VisionAnalysisResult vision) {
    final bool isNonMedical = !vision.isMedicalRelevant;
    final bool isLowConfidence = vision.confidence == 'low';
    final Color bg = isNonMedical
        ? FirstAidTokens.surfaceSubtle
        : FirstAidTokens.brandBlueSoft;
    final Color border = isNonMedical
        ? FirstAidTokens.borderDefault
        : FirstAidTokens.brandBlue.withValues(alpha: 0.35);
    final Color accent = isNonMedical
        ? FirstAidTokens.textSecondary
        : FirstAidTokens.brandBlue;

    return Container(
      key: const ValueKey('vision_observation_card'),
      width: double.infinity,
      padding: const EdgeInsets.all(11),
      decoration: BoxDecoration(
        color: bg,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(Icons.photo_camera_outlined, size: 15, color: accent),
              const SizedBox(width: 5),
              Expanded(
                child: Text(
                  isNonMedical
                      ? '사진 관찰 결과 · 응급처치 대상 아님'
                      : '사진 시각 관찰 (참고용 · 서버 미저장)',
                  style: TextStyle(
                    fontSize: 11.5,
                    fontWeight: FontWeight.w700,
                    color: accent,
                  ),
                ),
              ),
              if (vision.elapsedMs != null)
                Text(
                  '${(vision.elapsedMs! / 1000).toStringAsFixed(1)}s',
                  style: const TextStyle(
                    fontSize: 10.5,
                    color: FirstAidTokens.textMuted,
                  ),
                ),
            ],
          ),
          const SizedBox(height: 5),
          Text(
            vision.visualSummary,
            style: const TextStyle(
              fontSize: 12,
              height: 1.45,
              color: FirstAidTokens.textPrimary,
            ),
          ),
          if (vision.observedSigns.isNotEmpty) ...[
            const SizedBox(height: 6),
            Wrap(
              spacing: 5,
              runSpacing: 5,
              children: vision.observedSigns
                  .map(
                    (sign) => Container(
                      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                      decoration: BoxDecoration(
                        color: FirstAidTokens.surfaceCard,
                        borderRadius: BorderRadius.circular(FirstAidTokens.radiusPill),
                        border: Border.all(color: border),
                      ),
                      child: Text(
                        sign,
                        style: TextStyle(
                          fontSize: 10.5,
                          fontWeight: FontWeight.w600,
                          color: accent,
                        ),
                      ),
                    ),
                  )
                  .toList(),
            ),
          ],
          if (isLowConfidence && !isNonMedical) ...[
            const SizedBox(height: 6),
            const Text(
              '※ 사진이 다소 흐리거나 어둡습니다. 밝은 곳에서 가까이 재촬영하거나 통증·원인을 함께 알려주세요.',
              style: TextStyle(
                fontSize: 11,
                fontWeight: FontWeight.w600,
                color: FirstAidTokens.urgentAmber,
              ),
            ),
          ],
          const SizedBox(height: 5),
          Text(
            vision.cautionNote,
            style: const TextStyle(
              fontSize: 10.5,
              color: FirstAidTokens.textMuted,
            ),
          ),
        ],
      ),
    );
  }
}
