import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../models/models.dart';
import '../services/api_client.dart';
import '../services/history_store.dart';
import '../services/photo_service.dart';
import '../services/voice_service.dart';
import '../theme/first_aid_tokens.dart';
import '../widgets/action_step_card.dart';
import '../widgets/common_widgets.dart';

/// Tab 1: `01-A` 상담 시작(눈앞 관찰 1초 체크) + `01-B` AI 응급 상담(SSE + 0.02초 119 선표시 + 음성 STT/TTS + 사진 Visual Triage).
class ChatScreen extends StatefulWidget {
  const ChatScreen({
    super.key,
    required this.apiClient,
    required this.onNavigateToFacilities,
    this.voiceController,
    this.photoPickerController,
    this.historyStore,
  });

  final FirstAidApiClient apiClient;
  final VoidCallback onNavigateToFacilities;
  final VoiceController? voiceController;
  final PhotoPickerController? photoPickerController;
  final ChatHistoryStore? historyStore;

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
  final Set<int> _reported119Episodes = <int>{};
  final List<ChatTurn> _turns = <ChatTurn>[];

  late final VoiceController _voice;
  late final bool _ownsVoiceController;
  late final PhotoPickerController _photoPicker;
  late final ChatHistoryStore _historyStore;
  List<SavedChatSession> _savedSessions = <SavedChatSession>[];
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
    _historyStore = widget.historyStore ?? DeviceChatHistoryStore();
    unawaited(_loadSavedSessions());
  }

  Future<void> _loadSavedSessions() async {
    final sessions = await _historyStore.loadSessions();
    if (!mounted) return;
    setState(() => _savedSessions = sessions);
  }

  Future<void> _persistCurrentSession() async {
    final savedTurns = _turns
        .map(SavedChatTurn.fromChatTurn)
        .whereType<SavedChatTurn>()
        .toList();
    if (savedTurns.isEmpty) return;

    final any119 = savedTurns.any((t) => t.call119 || t.emergencyLevel == 'critical_119');
    final anyUrgent = savedTurns.any((t) => t.emergencyLevel == 'urgent');
    final level = any119 ? 'critical_119' : (anyUrgent ? 'urgent' : 'standard');
    final firstQ = savedTurns.first.userQuestion.trim();

    final session = SavedChatSession(
      sessionId: _sessionId,
      title: firstQ.isNotEmpty ? firstQ : '응급 상담',
      updatedAt: DateTime.now(),
      emergencyLevel: level,
      call119: any119,
      turns: savedTurns,
    );
    await _historyStore.saveSession(session);
    await _loadSavedSessions();
  }

  Future<void> _restoreSavedSession(SavedChatSession session) async {
    await _cancelVoiceRecording();
    await _stopSpeaking();
    if (!mounted) return;
    setState(() {
      _sessionId = session.sessionId;
      _turns
        ..clear()
        ..addAll(session.turns.map((t) => t.toChatTurn()));
      _pendingPhoto = null;
      _reported119Episodes.clear();
      _isBusy = false;
    });
    _scrollToBottom();
  }

  /// 해당 턴이 속한 '119 응급 에피소드'의 시작 턴 인덱스를 계산합니다 (ADR-40).
  /// - 같은 응급 상황(또는 후속 확인)이 이어지면 같은 시작 인덱스를 반환합니다.
  /// - 완전히 다른 독립 주제에서 새 레드플래그(119)가 선언되면 새로운 시작 인덱스를 반환해
  ///   대형 119 전화 연결 버튼과 119 TTS 안내가 다시 활성화되도록 합니다.
  int _episodeStartForTurn(int turnIndex) {
    int currentEpisodeStart = -1;
    Set<String> episodeSits = <String>{};

    for (int i = 0; i <= turnIndex && i < _turns.length; i++) {
      final t = _turns[i];
      final bool is119 = t.call119 || t.emergencyLevel == 'critical_119';
      final Set<String> curSits = t.detectedSituations
          .map((s) => s.trim().toLowerCase())
          .where((s) => s.isNotEmpty && s != 'panic_rescue')
          .toSet();

      if (!is119) {
        if (curSits.isNotEmpty &&
            episodeSits.isNotEmpty &&
            curSits.intersection(episodeSits).isEmpty) {
          currentEpisodeStart = -1;
          episodeSits = <String>{};
        }
        continue;
      }

      final bool isNewDisjoint119 = currentEpisodeStart == -1 ||
          (curSits.isNotEmpty &&
              episodeSits.isNotEmpty &&
              curSits.intersection(episodeSits).isEmpty);

      if (isNewDisjoint119) {
        currentEpisodeStart = i;
        episodeSits = Set<String>.from(curSits);
      } else {
        episodeSits.addAll(curSits);
      }
    }
    return currentEpisodeStart;
  }

  void _mark119ReportedForTurn(int turnIndex) {
    final ep = _episodeStartForTurn(turnIndex);
    if (ep >= 0 && !_reported119Episodes.contains(ep) && mounted) {
      setState(() => _reported119Episodes.add(ep));
    }
  }

  void _markLatest119EpisodeReported() {
    if (_turns.isEmpty) return;
    final ep = _episodeStartForTurn(_turns.length - 1);
    if (ep >= 0 && !_reported119Episodes.contains(ep) && mounted) {
      setState(() => _reported119Episodes.add(ep));
    }
  }

  String _formatSavedTime(DateTime dt) {
    final now = DateTime.now();
    final hh = dt.hour.toString().padLeft(2, '0');
    final mm = dt.minute.toString().padLeft(2, '0');
    final isToday = now.year == dt.year && now.month == dt.month && now.day == dt.day;
    if (isToday) return '오늘 $hh:$mm';
    return '${dt.month}/${dt.day} $hh:$mm';
  }

  Future<void> _openHistorySheet() async {
    await _loadSavedSessions();
    if (!mounted) return;

    await showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      backgroundColor: FirstAidTokens.surfaceCard,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(24)),
      ),
      builder: (sheetCtx) {
        return StatefulBuilder(
          builder: (sheetCtx, setSheetState) {
            return DraggableScrollableSheet(
              initialChildSize: 0.72,
              maxChildSize: 0.92,
              minChildSize: 0.45,
              expand: false,
              builder: (context, scrollCtrl) {
                return Column(
                  children: [
                    const SizedBox(height: 12),
                    Container(
                      width: 36,
                      height: 4,
                      decoration: BoxDecoration(
                        color: FirstAidTokens.borderDefault,
                        borderRadius: BorderRadius.circular(99),
                      ),
                    ),
                    Padding(
                      padding: const EdgeInsets.fromLTRB(20, 14, 14, 10),
                      child: Row(
                        children: [
                          const Expanded(
                            child: Text(
                              '최근 상담 기록',
                              style: TextStyle(
                                fontSize: 22,
                                fontWeight: FontWeight.w700,
                                color: FirstAidTokens.textPrimary,
                                letterSpacing: -0.4,
                              ),
                            ),
                          ),
                          if (_savedSessions.isNotEmpty)
                            TextButton(
                              key: const ValueKey('history_clear_all_button'),
                              onPressed: () async {
                                await _historyStore.clearAll();
                                await _loadSavedSessions();
                                setSheetState(() {});
                              },
                              child: const Text(
                                '전체 삭제',
                                style: TextStyle(
                                  fontSize: 15.5,
                                  fontWeight: FontWeight.w600,
                                  color: FirstAidTokens.textMuted,
                                ),
                              ),
                            ),
                        ],
                      ),
                    ),
                    Expanded(
                      child: _savedSessions.isEmpty
                          ? const Center(
                              child: Text(
                                '저장된 상담 기록이 없어요',
                                style: TextStyle(
                                  fontSize: 17.5,
                                  color: FirstAidTokens.textMuted,
                                ),
                              ),
                            )
                          : ListView.separated(
                              controller: scrollCtrl,
                              padding: const EdgeInsets.fromLTRB(20, 6, 20, 24),
                              itemCount: _savedSessions.length,
                              separatorBuilder: (_, _) => const SizedBox(height: 10),
                              itemBuilder: (context, idx) {
                                final item = _savedSessions[idx];
                                return Material(
                                  key: ValueKey('history_session_$idx'),
                                  color: FirstAidTokens.surfaceSubtle,
                                  borderRadius: BorderRadius.circular(18),
                                  clipBehavior: Clip.antiAlias,
                                  child: InkWell(
                                    onTap: () {
                                      Navigator.of(sheetCtx).pop();
                                      unawaited(_restoreSavedSession(item));
                                    },
                                    child: Padding(
                                      padding: const EdgeInsets.all(16),
                                      child: Column(
                                        crossAxisAlignment: CrossAxisAlignment.start,
                                        children: [
                                          Row(
                                            children: [
                                              SeverityBadge(
                                                emergencyLevel: item.emergencyLevel,
                                                call119: item.call119,
                                              ),
                                              const Spacer(),
                                              Text(
                                                _formatSavedTime(item.updatedAt),
                                                style: const TextStyle(
                                                  fontSize: 14,
                                                  color: FirstAidTokens.textMuted,
                                                ),
                                              ),
                                              const SizedBox(width: 4),
                                              InkWell(
                                                key: ValueKey('history_delete_$idx'),
                                                borderRadius: BorderRadius.circular(99),
                                                onTap: () async {
                                                  await _historyStore.deleteSession(
                                                    item.sessionId,
                                                  );
                                                  await _loadSavedSessions();
                                                  setSheetState(() {});
                                                },
                                                child: const Padding(
                                                  padding: EdgeInsets.all(4),
                                                  child: Icon(
                                                    Icons.close_rounded,
                                                    size: 20,
                                                    color: FirstAidTokens.textMuted,
                                                  ),
                                                ),
                                              ),
                                            ],
                                          ),
                                          const SizedBox(height: 10),
                                          Text(
                                            item.title,
                                            maxLines: 2,
                                            overflow: TextOverflow.ellipsis,
                                            style: const TextStyle(
                                              fontSize: 18,
                                              height: 1.38,
                                              fontWeight: FontWeight.w700,
                                              color: FirstAidTokens.textPrimary,
                                            ),
                                          ),
                                          const SizedBox(height: 4),
                                          Text(
                                            '대화 ${item.turns.length}건 · 기기 내 저장',
                                            style: const TextStyle(
                                              fontSize: 14,
                                              color: FirstAidTokens.textSecondary,
                                            ),
                                          ),
                                        ],
                                      ),
                                    ),
                                  ),
                                );
                              },
                            ),
                    ),
                  ],
                );
              },
            );
          },
        );
      },
    );
  }

  static const List<String> _ageOptions = ['모름', '성인', '소아 1세+', '영아'];

  static const List<(String, String)> _observableSigns = [
    ('의식 없음', '의식·반응 없음'),
    ('숨 안 쉼', '숨을 안 쉬어요'),
    ('목에 걸림', '목에 뭐가 걸림'),
    ('심한 출혈', '피가 멈추지 않음'),
    ('호흡곤란', '호흡곤란 · 목 부종'),
    ('화상·외상', '화상 · 골절 · 외상'),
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
    final isEmergencyTurn =
        turn.call119 || turn.emergencyLevel == 'critical_119';
    final episodeStart = _episodeStartForTurn(turnIndex);
    final isFirstInEpisode = episodeStart == turnIndex;
    final isEpisodeReported =
        episodeStart >= 0 && _reported119Episodes.contains(episodeStart);
    final shouldLeadWith119 =
        isEmergencyTurn && !isEpisodeReported && isFirstInEpisode;
    final skipRepeated119Lead = isEmergencyTurn && !shouldLeadWith119;

    final spokenText = sanitizeForKoreanSpeech(
      turn.streamingAnswer,
      call119: shouldLeadWith119,
      skipRepeated119Lead: skipRepeated119Lead,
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

  Future<void> _speakSingleStep(int turnIndex, String stepText) async {
    final cleaned = stepText.trim();
    if (cleaned.isEmpty) return;
    await _stopSpeaking();
    setState(() => _speakingTurnIndex = turnIndex);
    try {
      await _voice.speak(
        cleaned,
        onComplete: () {
          if (mounted && _speakingTurnIndex == turnIndex) {
            setState(() => _speakingTurnIndex = null);
          }
        },
      );
    } catch (_) {
      if (mounted) {
        setState(() => _speakingTurnIndex = null);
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
      final isNoiseHint = rawMsg.contains('시끄러워') || rawMsg.contains('들리지');
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(isNoiseHint ? rawMsg : '음성 인식 오류: $rawMsg'),
          duration: Duration(seconds: isNoiseHint ? 4 : 3),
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
        borderRadius: BorderRadius.vertical(top: Radius.circular(24)),
      ),
      builder: (sheetContext) {
        return SafeArea(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(20, 12, 20, 20),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Center(
                  child: Container(
                    width: 36,
                    height: 4,
                    margin: const EdgeInsets.only(bottom: 16),
                    decoration: BoxDecoration(
                      color: FirstAidTokens.borderDefault,
                      borderRadius: BorderRadius.circular(99),
                    ),
                  ),
                ),
                const Text(
                  '사진 첨부',
                  style: TextStyle(
                    fontSize: 22,
                    fontWeight: FontWeight.w700,
                    color: FirstAidTokens.textPrimary,
                    letterSpacing: -0.4,
                  ),
                ),
                const SizedBox(height: 14),
                Material(
                  color: FirstAidTokens.surfaceSubtle,
                  borderRadius: BorderRadius.circular(18),
                  clipBehavior: Clip.antiAlias,
                  child: ListTile(
                    key: const ValueKey('pick_photo_camera'),
                    contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
                    leading: Container(
                      padding: const EdgeInsets.all(11),
                      decoration: BoxDecoration(
                        color: FirstAidTokens.brandBlueSoft,
                        borderRadius: BorderRadius.circular(14),
                      ),
                      child: const Icon(
                        Icons.photo_camera_rounded,
                        color: FirstAidTokens.brandBlue,
                        size: 26,
                      ),
                    ),
                    title: const Text(
                      '카메라 촬영',
                      style: TextStyle(
                        fontSize: 19,
                        fontWeight: FontWeight.w700,
                        color: FirstAidTokens.textPrimary,
                      ),
                    ),
                    onTap: () => Navigator.of(sheetContext).pop(PhotoPickSource.camera),
                  ),
                ),
                const SizedBox(height: 10),
                Material(
                  color: FirstAidTokens.surfaceSubtle,
                  borderRadius: BorderRadius.circular(18),
                  clipBehavior: Clip.antiAlias,
                  child: ListTile(
                    key: const ValueKey('pick_photo_gallery'),
                    contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
                    leading: Container(
                      padding: const EdgeInsets.all(11),
                      decoration: BoxDecoration(
                        color: FirstAidTokens.safeTealSoft,
                        borderRadius: BorderRadius.circular(14),
                      ),
                      child: const Icon(
                        Icons.photo_library_rounded,
                        color: FirstAidTokens.safeTeal,
                        size: 26,
                      ),
                    ),
                    title: const Text(
                      '앨범에서 선택',
                      style: TextStyle(
                        fontSize: 19,
                        fontWeight: FontWeight.w700,
                        color: FirstAidTokens.textPrimary,
                      ),
                    ),
                    onTap: () => Navigator.of(sheetContext).pop(PhotoPickSource.gallery),
                  ),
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
      statusLabel: '사진을 살펴보고 있어요...',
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

      setState(() => turn.statusLabel = '맞춤 응급처치 방법을 찾고 있어요...');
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
      unawaited(_persistCurrentSession());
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
      statusLabel: '위험 징후를 먼저 확인하고 있어요...',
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
      unawaited(_persistCurrentSession());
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
      _reported119Episodes.clear();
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
          title: '응급 처치',
          onCall119Tap: _markLatest119EpisodeReported,
          trailingExtra: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              Tooltip(
                message: '상담 기록',
                child: InkWell(
                  key: const ValueKey('chat_history_button'),
                  borderRadius: BorderRadius.circular(FirstAidTokens.radiusPill),
                  onTap: _isBusy ? null : _openHistorySheet,
                  child: Container(
                    width: 36,
                    height: 36,
                    alignment: Alignment.center,
                    decoration: const BoxDecoration(
                      color: FirstAidTokens.surfaceSubtle,
                      shape: BoxShape.circle,
                    ),
                    child: const Icon(
                      Icons.history_rounded,
                      size: 19,
                      color: FirstAidTokens.textSecondary,
                    ),
                  ),
                ),
              ),
              const SizedBox(width: 6),
              Tooltip(
                message: _autoSpeak ? '음성 자동 읽기 켜짐' : '음성 자동 읽기 꺼짐',
                child: InkWell(
                  key: const ValueKey('tts_auto_toggle'),
                  borderRadius: BorderRadius.circular(FirstAidTokens.radiusPill),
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
                              ? '응답을 자동으로 읽어드려요.'
                              : '자동 읽기를 껐어요. 카드의 듣기 버튼으로 언제든 들을 수 있어요.',
                        ),
                        duration: const Duration(seconds: 2),
                      ),
                    );
                  },
                  child: Container(
                    width: 36,
                    height: 36,
                    alignment: Alignment.center,
                    decoration: BoxDecoration(
                      color: _autoSpeak
                          ? FirstAidTokens.brandBlueSoft
                          : FirstAidTokens.surfaceSubtle,
                      shape: BoxShape.circle,
                    ),
                    child: Icon(
                      _autoSpeak
                          ? Icons.volume_up_rounded
                          : Icons.volume_off_rounded,
                      size: 18,
                      color: _autoSpeak
                          ? FirstAidTokens.brandBlue
                          : FirstAidTokens.textSecondary,
                    ),
                  ),
                ),
              ),
              if (!isPreChat) ...[
                const SizedBox(width: 6),
                Tooltip(
                  message: '새 상담 시작',
                  child: InkWell(
                    borderRadius: BorderRadius.circular(FirstAidTokens.radiusPill),
                    onTap: _isBusy ? null : _resetConversation,
                    child: Container(
                      width: 36,
                      height: 36,
                      alignment: Alignment.center,
                      decoration: const BoxDecoration(
                        color: FirstAidTokens.surfaceSubtle,
                        shape: BoxShape.circle,
                      ),
                      child: const Icon(
                        Icons.refresh_rounded,
                        size: 19,
                        color: FirstAidTokens.textSecondary,
                      ),
                    ),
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
          hintText: isPreChat ? '증상을 입력·말하기' : '후속 증상 입력·말하기',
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

  /// Design A v2 (1.5배+ 초대형 타이포 · 초간결 UI): 부제·설명 제거, 큰 증상 버튼 + 접이식 옵션.
  Widget _buildPreChatTriageView() {
    final int selectedCount = _selectedSigns.length;

    return ListView(
      padding: const EdgeInsets.fromLTRB(20, 26, 20, 24),
      children: [
        // 1. 초대형 헤드라인 1줄 (불필요 설명 문구 제거)
        const Text(
          '어떤 상황인가요?',
          style: TextStyle(
            fontSize: 30,
            fontWeight: FontWeight.w700,
            color: FirstAidTokens.textPrimary,
            letterSpacing: -0.8,
            height: 1.2,
          ),
        ),
        const SizedBox(height: 22),

        // 2. 초대형 증상 2열 버튼 (서브텍스트 제거 -> 20px Bold 핵심어만!)
        GridView.builder(
          shrinkWrap: true,
          physics: const NeverScrollableScrollPhysics(),
          itemCount: _observableSigns.length,
          gridDelegate: const SliverGridDelegateWithFixedCrossAxisCount(
            crossAxisCount: 2,
            mainAxisSpacing: 12,
            crossAxisSpacing: 12,
            childAspectRatio: 1.85,
          ),
          itemBuilder: (context, index) {
            final (shortLabel, fullSign) = _observableSigns[index];
            final selected = _selectedSigns.contains(fullSign);
            return Material(
              color: selected
                  ? FirstAidTokens.emergencyRedSoft
                  : FirstAidTokens.surfaceCard,
              borderRadius: BorderRadius.circular(20),
              clipBehavior: Clip.antiAlias,
              child: InkWell(
                onTap: () {
                  setState(() {
                    if (selected) {
                      _selectedSigns.remove(fullSign);
                    } else {
                      _selectedSigns.add(fullSign);
                    }
                  });
                },
                child: Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
                  child: Row(
                    children: [
                      Expanded(
                        child: Text(
                          shortLabel,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            fontSize: 20,
                            fontWeight: FontWeight.w700,
                            color: selected
                                ? FirstAidTokens.emergencyRed
                                : FirstAidTokens.textPrimary,
                            letterSpacing: -0.4,
                          ),
                        ),
                      ),
                      if (selected)
                        const Icon(
                          Icons.check_circle_rounded,
                          size: 24,
                          color: FirstAidTokens.emergencyRed,
                        ),
                    ],
                  ),
                ),
              ),
            );
          },
        ),
        const SizedBox(height: 20),

        // 3. 연령·기저질환은 1개 접이식 행으로 통합해 초기 화면 글자 최소화
        Material(
          color: FirstAidTokens.surfaceCard,
          borderRadius: BorderRadius.circular(20),
          clipBehavior: Clip.antiAlias,
          child: Column(
            children: [
              InkWell(
                onTap: () =>
                    setState(() => _showOptionalHistory = !_showOptionalHistory),
                child: Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 16),
                  child: Row(
                    children: [
                      const Icon(
                        Icons.add_circle_outline_rounded,
                        size: 22,
                        color: FirstAidTokens.textMuted,
                      ),
                      const SizedBox(width: 10),
                      Expanded(
                        child: Text(
                          _selectedAge != '모름'
                              ? '연령: $_selectedAge · 병력 추가'
                              : '연령·병력 추가 (선택)',
                          style: const TextStyle(
                            fontSize: 17.5,
                            fontWeight: FontWeight.w600,
                            color: FirstAidTokens.textSecondary,
                          ),
                        ),
                      ),
                      Icon(
                        _showOptionalHistory
                            ? Icons.keyboard_arrow_up_rounded
                            : Icons.keyboard_arrow_down_rounded,
                        size: 24,
                        color: FirstAidTokens.textMuted,
                      ),
                    ],
                  ),
                ),
              ),
              if (_showOptionalHistory)
                Padding(
                  padding: const EdgeInsets.fromLTRB(18, 0, 18, 18),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Wrap(
                        spacing: 8,
                        runSpacing: 8,
                        children: _ageOptions.map((age) {
                          final active = _selectedAge == age;
                          return InkWell(
                            borderRadius: BorderRadius.circular(FirstAidTokens.radiusPill),
                            onTap: () => setState(() => _selectedAge = age),
                            child: Container(
                              padding: const EdgeInsets.symmetric(
                                horizontal: 16,
                                vertical: 10,
                              ),
                              decoration: BoxDecoration(
                                color: active
                                    ? FirstAidTokens.textPrimary
                                    : FirstAidTokens.surfaceSubtle,
                                borderRadius: BorderRadius.circular(
                                  FirstAidTokens.radiusPill,
                                ),
                              ),
                              child: Text(
                                age,
                                style: TextStyle(
                                  fontSize: 16.5,
                                  fontWeight: active ? FontWeight.w700 : FontWeight.w500,
                                  color: active
                                      ? FirstAidTokens.textInverse
                                      : FirstAidTokens.textSecondary,
                                ),
                              ),
                            ),
                          );
                        }).toList(),
                      ),
                      const SizedBox(height: 12),
                      TextField(
                        controller: _conditionsController,
                        style: const TextStyle(fontSize: 17),
                        decoration: InputDecoration(
                          hintText: '기저질환 (예: 천식, 당뇨)',
                          hintStyle: const TextStyle(
                            fontSize: 16,
                            color: FirstAidTokens.textMuted,
                          ),
                          filled: true,
                          fillColor: FirstAidTokens.surfaceSubtle,
                          contentPadding: const EdgeInsets.symmetric(
                            horizontal: 16,
                            vertical: 14,
                          ),
                          border: OutlineInputBorder(
                            borderRadius: BorderRadius.circular(14),
                            borderSide: BorderSide.none,
                          ),
                        ),
                      ),
                      const SizedBox(height: 10),
                      TextField(
                        controller: _allergiesController,
                        style: const TextStyle(fontSize: 17),
                        decoration: InputDecoration(
                          hintText: '알레르기 (예: 땅콩, 벌)',
                          hintStyle: const TextStyle(
                            fontSize: 16,
                            color: FirstAidTokens.textMuted,
                          ),
                          filled: true,
                          fillColor: FirstAidTokens.surfaceSubtle,
                          contentPadding: const EdgeInsets.symmetric(
                            horizontal: 16,
                            vertical: 14,
                          ),
                          border: OutlineInputBorder(
                            borderRadius: BorderRadius.circular(14),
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
        const SizedBox(height: 22),

        // 4. 초대형 Primary CTA
        SizedBox(
          width: double.infinity,
          height: 60,
          child: FilledButton(
            key: const ValueKey('start_triage_cta'),
            onPressed: _isBusy ? null : _startWithObservation,
            style: FilledButton.styleFrom(
              backgroundColor: FirstAidTokens.brandBlue,
              foregroundColor: FirstAidTokens.textInverse,
              elevation: 0,
              shape: RoundedRectangleBorder(
                borderRadius: BorderRadius.circular(18),
              ),
            ),
            child: Text(
              selectedCount > 0 ? '증상 $selectedCount개 안내 시작' : '안내 시작',
              style: const TextStyle(
                fontSize: 20,
                fontWeight: FontWeight.w700,
                letterSpacing: -0.3,
              ),
            ),
          ),
        ),
      ],
    );
  }

  /// Design A v2 + Function C: 초대형 가독성 + 초간결 단계별 액션 카드 상담.
  Widget _buildActiveChatView() {
    return ListView.builder(
      controller: _scrollController,
      padding: const EdgeInsets.fromLTRB(16, 14, 16, 20),
      itemCount: _turns.length,
      itemBuilder: (context, index) {
        final turn = _turns[index];
        final isLast = index == _turns.length - 1;
        return _buildTurnBlock(turn, turnIndex: index, isLast: isLast);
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
    // 되묻기(clarify) 응답은 번호 매긴 확인 질문이므로 단계별 액션 카드로 변환하지 않고 일반 안내 문장으로 표시(ADR-41)
    final bool canUseActionCard = !turn.isStreaming &&
        turn.streamingAnswer.isNotEmpty &&
        !(resp?.needsClarification ?? false);
    final ParsedFirstAidGuide? parsedGuide = canUseActionCard
        ? ParsedFirstAidGuide.parse(
            turn.streamingAnswer,
            extraContraindications: (resp != null &&
                    !resp.isRefused &&
                    !resp.needsClarification)
                ? resp.contraindications
                : const [],
          )
        : null;
    final bool renderActionCard =
        parsedGuide != null && parsedGuide.hasActionSteps;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        // 사용자 말풍선 (우측 정렬 · 큰 글씨)
        Align(
          alignment: Alignment.centerRight,
          child: Container(
            constraints: const BoxConstraints(maxWidth: 310),
            padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 14),
            decoration: const BoxDecoration(
              color: FirstAidTokens.brandBlue,
              borderRadius: BorderRadius.only(
                topLeft: Radius.circular(22),
                topRight: Radius.circular(22),
                bottomLeft: Radius.circular(22),
                bottomRight: Radius.circular(6),
              ),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.end,
              children: [
                if (turn.imageBytes != null && turn.imageBytes!.isNotEmpty) ...[
                  ClipRRect(
                    borderRadius: BorderRadius.circular(14),
                    child: Image.memory(
                      turn.imageBytes!,
                      width: 210,
                      height: 155,
                      fit: BoxFit.cover,
                    ),
                  ),
                  const SizedBox(height: 10),
                ],
                Text(
                  turn.userQuestion,
                  style: const TextStyle(
                    fontSize: 19,
                    height: 1.4,
                    fontWeight: FontWeight.w500,
                    color: FirstAidTokens.textInverse,
                  ),
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 14),

        // AI 응답 보더리스 화이트 시트
        Container(
          padding: const EdgeInsets.all(18),
          decoration: BoxDecoration(
            color: FirstAidTokens.surfaceCard,
            borderRadius: BorderRadius.circular(24),
            boxShadow: [
              BoxShadow(
                color: Colors.black.withValues(alpha: 0.03),
                blurRadius: 12,
                offset: const Offset(0, 3),
              ),
            ],
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              // 상단 상태 배지 + 음성 듣기/중지
              if (turn.triagePreview != null ||
                  resp != null ||
                  (!turn.isStreaming && turn.streamingAnswer.isNotEmpty))
                Padding(
                  padding: const EdgeInsets.only(bottom: 14),
                  child: Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: [
                      if (turn.triagePreview != null || resp != null)
                        SeverityBadge(
                          emergencyLevel: turn.emergencyLevel,
                          call119: turn.call119,
                          needsClarification: resp?.needsClarification ??
                              turn.triagePreview?.needsClarification ??
                              false,
                        )
                      else
                        const SizedBox.shrink(),
                      if (!turn.isStreaming && turn.streamingAnswer.isNotEmpty)
                        InkWell(
                          key: ValueKey('tts_turn_btn_$turnIndex'),
                          borderRadius:
                              BorderRadius.circular(FirstAidTokens.radiusPill),
                          onTap: () => _speakTurn(turnIndex, turn),
                          child: Container(
                            padding: const EdgeInsets.symmetric(
                              horizontal: 13,
                              vertical: 7,
                            ),
                            decoration: BoxDecoration(
                              color: isSpeakingThis
                                  ? FirstAidTokens.emergencyRedSoft
                                  : FirstAidTokens.surfaceSubtle,
                              borderRadius:
                                  BorderRadius.circular(FirstAidTokens.radiusPill),
                            ),
                            child: Row(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                Icon(
                                  isSpeakingThis
                                      ? Icons.stop_rounded
                                      : Icons.volume_up_rounded,
                                  size: 19,
                                  color: isSpeakingThis
                                      ? FirstAidTokens.emergencyRed
                                      : FirstAidTokens.textSecondary,
                                ),
                                const SizedBox(width: 5),
                                Text(
                                  isSpeakingThis ? '음성 중지' : '음성 듣기',
                                  style: TextStyle(
                                    fontSize: 16,
                                    fontWeight: FontWeight.w700,
                                    color: isSpeakingThis
                                        ? FirstAidTokens.emergencyRed
                                        : FirstAidTokens.textSecondary,
                                  ),
                                ),
                              ],
                            ),
                          ),
                        ),
                    ],
                  ),
                ),

              // 스냅샷 사진 시각 관찰 요약 (박스 없는 간결 1줄 텍스트)
              if (turn.visionResult != null) ...[
                _buildVisionSummaryLine(turn.visionResult!),
                const SizedBox(height: 12),
              ],

              // 119 최우선 신고 블록 (하이브리드 C안: 최초 119 턴만 대형 블록, 신고 완료·후속 턴은 1줄 슬림 바 — ADR-38)
              if (show119Banner) ...[
                _build119BannerSection(turnIndex),
                const SizedBox(height: 14),
              ],

              // 오류 메시지
              if (turn.errorMessage != null)
                Text(
                  turn.errorMessage!,
                  style: const TextStyle(
                    fontSize: 17.5,
                    height: 1.45,
                    color: FirstAidTokens.emergencyRed,
                  ),
                ),

              // 본문: 생성 중에는 마크다운 깜빡임 대신 동일 크기의 스켈레톤 액션 카드 표시 후 부드럽게 페이드 전환
              AnimatedSwitcher(
                duration: const Duration(milliseconds: 220),
                switchInCurve: Curves.easeOut,
                child: turn.isStreaming
                    ? _buildStreamingActionSkeleton(
                        turn,
                        isEmergency: show119Banner,
                      )
                    : renderActionCard
                        ? KeyedSubtree(
                            key: ValueKey('action_card_ready_$turnIndex'),
                            child: ActionStepGuideCard(
                              guide: parsedGuide,
                              isEmergency: show119Banner,
                              onSpeakStep: (stepText) =>
                                  _speakSingleStep(turnIndex, stepText),
                            ),
                          )
                        : turn.streamingAnswer.isNotEmpty
                            ? KeyedSubtree(
                                key: ValueKey('markdown_ready_$turnIndex'),
                                child: Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: [
                                    CleanEmergencyMarkdown(
                                      text: turn.streamingAnswer,
                                    ),
                                    if (resp != null &&
                                        resp.contraindications.isNotEmpty &&
                                        !resp.isRefused &&
                                        !resp.needsClarification) ...[
                                      const SizedBox(height: 14),
                                      Container(
                                        width: double.infinity,
                                        padding: const EdgeInsets.all(20),
                                        decoration: BoxDecoration(
                                          color: FirstAidTokens.urgentAmberSoft,
                                          borderRadius:
                                              BorderRadius.circular(20),
                                        ),
                                        child: Column(
                                          crossAxisAlignment:
                                              CrossAxisAlignment.start,
                                          children: [
                                            const Row(
                                              children: [
                                                Icon(
                                                  Icons.block_rounded,
                                                  size: 24,
                                                  color: Color(0xFFD9480F),
                                                ),
                                                SizedBox(width: 8),
                                                Text(
                                                  '절대 금지',
                                                  style: TextStyle(
                                                    fontSize: 21,
                                                    fontWeight: FontWeight.w700,
                                                    color: Color(0xFFD9480F),
                                                    letterSpacing: -0.4,
                                                  ),
                                                ),
                                              ],
                                            ),
                                            const SizedBox(height: 12),
                                            ...resp.contraindications
                                                .take(3)
                                                .map(
                                                  (c) => Padding(
                                                    padding:
                                                        const EdgeInsets.only(
                                                      bottom: 10,
                                                    ),
                                                    child: Text(
                                                      '• $c',
                                                      style: const TextStyle(
                                                        fontSize: 22,
                                                        height: 1.4,
                                                        fontWeight:
                                                            FontWeight.w700,
                                                        color: FirstAidTokens
                                                            .textPrimary,
                                                        letterSpacing: -0.4,
                                                      ),
                                                    ),
                                                  ),
                                                ),
                                          ],
                                        ),
                                      ),
                                    ],
                                  ],
                                ),
                              )
                            : const SizedBox.shrink(),
              ),

              // 참고 출처 (짧은 접이식 1줄)
              if (resp != null && resp.citations.isNotEmpty) ...[
                const SizedBox(height: 14),
                Theme(
                  data: Theme.of(context).copyWith(dividerColor: Colors.transparent),
                  child: Material(
                    color: FirstAidTokens.surfaceSubtle,
                    borderRadius: BorderRadius.circular(14),
                    clipBehavior: Clip.antiAlias,
                    child: ExpansionTile(
                      tilePadding: const EdgeInsets.symmetric(horizontal: 14),
                      childrenPadding: const EdgeInsets.fromLTRB(14, 0, 14, 14),
                      dense: true,
                      leading: const Icon(
                        Icons.menu_book_rounded,
                        size: 18,
                        color: FirstAidTokens.textSecondary,
                      ),
                      title: Text(
                        '근거 출처 (${resp.citations.length})',
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(
                          fontSize: 15.5,
                          fontWeight: FontWeight.w600,
                          color: FirstAidTokens.textSecondary,
                        ),
                      ),
                      children: resp.citations.map((c) {
                        return Padding(
                          padding: const EdgeInsets.only(top: 8),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                '${c.docName}${c.page != null ? ' (${c.page})' : ''}',
                                style: const TextStyle(
                                  fontSize: 15.5,
                                  fontWeight: FontWeight.w700,
                                  color: FirstAidTokens.textPrimary,
                                ),
                              ),
                              if (c.snippet != null)
                                Padding(
                                  padding: const EdgeInsets.only(top: 3),
                                  child: Text(
                                    c.snippet!,
                                    maxLines: 2,
                                    overflow: TextOverflow.ellipsis,
                                    style: const TextStyle(
                                      fontSize: 14.5,
                                      height: 1.4,
                                      color: FirstAidTokens.textSecondary,
                                    ),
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

        // 최신 턴 하단 상황별 예측 후속 증상 버튼 (패닉 시 1탭 입력 구제, ADR-37)
        if (isLast &&
            !turn.isStreaming &&
            (resp == null || resp.routeTaken != 'ood_block')) ...[
          const SizedBox(height: 14),
          _buildDynamicFollowupSection(turn),
        ],
        const SizedBox(height: 18),
      ],
    );
  }

  /// 하이브리드 C안 + 에피소드별 119 신고 배너 (ADR-38/40).
  /// - 해당 응급 에피소드의 최초 119 턴(미신고): 대형 119 전화 연결 블록 + '이미 119에 신고했어요'
  /// - 완전히 다른 독립 주제에서 새 레드플래그가 선언되면 새 에피소드로 인식해 대형 119 버튼 재표시
  /// - 같은 에피소드에서 신고 완료 상태: 차분한 1줄 상태바 ('119 신고됨 · 구급대 대기 중' + '다시 전화')
  /// - 같은 에피소드의 미신고 후속 턴: 화면을 가리지 않는 1줄 빨간 슬림 리마인더 + '신고함'
  Widget _build119BannerSection(int turnIndex) {
    final int episodeStart = _episodeStartForTurn(turnIndex);
    final bool isFirstInEpisode = episodeStart == turnIndex;
    final bool isEpisodeReported =
        episodeStart >= 0 && _reported119Episodes.contains(episodeStart);

    if (isEpisodeReported) {
      return Container(
        key: ValueKey('compact_119_reported_bar_$turnIndex'),
        width: double.infinity,
        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 11),
        decoration: BoxDecoration(
          color: const Color(0xFFEAF7EE),
          borderRadius: BorderRadius.circular(14),
        ),
        child: Row(
          children: [
            const Icon(
              Icons.check_circle_rounded,
              size: 20,
              color: Color(0xFF1E7E44),
            ),
            const SizedBox(width: 8),
            const Expanded(
              child: Text(
                '119 신고됨 · 구급대 대기 중',
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(
                  fontSize: 15.5,
                  fontWeight: FontWeight.w700,
                  color: Color(0xFF1E7E44),
                  letterSpacing: -0.2,
                ),
              ),
            ),
            const SizedBox(width: 8),
            InkWell(
              borderRadius: BorderRadius.circular(10),
              onTap: () => launchPhoneCall(context, '119', label: '119 긴급 신고'),
              child: const Padding(
                padding: EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                child: Text(
                  '다시 전화',
                  style: TextStyle(
                    fontSize: 14.5,
                    fontWeight: FontWeight.w700,
                    color: Color(0xFF1E7E44),
                    decoration: TextDecoration.underline,
                    decorationColor: Color(0xFF1E7E44),
                  ),
                ),
              ),
            ),
          ],
        ),
      );
    }

    if (!isFirstInEpisode) {
      return Container(
        key: ValueKey('compact_119_reminder_bar_$turnIndex'),
        width: double.infinity,
        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
        decoration: BoxDecoration(
          color: FirstAidTokens.emergencyRedSoft,
          borderRadius: BorderRadius.circular(14),
        ),
        child: Row(
          children: [
            Expanded(
              child: InkWell(
                borderRadius: BorderRadius.circular(10),
                onTap: () {
                  _mark119ReportedForTurn(turnIndex);
                  launchPhoneCall(context, '119', label: '119 긴급 신고');
                },
                child: const Padding(
                  padding: EdgeInsets.symmetric(vertical: 2),
                  child: Row(
                    children: [
                      Icon(
                        Icons.phone_in_talk_rounded,
                        size: 19,
                        color: FirstAidTokens.emergencyRed,
                      ),
                      SizedBox(width: 7),
                      Flexible(
                        child: Text(
                          '아직 119 신고 전이라면 → 바로 전화',
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            fontSize: 15.5,
                            fontWeight: FontWeight.w700,
                            color: FirstAidTokens.emergencyRed,
                            letterSpacing: -0.3,
                          ),
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            ),
            const SizedBox(width: 8),
            InkWell(
              key: ValueKey('compact_mark_119_reported_$turnIndex'),
              borderRadius: BorderRadius.circular(10),
              onTap: () => _mark119ReportedForTurn(turnIndex),
              child: Container(
                padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
                decoration: BoxDecoration(
                  color: FirstAidTokens.surfaceCard,
                  borderRadius: BorderRadius.circular(10),
                ),
                child: const Text(
                  '신고함',
                  style: TextStyle(
                    fontSize: 14,
                    fontWeight: FontWeight.w700,
                    color: FirstAidTokens.textSecondary,
                  ),
                ),
              ),
            ),
          ],
        ),
      );
    }

    // 새 응급 에피소드의 최초 119 발동 턴: 대형 신고 블록 + 하단 '이미 119에 신고했어요'
    return Container(
      key: ValueKey('full_119_banner_$turnIndex'),
      width: double.infinity,
      padding: const EdgeInsets.fromLTRB(16, 16, 16, 10),
      decoration: BoxDecoration(
        color: FirstAidTokens.emergencyRedSoft,
        borderRadius: BorderRadius.circular(20),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Text(
            '지금 119에 신고하세요',
            style: TextStyle(
              fontSize: 21,
              fontWeight: FontWeight.w700,
              color: FirstAidTokens.emergencyRed,
              letterSpacing: -0.4,
            ),
          ),
          const SizedBox(height: 12),
          SizedBox(
            width: double.infinity,
            height: 56,
            child: FilledButton.icon(
              onPressed: () {
                _mark119ReportedForTurn(turnIndex);
                launchPhoneCall(context, '119', label: '119 긴급 신고');
              },
              style: FilledButton.styleFrom(
                backgroundColor: FirstAidTokens.emergencyRed,
                foregroundColor: FirstAidTokens.textInverse,
                elevation: 0,
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(16),
                ),
              ),
              icon: const Icon(Icons.phone_in_talk_rounded, size: 22),
              label: const Text(
                '지금 바로 119 전화 연결',
                style: TextStyle(
                  fontSize: 19,
                  fontWeight: FontWeight.w700,
                ),
              ),
            ),
          ),
          const SizedBox(height: 6),
          Center(
            child: TextButton.icon(
              key: ValueKey('mark_119_reported_button_$turnIndex'),
              onPressed: () => _mark119ReportedForTurn(turnIndex),
              style: TextButton.styleFrom(
                foregroundColor: FirstAidTokens.textSecondary,
                padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
                minimumSize: const Size(0, 36),
              ),
              icon: const Icon(Icons.check_circle_outline_rounded, size: 17),
              label: const Text(
                '이미 119에 신고했어요',
                style: TextStyle(
                  fontSize: 15,
                  fontWeight: FontWeight.w600,
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }

  /// 상황별 예측 후속 증상·세부 처치 1탭 버튼 영역 (ADR-37/39).
  Widget _buildDynamicFollowupSection(ChatTurn turn) {
    final bool isPanic = turn.isPanicRescue;
    final bool isClarify =
        !isPanic && (turn.finalResponse?.needsClarification ?? false);
    final List<FollowupSuggestion> items = turn.suggestedFollowups.isNotEmpty
        ? turn.suggestedFollowups
        : const [
            FollowupSuggestion(
              label: '의식·호흡 없음',
              query: '방금 환자가 의식을 잃고 숨을 안 쉬어요!',
              urgent: true,
              category: 'worsen',
            ),
            FollowupSuggestion(
              label: '절대 금기사항',
              query: '그 다음 주의할 점과 병원 가야 하는 기준이 뭐예요?',
              urgent: false,
              category: 'caution',
            ),
          ];

    final String headerText = isPanic
        ? '지금 보이는 증상을 바로 눌러주세요'
        : (isClarify ? '해당하는 상태를 바로 선택해 주세요' : '지금 추가로 보이는 증상이 있나요?');

    return Column(
      key: const ValueKey('dynamic_followup_section'),
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Padding(
          padding: const EdgeInsets.only(left: 2, bottom: 10),
          child: Text(
            headerText,
            style: TextStyle(
              fontSize: 17,
              fontWeight: FontWeight.w700,
              color: isPanic
                  ? FirstAidTokens.emergencyRed
                  : FirstAidTokens.textSecondary,
              letterSpacing: -0.3,
            ),
          ),
        ),
        Wrap(
          spacing: 10,
          runSpacing: 10,
          children: [
            for (final item in items)
              _QuickFollowupPill(
                label: item.label,
                icon: item.urgent
                    ? Icons.warning_amber_rounded
                    : (item.category == 'caution'
                        ? Icons.help_outline_rounded
                        : Icons.medical_services_outlined),
                iconColor: item.urgent
                    ? FirstAidTokens.emergencyRed
                    : (item.category == 'caution'
                        ? const Color(0xFFD97706)
                        : FirstAidTokens.brandBlue),
                bg: item.urgent
                    ? FirstAidTokens.emergencyRedSoft
                    : (item.category == 'caution'
                        ? const Color(0xFFFFF8EC)
                        : FirstAidTokens.surfaceCard),
                fg: item.urgent
                    ? FirstAidTokens.emergencyRed
                    : FirstAidTokens.textPrimary,
                onTap: () => _sendQuery(item.query),
              ),
            _QuickFollowupPill(
              label: '응급실 →',
              icon: Icons.local_hospital_outlined,
              iconColor: FirstAidTokens.brandBlue,
              bg: FirstAidTokens.brandBlueSoft,
              fg: FirstAidTokens.brandBlue,
              onTap: widget.onNavigateToFacilities,
            ),
          ],
        ),
      ],
    );
  }

  /// 답변 생성 중 마크다운이 먼저 보이다가 카드로 툭 바뀌는 현상을 없애기 위한 동일 크기 스켈레톤 카드.
  Widget _buildStreamingActionSkeleton(
    ChatTurn turn, {
    required bool isEmergency,
  }) {
    final accent =
        isEmergency ? FirstAidTokens.emergencyRed : FirstAidTokens.brandBlue;
    final statusText = turn.streamingAnswer.isNotEmpty
        ? '단계별 카드로 정리하고 있어요...'
        : (turn.statusLabel ?? '응급처치 방법을 찾고 있어요...');

    return Container(
      key: const ValueKey('action_card_streaming_skeleton'),
      width: double.infinity,
      padding: const EdgeInsets.all(20),
      decoration: BoxDecoration(
        color: FirstAidTokens.surfaceSubtle,
        borderRadius: BorderRadius.circular(22),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              SizedBox(
                width: 18,
                height: 18,
                child: CircularProgressIndicator(
                  strokeWidth: 2.4,
                  color: accent,
                ),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: Text(
                  statusText,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(
                    fontSize: 16.5,
                    fontWeight: FontWeight.w700,
                    color: FirstAidTokens.textSecondary,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 22),
          Container(
            height: 24,
            width: double.infinity,
            decoration: BoxDecoration(
              color: FirstAidTokens.borderDefault,
              borderRadius: BorderRadius.circular(8),
            ),
          ),
          const SizedBox(height: 12),
          Container(
            height: 24,
            width: 220,
            decoration: BoxDecoration(
              color: FirstAidTokens.borderDefault,
              borderRadius: BorderRadius.circular(8),
            ),
          ),
          const SizedBox(height: 28),
          ClipRRect(
            borderRadius: BorderRadius.circular(99),
            child: LinearProgressIndicator(
              minHeight: 5,
              backgroundColor: FirstAidTokens.borderDefault,
              valueColor: AlwaysStoppedAnimation<Color>(accent),
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildVisionSummaryLine(VisionAnalysisResult vision) {
    final bool isNonMedical = !vision.isMedicalRelevant;
    final Color accent = isNonMedical
        ? FirstAidTokens.textMuted
        : FirstAidTokens.brandBlue;

    final String summaryText;
    if (isNonMedical) {
      summaryText = '응급처치 대상 사진이 아닌 것 같아요';
    } else if (vision.observedSigns.isNotEmpty) {
      summaryText = '사진 확인 · ${vision.observedSigns.take(3).join(', ')}';
    } else {
      summaryText = '사진 확인 · ${vision.visualSummary}';
    }

    return Padding(
      key: const ValueKey('vision_observation_card'),
      padding: const EdgeInsets.symmetric(vertical: 2),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Padding(
            padding: const EdgeInsets.only(top: 3),
            child: Icon(Icons.photo_camera_outlined, size: 18, color: accent),
          ),
          const SizedBox(width: 7),
          Expanded(
            child: Text(
              summaryText,
              maxLines: 2,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(
                fontSize: 16.5,
                height: 1.4,
                fontWeight: FontWeight.w600,
                color: isNonMedical
                    ? FirstAidTokens.textMuted
                    : FirstAidTokens.textSecondary,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _QuickFollowupPill extends StatelessWidget {
  const _QuickFollowupPill({
    required this.label,
    required this.bg,
    required this.fg,
    required this.onTap,
    this.icon,
    this.iconColor,
  });

  final String label;
  final Color bg;
  final Color fg;
  final VoidCallback onTap;
  final IconData? icon;
  final Color? iconColor;

  @override
  Widget build(BuildContext context) {
    return Material(
      color: bg,
      borderRadius: BorderRadius.circular(18),
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 13),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              if (icon != null) ...[
                Icon(icon, size: 20, color: iconColor ?? fg),
                const SizedBox(width: 7),
              ],
              Flexible(
                child: Text(
                  label,
                  style: TextStyle(
                    fontSize: 18.5,
                    height: 1.25,
                    fontWeight: FontWeight.w700,
                    color: fg,
                    letterSpacing: -0.3,
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
