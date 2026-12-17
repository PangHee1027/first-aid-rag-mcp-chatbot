import 'dart:typed_data';

import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../theme/first_aid_tokens.dart';

/// 119 또는 응급실 전화 연결 유틸리티 (웹/데스크톱에서는 안내 다이얼로그 제공).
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
      content: Text('$label 전화 연결 ($tel) — 모바일 기기에서 즉시 다이얼로 연결됩니다.'),
    ),
  );
}

/// Figma `Comp/Call119Pill` 구현.
class Call119PillButton extends StatelessWidget {
  const Call119PillButton({super.key});

  @override
  Widget build(BuildContext context) {
    return Material(
      color: FirstAidTokens.emergencyRed,
      borderRadius: BorderRadius.circular(FirstAidTokens.radiusPill),
      child: InkWell(
        borderRadius: BorderRadius.circular(FirstAidTokens.radiusPill),
        onTap: () => launchPhoneCall(context, '119', label: '119 긴급 신고'),
        child: const Padding(
          padding: EdgeInsets.symmetric(horizontal: 12, vertical: 7),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              Icon(Icons.phone_in_talk_rounded, size: 15, color: FirstAidTokens.textInverse),
              SizedBox(width: 5),
              Text(
                '119 신고',
                style: TextStyle(
                  fontSize: 12,
                  fontWeight: FontWeight.w700,
                  color: FirstAidTokens.textInverse,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// 공통 상단 AppBar (제목 + 부제 + 우측 `119 신고` 버튼).
class EmergencyHeaderBar extends StatelessWidget {
  const EmergencyHeaderBar({
    super.key,
    required this.title,
    required this.subtitle,
    this.trailingExtra,
  });

  final String title;
  final String subtitle;
  final Widget? trailingExtra;

  @override
  Widget build(BuildContext context) {
    return Container(
      decoration: const BoxDecoration(
        color: FirstAidTokens.surfaceCard,
        border: Border(bottom: BorderSide(color: FirstAidTokens.borderDefault)),
      ),
      padding: const EdgeInsets.fromLTRB(16, 10, 16, 10),
      child: Row(
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  title,
                  style: const TextStyle(
                    fontSize: 17,
                    fontWeight: FontWeight.w700,
                    color: FirstAidTokens.textPrimary,
                  ),
                ),
                const SizedBox(height: 2),
                Text(
                  subtitle,
                  style: const TextStyle(
                    fontSize: 11,
                    color: FirstAidTokens.textMuted,
                  ),
                ),
              ],
            ),
          ),
          if (trailingExtra != null) ...[
            trailingExtra!,
            const SizedBox(width: 8),
          ],
          const Call119PillButton(),
        ],
      ),
    );
  }
}

/// Figma `Comp/SeverityBadge/*` 구현.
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
    final Color border;
    final Color fg;
    final IconData icon;
    final String label;

    if (needsClarification) {
      bg = FirstAidTokens.brandBlueSoft;
      border = FirstAidTokens.brandBlue.withValues(alpha: 0.35);
      fg = FirstAidTokens.brandBlue;
      icon = Icons.help_outline_rounded;
      label = '핵심 조건 확인 필요';
    } else if (call119 || emergencyLevel == 'critical_119') {
      bg = FirstAidTokens.emergencyRedSoft;
      border = FirstAidTokens.emergencyRedBorder;
      fg = FirstAidTokens.emergencyRed;
      icon = Icons.error_outline_rounded;
      final msTag =
          triageElapsedMs != null ? ' · ${triageElapsedMs!.round()}ms 선표시' : '';
      label = '즉시 119 신고 권고$msTag';
    } else if (emergencyLevel == 'urgent') {
      bg = FirstAidTokens.urgentAmberSoft;
      border = FirstAidTokens.urgentAmberBorder;
      fg = FirstAidTokens.urgentAmber;
      icon = Icons.warning_amber_rounded;
      label = '신속 응급처치 필요';
    } else {
      bg = FirstAidTokens.safeTealSoft;
      border = FirstAidTokens.safeTeal.withValues(alpha: 0.35);
      fg = FirstAidTokens.safeTeal;
      icon = Icons.verified_user_outlined;
      label = '일반 응급 안내';
    }

    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
      decoration: BoxDecoration(
        color: bg,
        borderRadius: BorderRadius.circular(FirstAidTokens.radiusPill),
        border: Border.all(color: border),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(icon, size: 14, color: fg),
          const SizedBox(width: 5),
          Text(
            label,
            style: TextStyle(
              fontSize: 11,
              fontWeight: FontWeight.w700,
              color: fg,
            ),
          ),
        ],
      ),
    );
  }
}

/// Figma `BottomPinnedChatInputBar` 구현 (📷 스냅샷 사진 Visual Triage · 텍스트 · 🎙️ Push-to-Talk STT · 전송).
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
          color: FirstAidTokens.emergencyRedSoft,
          border: Border(top: BorderSide(color: FirstAidTokens.emergencyRedBorder)),
        ),
        padding: const EdgeInsets.fromLTRB(12, 10, 12, 10),
        child: Row(
          children: [
            _SmallIconAction(
              key: const ValueKey('ptt_cancel_button'),
              icon: Icons.close_rounded,
              bg: FirstAidTokens.surfaceCard,
              fg: FirstAidTokens.textSecondary,
              tooltip: '녹음 취소',
              onTap: onCancelRecording,
            ),
            const SizedBox(width: 8),
            Expanded(
              child: Container(
                padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 9),
                decoration: BoxDecoration(
                  color: FirstAidTokens.surfaceCard,
                  borderRadius: BorderRadius.circular(20),
                  border: Border.all(color: FirstAidTokens.emergencyRedBorder),
                ),
                child: Row(
                  children: [
                    const Icon(
                      Icons.graphic_eq_rounded,
                      size: 18,
                      color: FirstAidTokens.emergencyRed,
                    ),
                    const SizedBox(width: 7),
                    Expanded(
                      child: Text(
                        '녹음 중 ${_formatDuration(recordingSeconds)} · 완료 시 오른쪽 버튼',
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(
                          fontSize: 12,
                          fontWeight: FontWeight.w700,
                          color: FirstAidTokens.emergencyRed,
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            ),
            const SizedBox(width: 8),
            _SmallIconAction(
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
          border: Border(top: BorderSide(color: FirstAidTokens.borderDefault)),
        ),
        padding: const EdgeInsets.fromLTRB(16, 13, 16, 13),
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
              '음성을 한국어 텍스트로 인식 중입니다...',
              style: TextStyle(
                fontSize: 12.5,
                fontWeight: FontWeight.w600,
                color: FirstAidTokens.brandBlue,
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
        border: Border(top: BorderSide(color: FirstAidTokens.borderDefault)),
      ),
      padding: const EdgeInsets.fromLTRB(12, 8, 12, 10),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (hasPendingPhoto) ...[
            Container(
              key: const ValueKey('pending_photo_preview'),
              margin: const EdgeInsets.only(bottom: 8),
              padding: const EdgeInsets.all(8),
              decoration: BoxDecoration(
                color: FirstAidTokens.brandBlueSoft,
                borderRadius: BorderRadius.circular(12),
                border: Border.all(
                  color: FirstAidTokens.brandBlue.withValues(alpha: 0.35),
                ),
              ),
              child: Row(
                children: [
                  ClipRRect(
                    borderRadius: BorderRadius.circular(8),
                    child: Image.memory(
                      pendingPhotoBytes!,
                      width: 44,
                      height: 44,
                      fit: BoxFit.cover,
                    ),
                  ),
                  const SizedBox(width: 10),
                  const Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          '스냅샷 사진 첨부됨 · 바로 전송 가능',
                          style: TextStyle(
                            fontSize: 12,
                            fontWeight: FontWeight.w700,
                            color: FirstAidTokens.brandBlue,
                          ),
                        ),
                        SizedBox(height: 2),
                        Text(
                          '증상 메모를 적거나 전송 버튼을 누르세요 (서버 미저장)',
                          style: TextStyle(
                            fontSize: 10.5,
                            color: FirstAidTokens.textSecondary,
                          ),
                        ),
                      ],
                    ),
                  ),
                  IconButton(
                    key: const ValueKey('remove_pending_photo_button'),
                    tooltip: '첨부 사진 제거',
                    visualDensity: VisualDensity.compact,
                    onPressed: isBusy ? null : onRemovePendingPhoto,
                    icon: const Icon(
                      Icons.close_rounded,
                      size: 18,
                      color: FirstAidTokens.textSecondary,
                    ),
                  ),
                ],
              ),
            ),
          ],
          Row(
            children: [
              _SmallIconAction(
                key: const ValueKey('photo_camera_button'),
                icon: hasPendingPhoto
                    ? Icons.photo_camera_rounded
                    : Icons.photo_camera_outlined,
                bg: isBusy
                    ? FirstAidTokens.surfaceSubtle
                    : hasPendingPhoto
                        ? FirstAidTokens.brandBlueSoft
                        : FirstAidTokens.surfaceSubtle,
                fg: isBusy
                    ? FirstAidTokens.textMuted
                    : hasPendingPhoto
                        ? FirstAidTokens.brandBlue
                        : FirstAidTokens.textSecondary,
                tooltip: '사진 촬영 / 앨범 선택 (Visual Triage)',
                onTap: isBusy ? null : onCameraTap,
              ),
              const SizedBox(width: 8),
              Expanded(
                child: TextField(
                  controller: controller,
                  enabled: !isBusy,
                  textInputAction: TextInputAction.send,
                  onSubmitted: (_) => onSubmit(),
                  style: const TextStyle(fontSize: 13, color: FirstAidTokens.textPrimary),
                  decoration: InputDecoration(
                    hintText: hasPendingPhoto
                        ? '사진에 대한 설명을 추가하거나 바로 전송...'
                        : hintText,
                    hintStyle: const TextStyle(fontSize: 12, color: FirstAidTokens.textMuted),
                    filled: true,
                    fillColor: FirstAidTokens.surfaceSubtle,
                    isDense: true,
                    contentPadding:
                        const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
                    border: OutlineInputBorder(
                      borderRadius: BorderRadius.circular(20),
                      borderSide: BorderSide.none,
                    ),
                  ),
                ),
              ),
              const SizedBox(width: 8),
              _SmallIconAction(
                key: const ValueKey('ptt_mic_button'),
                icon: Icons.mic_rounded,
                bg: isBusy ? FirstAidTokens.surfaceSubtle : FirstAidTokens.brandBlueSoft,
                fg: isBusy ? FirstAidTokens.textMuted : FirstAidTokens.brandBlue,
                tooltip: '음성 입력 (눌러서 녹음 시작)',
                onTap: isBusy ? null : onMicTap,
              ),
              const SizedBox(width: 8),
              _SmallIconAction(
                key: const ValueKey('chat_send_button'),
                icon: isBusy ? Icons.hourglass_top_rounded : Icons.send_rounded,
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

class _SmallIconAction extends StatelessWidget {
  const _SmallIconAction({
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
        borderRadius: BorderRadius.circular(10),
        child: InkWell(
          borderRadius: BorderRadius.circular(10),
          onTap: onTap,
          child: Padding(
            padding: const EdgeInsets.all(9),
            child: Icon(icon, size: 19, color: fg),
          ),
        ),
      ),
    );
  }
}

/// 마크다운 헤딩(`###`), 볼드(`**...**`), 불릿(`- `)을 깔끔하게 렌더링하는 경량 위젯.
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
        children.add(const SizedBox(height: 6));
        continue;
      }
      final headingMatch = RegExp(r'^#{1,4}\s+(.+)$').firstMatch(line.trim());
      if (headingMatch != null) {
        final headingText = headingMatch.group(1)!.replaceAll('**', '');
        children.add(
          Padding(
            padding: const EdgeInsets.only(top: 6, bottom: 4),
            child: Text(
              headingText,
              style: const TextStyle(
                fontSize: 13.5,
                fontWeight: FontWeight.w700,
                color: FirstAidTokens.textPrimary,
              ),
            ),
          ),
        );
        continue;
      }

      children.add(
        Padding(
          padding: const EdgeInsets.only(bottom: 3),
          child: RichText(
            text: TextSpan(
              style: const TextStyle(
                fontSize: 13,
                height: 1.5,
                fontFamily: FirstAidTokens.fontFamily,
                color: FirstAidTokens.textSecondary,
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
