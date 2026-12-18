import 'package:material_ui/material_ui.dart';

import '../theme/first_aid_tokens.dart';
import 'common_widgets.dart';

/// 마크다운 응급처치 답변을 적십자 First Aid 식 '단계별 액션 카드' 구조로 파싱한 모델.
class ParsedFirstAidGuide {
  const ParsedFirstAidGuide({
    required this.immediateNote,
    required this.steps,
    required this.cautions,
    required this.rawText,
  });

  final String immediateNote;
  final List<String> steps;
  final List<String> cautions;
  final String rawText;

  bool get hasActionSteps => steps.isNotEmpty;

  static String _stripBold(String s) => s.replaceAll('**', '').trim();

  /// LLM 마크다운 응답을 `즉시 확인` / `단계별 번호 리스트` / `주의 및 금기`로 깔끔히 분리합니다.
  factory ParsedFirstAidGuide.parse(
    String markdown, {
    List<String> extraContraindications = const [],
  }) {
    final lines = markdown.split('\n');
    final immediateLines = <String>[];
    final parsedSteps = <String>[];
    final parsedCautions = <String>[];

    String section = 'intro';
    final headingRe = RegExp(r'^(?:#{1,4}\s+|-\s+\*\*)(.+?)(?:\*\*)?$');
    final numberedRe = RegExp(r'^\d+[.)]\s+(.+)$');
    final bulletRe = RegExp(r'^[-•*]\s+(.+)$');

    for (final raw in lines) {
      final line = raw.trim();
      if (line.isEmpty) continue;

      final hMatch = headingRe.firstMatch(line);
      if (hMatch != null &&
          (line.startsWith('#') ||
              line.contains('즉시 확인') ||
              line.contains('단계별') ||
              line.contains('주의') ||
              line.contains('금기') ||
              line.contains('참고 출처'))) {
        final title = _stripBold(hMatch.group(1)!);
        if (title.contains('즉시') || title.contains('119') || title.contains('신고')) {
          section = 'immediate';
        } else if (title.contains('단계') || title.contains('처치') || title.contains('방법')) {
          section = 'steps';
        } else if (title.contains('주의') || title.contains('금기')) {
          section = 'cautions';
        } else if (title.contains('출처')) {
          section = 'citations';
        }
        continue;
      }

      if (section == 'citations' || RegExp(r'^\[출처\s*\d').hasMatch(line)) {
        continue;
      }

      final numMatch = numberedRe.firstMatch(line);
      if (numMatch != null) {
        parsedSteps.add(_stripBold(numMatch.group(1)!));
        section = 'steps';
        continue;
      }

      if (section == 'cautions') {
        final bMatch = bulletRe.firstMatch(line);
        final cleaned = _stripBold(bMatch != null ? bMatch.group(1)! : line);
        if (cleaned.isNotEmpty) parsedCautions.add(cleaned);
        continue;
      }

      if (section == 'immediate' || section == 'intro') {
        final bMatch = bulletRe.firstMatch(line);
        final cleaned = _stripBold(bMatch != null ? bMatch.group(1)! : line);
        if (cleaned.isNotEmpty) immediateLines.add(cleaned);
      }
    }

    // 정형 프로토콜 금기사항이 있고 파싱된 금기가 비어있으면 보강
    final finalCautions = <String>[...parsedCautions];
    if (finalCautions.isEmpty && extraContraindications.isNotEmpty) {
      finalCautions.addAll(extraContraindications.take(3));
    }

    return ParsedFirstAidGuide(
      immediateNote: immediateLines.join(' '),
      steps: parsedSteps,
      cautions: finalCautions,
      rawText: markdown,
    );
  }
}

/// 기능 C(적십자 First Aid 패닉 액션 카드) + 디자인 A(토스·닥터나우 순백/쿨그레이 여백) 통합 위젯.
///
/// 한 번에 1단계씩 큰 타이포와 '이전 / 다음 단계' 버튼으로 따라할 수 있으며,
/// 상단 토글로 '전체 보기' 전환 및 현재 단계 단독 음성 듣기(TTS)를 지원합니다.
class ActionStepGuideCard extends StatefulWidget {
  const ActionStepGuideCard({
    super.key,
    required this.guide,
    this.isEmergency = false,
    this.onSpeakStep,
  });

  final ParsedFirstAidGuide guide;
  final bool isEmergency;
  final void Function(String stepText)? onSpeakStep;

  @override
  State<ActionStepGuideCard> createState() => _ActionStepGuideCardState();
}

class _ActionStepGuideCardState extends State<ActionStepGuideCard> {
  int _currentStep = 0;
  bool _showAllMode = false;
  late PageController _pageController;

  @override
  void initState() {
    super.initState();
    _pageController = PageController(initialPage: _currentStep);
  }

  @override
  void dispose() {
    _pageController.dispose();
    super.dispose();
  }

  @override
  void didUpdateWidget(covariant ActionStepGuideCard oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (_currentStep >= widget.guide.steps.length && widget.guide.steps.isNotEmpty) {
      _currentStep = widget.guide.steps.length - 1;
      if (_pageController.hasClients) {
        _pageController.jumpToPage(_currentStep);
      }
    }
  }

  void _goToStep(int target) {
    final total = widget.guide.steps.length;
    if (target < 0 || target >= total) return;
    if (_pageController.hasClients) {
      _pageController.animateToPage(
        target,
        duration: const Duration(milliseconds: 220),
        curve: Curves.easeOutCubic,
      );
    } else {
      setState(() => _currentStep = target);
    }
  }

  void _switchToStepMode() {
    if (!_showAllMode) return;
    _pageController.dispose();
    _pageController = PageController(initialPage: _currentStep);
    setState(() => _showAllMode = false);
  }

  @override
  Widget build(BuildContext context) {
    final guide = widget.guide;
    if (!guide.hasActionSteps) {
      return CleanEmergencyMarkdown(text: guide.rawText);
    }

    final total = guide.steps.length;
    final activeText = guide.steps[_currentStep];
    final canGoPrev = _currentStep > 0;
    final canGoNext = _currentStep < total - 1;
    final accent =
        widget.isEmergency ? FirstAidTokens.emergencyRed : FirstAidTokens.brandBlue;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        // 1. 모드 전환 토글 (단계별 vs 전체 — 카드 위 불필요 문구 없이 즉시 시작)
        Container(
          padding: const EdgeInsets.all(4),
          decoration: BoxDecoration(
            color: FirstAidTokens.surfaceSubtle,
            borderRadius: BorderRadius.circular(14),
          ),
          child: Row(
            children: [
              Expanded(
                child: _ModeTab(
                  label: '단계별',
                  active: !_showAllMode,
                  onTap: _switchToStepMode,
                ),
              ),
              Expanded(
                child: _ModeTab(
                  key: const ValueKey('action_card_show_all_tab'),
                  label: '전체 ($total)',
                  active: _showAllMode,
                  onTap: () => setState(() => _showAllMode = true),
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: 14),

        // 2. 단계별 액션 카드 (좌우 화살표 + 부드러운 좌우 스와이프 + 고정 높이)
        if (!_showAllMode) ...[
          Container(
            key: const ValueKey('action_step_focused_card'),
            width: double.infinity,
            padding: const EdgeInsets.fromLTRB(4, 18, 4, 18),
            decoration: BoxDecoration(
              color: FirstAidTokens.surfaceSubtle,
              borderRadius: BorderRadius.circular(22),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                // 상단 진행률(1 / N) + 이 단계 듣기
                Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 16),
                  child: Row(
                    children: [
                      Container(
                        padding: const EdgeInsets.symmetric(horizontal: 13, vertical: 6),
                        decoration: BoxDecoration(
                          color: accent,
                          borderRadius: BorderRadius.circular(FirstAidTokens.radiusPill),
                        ),
                        child: Text(
                          '${_currentStep + 1} / $total',
                          style: const TextStyle(
                            fontSize: 16,
                            fontWeight: FontWeight.w700,
                            color: FirstAidTokens.textInverse,
                          ),
                        ),
                      ),
                      const Spacer(),
                      if (widget.onSpeakStep != null)
                        InkWell(
                          borderRadius: BorderRadius.circular(FirstAidTokens.radiusPill),
                          onTap: () => widget.onSpeakStep!(
                            '${_currentStep + 1}단계. $activeText',
                          ),
                          child: const Padding(
                            padding: EdgeInsets.symmetric(horizontal: 10, vertical: 6),
                            child: Row(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                Icon(
                                  Icons.volume_up_rounded,
                                  size: 20,
                                  color: FirstAidTokens.textSecondary,
                                ),
                                SizedBox(width: 5),
                                Text(
                                  '듣기',
                                  style: TextStyle(
                                    fontSize: 16,
                                    fontWeight: FontWeight.w700,
                                    color: FirstAidTokens.textSecondary,
                                  ),
                                ),
                              ],
                            ),
                          ),
                        ),
                    ],
                  ),
                ),
                const SizedBox(height: 12),

                // 중앙 좌우 슬림 화살표 + 스와이프 PageView (고정 높이 160px)
                SizedBox(
                  height: 160,
                  width: double.infinity,
                  child: Row(
                    children: [
                      _StepArrowButton(
                        key: const ValueKey('action_step_prev_button'),
                        icon: Icons.arrow_back_ios_new_rounded,
                        enabled: canGoPrev,
                        tooltip: '이전 단계',
                        onTap: canGoPrev ? () => _goToStep(_currentStep - 1) : null,
                      ),
                      Expanded(
                        child: PageView.builder(
                          key: const ValueKey('action_step_page_view'),
                          controller: _pageController,
                          itemCount: total,
                          onPageChanged: (idx) {
                            if (_currentStep != idx) {
                              setState(() => _currentStep = idx);
                            }
                          },
                          itemBuilder: (context, idx) {
                            return Align(
                              alignment: Alignment.centerLeft,
                              child: SingleChildScrollView(
                                child: Text(
                                  guide.steps[idx],
                                  style: const TextStyle(
                                    fontSize: 24,
                                    height: 1.4,
                                    fontWeight: FontWeight.w700,
                                    color: FirstAidTokens.textPrimary,
                                    letterSpacing: -0.5,
                                  ),
                                ),
                              ),
                            );
                          },
                        ),
                      ),
                      _StepArrowButton(
                        key: const ValueKey('action_step_next_button'),
                        icon: Icons.arrow_forward_ios_rounded,
                        enabled: canGoNext,
                        tooltip: '다음 단계',
                        onTap: canGoNext ? () => _goToStep(_currentStep + 1) : null,
                      ),
                    ],
                  ),
                ),
                const SizedBox(height: 14),

                // 진행 점 인디케이터
                Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 16),
                  child: Row(
                    children: List.generate(total, (i) {
                      final active = i == _currentStep;
                      final done = i < _currentStep;
                      return Expanded(
                        child: Container(
                          height: 5,
                          margin: EdgeInsets.only(right: i == total - 1 ? 0 : 6),
                          decoration: BoxDecoration(
                            color: active || done ? accent : FirstAidTokens.borderDefault,
                            borderRadius: BorderRadius.circular(99),
                          ),
                        ),
                      );
                    }),
                  ),
                ),
              ],
            ),
          ),
        ] else ...[
          // 전체 보기 모드 (큰 글씨 번호 리스트)
          Column(
            children: guide.steps.asMap().entries.map((entry) {
              final idx = entry.key;
              final step = entry.value;
              return Padding(
                padding: const EdgeInsets.only(bottom: 14),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Container(
                      width: 30,
                      height: 30,
                      alignment: Alignment.center,
                      decoration: BoxDecoration(
                        color: FirstAidTokens.surfaceSubtle,
                        borderRadius: BorderRadius.circular(10),
                      ),
                      child: Text(
                        '${idx + 1}',
                        style: const TextStyle(
                          fontSize: 16,
                          fontWeight: FontWeight.w700,
                          color: FirstAidTokens.textPrimary,
                        ),
                      ),
                    ),
                    const SizedBox(width: 12),
                    Expanded(
                      child: Text(
                        step,
                        style: const TextStyle(
                          fontSize: 19.5,
                          height: 1.45,
                          fontWeight: FontWeight.w600,
                          color: FirstAidTokens.textPrimary,
                        ),
                      ),
                    ),
                  ],
                ),
              );
            }).toList(),
          ),
          if (!widget.isEmergency && guide.immediateNote.isNotEmpty) ...[
            const SizedBox(height: 6),
            Text(
              guide.immediateNote,
              style: const TextStyle(
                fontSize: 17,
                height: 1.45,
                fontWeight: FontWeight.w600,
                color: FirstAidTokens.textSecondary,
              ),
            ),
          ],
        ],

        // 4. 절대 금지 (중요도에 맞춘 22px Bold 고대비 경고 블록)
        if (guide.cautions.isNotEmpty) ...[
          const SizedBox(height: 18),
          Container(
            width: double.infinity,
            padding: const EdgeInsets.all(20),
            decoration: BoxDecoration(
              color: FirstAidTokens.urgentAmberSoft,
              borderRadius: BorderRadius.circular(20),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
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
                ...guide.cautions.take(3).map(
                  (c) => Padding(
                    padding: const EdgeInsets.only(bottom: 10),
                    child: Text(
                      '• $c',
                      style: const TextStyle(
                        fontSize: 22,
                        height: 1.4,
                        fontWeight: FontWeight.w700,
                        color: FirstAidTokens.textPrimary,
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
    );
  }
}

class _StepArrowButton extends StatelessWidget {
  const _StepArrowButton({
    super.key,
    required this.icon,
    required this.enabled,
    required this.tooltip,
    required this.onTap,
  });

  final IconData icon;
  final bool enabled;
  final String tooltip;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    if (!enabled) {
      return const SizedBox(width: 34, height: 64);
    }
    return Tooltip(
      message: tooltip,
      child: InkWell(
        borderRadius: BorderRadius.circular(12),
        onTap: onTap,
        child: SizedBox(
          width: 34,
          height: 64,
          child: Icon(
            icon,
            size: 18,
            color: FirstAidTokens.textMuted,
          ),
        ),
      ),
    );
  }
}

class _ModeTab extends StatelessWidget {
  const _ModeTab({
    super.key,
    required this.label,
    required this.active,
    required this.onTap,
  });

  final String label;
  final bool active;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return GestureDetector(
      onTap: onTap,
      child: AnimatedContainer(
        duration: const Duration(milliseconds: 160),
        padding: const EdgeInsets.symmetric(vertical: 10),
        alignment: Alignment.center,
        decoration: BoxDecoration(
          color: active ? FirstAidTokens.surfaceCard : Colors.transparent,
          borderRadius: BorderRadius.circular(11),
        ),
        child: Text(
          label,
          style: TextStyle(
            fontSize: 16,
            fontWeight: active ? FontWeight.w700 : FontWeight.w500,
            color: active ? FirstAidTokens.textPrimary : FirstAidTokens.textMuted,
          ),
        ),
      ),
    );
  }
}
