import 'dart:typed_data';

import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../theme/first_aid_tokens.dart';

/// 119 또는 응급실 전화 연결 유틸리티 (웹/데스크톱에서는 안내 스낵바 제공).
Future<void> launchPhoneCall(BuildContext context, String tel, {String label = '119'}) async {
  final cleaned = tel.replaceAll(RegExp(r'[^0-9+]'), '');
  final uri = Uri(scheme: 'tel', path: cleaned);
  try {
    final launched = await launchUrl(uri);
    if (!launched && context.mounted) {
      _showTelFallback(context, label, tel);
    }
  } catch (_) {
    if (context.mounted) {
      _showTelFallback(context, label, tel);
    }
  }
}

Future<void> launchExternalMapUrl(BuildContext context, String url) async {
  final uri = Uri.tryParse(url);
  if (uri == null) return;
  try {
    await launchUrl(uri, mode: LaunchMode.externalApplication);
  } catch (_) {
    if (context.mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('지도 링크를 열 수 없습니다: $url')),
      );
    }
  }
}

void _showTelFallback(BuildContext context, String label, String tel) {
  ScaffoldMessenger.of(context).showSnackBar(
    SnackBar(
      backgroundColor: FirstAidTokens.emergencyRed,
      content: Text('$label ($tel) — 모바일 기기에서 즉시 전화 연결됩니다.'),
    ),
  );
}

/// 깔끔한 상단 119 원터치 신고 필 버튼.
class Call119PillButton extends StatelessWidget {
  const Call119PillButton({super.key, this.onCallTap});

  final VoidCallback? onCallTap;

  @override
  Widget build(BuildContext context) {
    return Material(
      color: FirstAidTokens.emergencyRed,
      borderRadius: BorderRadius.circular(FirstAidTokens.radiusPill),
      child: InkWell(
        borderRadius: BorderRadius.circular(FirstAidTokens.radiusPill),
        onTap: () {
          onCallTap?.call();
          launchPhoneCall(context, '119', label: '119 긴급 신고');
        },
        child: const Padding(
          padding: EdgeInsets.symmetric(horizontal: 16, vertical: 10),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              Icon(Icons.call_rounded, size: 19, color: FirstAidTokens.textInverse),
              SizedBox(width: 6),
              Text(
                '119',
                style: TextStyle(
                  fontSize: 17.5,
                  fontWeight: FontWeight.w700,
                  color: FirstAidTokens.textInverse,
                  letterSpacing: 0.2,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// 토스·닥터나우 스타일의 단정한 네이티브 상단 바 (개발자성 부제 제거, 여백 중심).
class EmergencyHeaderBar extends StatelessWidget {
  const EmergencyHeaderBar({
    super.key,
    required this.title,
    this.subtitle = '',
    this.trailingExtra,
    this.onCall119Tap,
    this.backgroundColor = FirstAidTokens.surfaceCard,
  });

  final String title;
  final String subtitle;
  final Widget? trailingExtra;
  final VoidCallback? onCall119Tap;
  final Color backgroundColor;

  @override
  Widget build(BuildContext context) {
    return Container(
      color: backgroundColor,
      padding: const EdgeInsets.fromLTRB(20, 14, 16, 14),
      child: Row(
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  title,
                  style: const TextStyle(
                    fontSize: 25,
                    fontWeight: FontWeight.w700,
                    color: FirstAidTokens.textPrimary,
                    letterSpacing: -0.6,
                  ),
                ),
                if (subtitle.trim().isNotEmpty) ...[
                  const SizedBox(height: 3),
                  Text(
                    subtitle,
                    style: const TextStyle(
                      fontSize: 15,
                      color: FirstAidTokens.textMuted,
                    ),
                  ),
                ],
              ],
            ),
          ),
          if (trailingExtra != null) ...[
            trailingExtra!,
            const SizedBox(width: 8),
          ],
          Call119PillButton(onCallTap: onCall119Tap),
        ],
      ),
    );
  }
}

/// 응급도 시맨틱 배지 (개발자 지표 `ms 선표시` 제거, 고대비 간결 문구).
class SeverityBadge extends StatelessWidget {
  const SeverityBadge({
    super.key,
    required this.emergencyLevel,
    required this.call119,
    this.needsClarification = false,
    this.triageElapsedMs,
  });

  final String emergencyLevel;
  final bool call119;
  final bool needsClarification;
  final double? triageElapsedMs;

  @override
  Widget build(BuildContext context) {
    final Color bg;
    final Color fg;
    final IconData icon;
    final String label;

    if (needsClarification) {
      bg = FirstAidTokens.brandBlueSoft;
      fg = FirstAidTokens.brandBlue;
      icon = Icons.help_outline_rounded;
      label = '확인 필요';
    } else if (call119 || emergencyLevel == 'critical_119') {
      bg = FirstAidTokens.emergencyRedSoft;
      fg = FirstAidTokens.emergencyRed;
      icon = Icons.emergency_rounded;
      label = '119 신고';
    } else if (emergencyLevel == 'urgent') {
      bg = FirstAidTokens.urgentAmberSoft;
      fg = FirstAidTokens.urgentAmber;
      icon = Icons.priority_high_rounded;
      label = '신속 처치';
    } else {
      bg = FirstAidTokens.safeTealSoft;
      fg = FirstAidTokens.safeTeal;
      icon = Icons.check_circle_outline_rounded;
      label = '응급 안내';
    }

    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 13, vertical: 7),
      decoration: BoxDecoration(
        color: bg,
        borderRadius: BorderRadius.circular(FirstAidTokens.radiusPill),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(icon, size: 19, color: fg),
          const SizedBox(width: 6),
          Text(
            label,
            style: TextStyle(
              fontSize: 16.5,
              fontWeight: FontWeight.w700,
              color: fg,
            ),
          ),
        ],
      ),
    );
  }
}

/// 네이티브 캡슐형 하단 입력바 (카메라 · 텍스트 · Push-to-Talk 음성 · 전송).
class MultimodalInputBar extends StatelessWidget {
  const MultimodalInputBar({
    super.key,
    required this.controller,
    required this.hintText,
    required this.isBusy,
    required this.onSubmit,
    this.isRecording = false,
    this.isTranscribing = false,
    this.recordingSeconds = 0,
    this.onMicTap,
    this.onCancelRecording,
    this.onCameraTap,
    this.pendingPhotoBytes,
    this.onRemovePendingPhoto,
  });

  final TextEditingController controller;
  final String hintText;
  final bool isBusy;
  final VoidCallback onSubmit;
  final bool isRecording;
  final bool isTranscribing;
  final int recordingSeconds;
  final VoidCallback? onMicTap;
  final VoidCallback? onCancelRecording;
  final VoidCallback? onCameraTap;
  final Uint8List? pendingPhotoBytes;
  final VoidCallback? onRemovePendingPhoto;

  String _formatDuration(int totalSeconds) {
    final mins = (totalSeconds ~/ 60).toString().padLeft(2, '0');
    final secs = (totalSeconds % 60).toString().padLeft(2, '0');
    return '$mins:$secs';
  }

  @override
  Widget build(BuildContext context) {
    if (isRecording) {
      return Container(
        decoration: const BoxDecoration(
          color: FirstAidTokens.surfaceCard,
          border: Border(top: BorderSide(color: FirstAidTokens.borderDefault, width: 0.6)),
        ),
        padding: const EdgeInsets.fromLTRB(14, 10, 14, 12),
        child: Row(
          children: [
            _CircleAction(
              key: const ValueKey('ptt_cancel_button'),
              icon: Icons.close_rounded,
              bg: FirstAidTokens.surfaceSubtle,
              fg: FirstAidTokens.textSecondary,
              tooltip: '녹음 취소',
              onTap: onCancelRecording,
            ),
            const SizedBox(width: 10),
            Expanded(
              child: Container(
                padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 11),
                decoration: BoxDecoration(
                  color: FirstAidTokens.emergencyRedSoft,
                  borderRadius: BorderRadius.circular(FirstAidTokens.radiusPill),
                ),
                child: Row(
                  children: [
                    const Icon(
                      Icons.graphic_eq_rounded,
                      size: 19,
                      color: FirstAidTokens.emergencyRed,
                    ),
                    const SizedBox(width: 8),
                    Expanded(
                      child: Text(
                        '듣는 중 ${_formatDuration(recordingSeconds)}',
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(
                          fontSize: 17.5,
                          fontWeight: FontWeight.w700,
                          color: FirstAidTokens.emergencyRed,
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            ),
            const SizedBox(width: 10),
            _CircleAction(
              key: const ValueKey('ptt_stop_send_button'),
              icon: Icons.stop_rounded,
              bg: FirstAidTokens.emergencyRed,
              fg: FirstAidTokens.textInverse,
              tooltip: '녹음 완료 및 전송',
              onTap: onMicTap,
            ),
          ],
        ),
      );
    }

    if (isTranscribing) {
      return Container(
        decoration: const BoxDecoration(
          color: FirstAidTokens.surfaceCard,
          border: Border(top: BorderSide(color: FirstAidTokens.borderDefault, width: 0.6)),
        ),
        padding: const EdgeInsets.fromLTRB(16, 15, 16, 15),
        child: const Row(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            SizedBox(
              width: 16,
              height: 16,
              child: CircularProgressIndicator(
                strokeWidth: 2.2,
                color: FirstAidTokens.brandBlue,
              ),
            ),
            SizedBox(width: 10),
            Text(
              '음성 정리 중...',
              style: TextStyle(
                fontSize: 17.5,
                fontWeight: FontWeight.w700,
                color: FirstAidTokens.textPrimary,
              ),
            ),
          ],
        ),
      );
    }

    final hasPendingPhoto = pendingPhotoBytes != null && pendingPhotoBytes!.isNotEmpty;

    return Container(
      decoration: const BoxDecoration(
        color: FirstAidTokens.surfaceCard,
        border: Border(top: BorderSide(color: FirstAidTokens.borderDefault, width: 0.6)),
      ),
      padding: const EdgeInsets.fromLTRB(14, 10, 14, 12),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (hasPendingPhoto) ...[
            Container(
              key: const ValueKey('pending_photo_preview'),
              margin: const EdgeInsets.only(bottom: 10),
              padding: const EdgeInsets.all(10),
              decoration: BoxDecoration(
                color: FirstAidTokens.surfaceSubtle,
                borderRadius: BorderRadius.circular(16),
              ),
              child: Row(
                children: [
                  ClipRRect(
                    borderRadius: BorderRadius.circular(10),
                    child: Image.memory(
                      pendingPhotoBytes!,
                      width: 48,
                      height: 48,
                      fit: BoxFit.cover,
                    ),
                  ),
                  const SizedBox(width: 12),
                  const Expanded(
                    child: Text(
                      '사진 첨부됨',
                      style: TextStyle(
                        fontSize: 17.5,
                        fontWeight: FontWeight.w700,
                        color: FirstAidTokens.textPrimary,
                      ),
                    ),
                  ),
                  IconButton(
                    key: const ValueKey('remove_pending_photo_button'),
                    tooltip: '첨부 사진 제거',
                    visualDensity: VisualDensity.compact,
                    onPressed: isBusy ? null : onRemovePendingPhoto,
                    icon: const Icon(
                      Icons.close_rounded,
                      size: 20,
                      color: FirstAidTokens.textMuted,
                    ),
                  ),
                ],
              ),
            ),
          ],
          Row(
            children: [
              // 통합 캡슐 입력 영역 (카메라 + 텍스트 + 마이크)
              Expanded(
                child: Container(
                  padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 3),
                  decoration: BoxDecoration(
                    color: FirstAidTokens.surfaceSubtle,
                    borderRadius: BorderRadius.circular(26),
                  ),
                  child: Row(
                    children: [
                      IconButton(
                        key: const ValueKey('photo_camera_button'),
                        tooltip: '사진',
                        visualDensity: VisualDensity.compact,
                        onPressed: isBusy ? null : onCameraTap,
                        icon: Icon(
                          hasPendingPhoto
                              ? Icons.photo_camera_rounded
                              : Icons.photo_camera_outlined,
                          size: 25,
                          color: isBusy
                              ? FirstAidTokens.textMuted
                              : hasPendingPhoto
                                  ? FirstAidTokens.brandBlue
                                  : FirstAidTokens.textSecondary,
                        ),
                      ),
                      Expanded(
                        child: TextField(
                          controller: controller,
                          enabled: !isBusy,
                          textInputAction: TextInputAction.send,
                          onSubmitted: (_) => onSubmit(),
                          style: const TextStyle(
                            fontSize: 18,
                            color: FirstAidTokens.textPrimary,
                          ),
                          decoration: InputDecoration(
                            hintText: hasPendingPhoto ? '설명 추가 또는 전송' : hintText,
                            hintStyle: const TextStyle(
                              fontSize: 16.5,
                              color: FirstAidTokens.textMuted,
                            ),
                            isDense: true,
                            contentPadding: const EdgeInsets.symmetric(
                              horizontal: 4,
                              vertical: 12,
                            ),
                            border: InputBorder.none,
                          ),
                        ),
                      ),
                      IconButton(
                        key: const ValueKey('ptt_mic_button'),
                        tooltip: '음성 입력',
                        visualDensity: VisualDensity.compact,
                        onPressed: isBusy ? null : onMicTap,
                        icon: Icon(
                          Icons.mic_rounded,
                          size: 25,
                          color: isBusy
                              ? FirstAidTokens.textMuted
                              : FirstAidTokens.textSecondary,
                        ),
                      ),
                    ],
                  ),
                ),
              ),
              const SizedBox(width: 8),
              _CircleAction(
                key: const ValueKey('chat_send_button'),
                icon: isBusy ? Icons.hourglass_top_rounded : Icons.arrow_upward_rounded,
                bg: isBusy ? FirstAidTokens.textMuted : FirstAidTokens.brandBlue,
                fg: FirstAidTokens.textInverse,
                tooltip: '전송',
                onTap: isBusy ? null : onSubmit,
              ),
            ],
          ),
        ],
      ),
    );
  }
}

class _CircleAction extends StatelessWidget {
  const _CircleAction({
    super.key,
    required this.icon,
    required this.bg,
    required this.fg,
    required this.tooltip,
    required this.onTap,
  });

  final IconData icon;
  final Color bg;
  final Color fg;
  final String tooltip;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    return Tooltip(
      message: tooltip,
      child: Material(
        color: bg,
        shape: const CircleBorder(),
        child: InkWell(
          customBorder: const CircleBorder(),
          onTap: onTap,
          child: SizedBox(
            width: 48,
            height: 48,
            child: Icon(icon, size: 25, color: fg),
          ),
        ),
      ),
    );
  }
}

/// 마크다운 헤딩(`###`), 볼드(`**...**`), 불릿(`- `)을 읽기 편한 한글 타이포로 렌더링하는 위젯.
class CleanEmergencyMarkdown extends StatelessWidget {
  const CleanEmergencyMarkdown({super.key, required this.text});

  final String text;

  @override
  Widget build(BuildContext context) {
    final lines = text.split('\n');
    final children = <Widget>[];

    for (final raw in lines) {
      final line = raw.trimRight();
      if (line.trim().isEmpty) {
        children.add(const SizedBox(height: 8));
        continue;
      }
      final headingMatch = RegExp(r'^#{1,4}\s+(.+)$').firstMatch(line.trim());
      if (headingMatch != null) {
        final headingText = headingMatch.group(1)!.replaceAll('**', '').trim();
        // 본문 하단 중복 참고 출처 헤딩은 깔끔히 숨김 (별도 출처 버튼에서 제공)
        if (headingText == '참고 출처') {
          continue;
        }
        children.add(
          Padding(
            padding: const EdgeInsets.only(top: 10, bottom: 6),
            child: Text(
              headingText,
              style: const TextStyle(
                fontSize: 21,
                fontWeight: FontWeight.w700,
                color: FirstAidTokens.textPrimary,
                letterSpacing: -0.3,
              ),
            ),
          ),
        );
        continue;
      }

      if (RegExp(r'^\[출처\s*\d').hasMatch(line.trim())) {
        continue;
      }

      children.add(
        Padding(
          padding: const EdgeInsets.only(bottom: 5),
          child: RichText(
            text: TextSpan(
              style: const TextStyle(
                fontSize: 18.5,
                height: 1.5,
                fontFamily: FirstAidTokens.fontFamily,
                color: FirstAidTokens.textPrimary,
              ),
              children: _parseBoldSpans(line.trim()),
            ),
          ),
        ),
      );
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: children,
    );
  }

  List<TextSpan> _parseBoldSpans(String line) {
    final spans = <TextSpan>[];
    final pattern = RegExp(r'\*\*(.+?)\*\*');
    int lastEnd = 0;
    for (final m in pattern.allMatches(line)) {
      if (m.start > lastEnd) {
        spans.add(TextSpan(text: line.substring(lastEnd, m.start)));
      }
      spans.add(
        TextSpan(
          text: m.group(1),
          style: const TextStyle(
            fontWeight: FontWeight.w700,
            color: FirstAidTokens.textPrimary,
          ),
        ),
      );
      lastEnd = m.end;
    }
    if (lastEnd < line.length) {
      spans.add(TextSpan(text: line.substring(lastEnd)));
    }
    return spans;
  }
}
