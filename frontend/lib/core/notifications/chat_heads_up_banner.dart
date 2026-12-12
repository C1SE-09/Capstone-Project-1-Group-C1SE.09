import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

/// Banner thông báo tin nhắn chat nổi từ mép trên màn hình kiểu Messenger.
class ChatHeadsUpBanner {
  ChatHeadsUpBanner._();

  static OverlayEntry? _activeEntry;

  static void dismissCurrent() {
    _activeEntry?.remove();
    _activeEntry = null;
  }

  static void show(
    OverlayState overlay, {
    required String senderName,
    required String childName,
    required String preview,
    required String messageType,
    required bool isForTeacher,
    required VoidCallback onTap,
    Duration duration = const Duration(milliseconds: 4500),
  }) {
    dismissCurrent();
    HapticFeedback.mediumImpact();

    late OverlayEntry entry;
    entry = OverlayEntry(
      builder: (_) => _ChatHeadsUpBannerWidget(
        senderName: senderName,
        childName: childName,
        preview: preview,
        messageType: messageType,
        isForTeacher: isForTeacher,
        duration: duration,
        onDismiss: () {
          if (_activeEntry == entry) {
            entry.remove();
            _activeEntry = null;
          }
        },
        onTap: () {
          if (_activeEntry == entry) {
            entry.remove();
            _activeEntry = null;
          }
          onTap();
        },
      ),
    );
    _activeEntry = entry;
    overlay.insert(entry);
  }
}

class _ChatHeadsUpBannerWidget extends StatefulWidget {
  const _ChatHeadsUpBannerWidget({
    required this.senderName,
    required this.childName,
    required this.preview,
    required this.messageType,
    required this.isForTeacher,
    required this.duration,
    required this.onDismiss,
    required this.onTap,
  });

  final String senderName;
  final String childName;
  final String preview;
  final String messageType;
  final bool isForTeacher;
  final Duration duration;
  final VoidCallback onDismiss;
  final VoidCallback onTap;

  @override
  State<_ChatHeadsUpBannerWidget> createState() =>
      _ChatHeadsUpBannerWidgetState();
}

class _ChatHeadsUpBannerWidgetState extends State<_ChatHeadsUpBannerWidget>
    with SingleTickerProviderStateMixin {
  late final AnimationController _controller = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 260),
    reverseDuration: const Duration(milliseconds: 200),
  );
  late final Animation<Offset> _slide = Tween<Offset>(
    begin: const Offset(0, -1.15),
    end: Offset.zero,
  ).animate(CurvedAnimation(parent: _controller, curve: Curves.easeOutCubic));

  Timer? _autoHideTimer;
  bool _closing = false;

  @override
  void initState() {
    super.initState();
    _controller.forward();
    _autoHideTimer = Timer(widget.duration, _animateDismiss);
  }

  Future<void> _animateDismiss() async {
    if (_closing || !mounted) return;
    _closing = true;
    _autoHideTimer?.cancel();
    await _controller.reverse();
    if (mounted) {
      widget.onDismiss();
    }
  }

  @override
  void dispose() {
    _autoHideTimer?.cancel();
    _controller.dispose();
    super.dispose();
  }

  String _avatarInitial() {
    final clean = widget.senderName.trim();
    if (clean.isEmpty) return widget.isForTeacher ? 'P' : 'G';
    return clean.substring(0, 1).toUpperCase();
  }

  IconData? _typeBadgeIcon() {
    return switch (widget.messageType) {
      'image' => Icons.image_rounded,
      'audio' => Icons.mic_rounded,
      _ => null,
    };
  }

  @override
  Widget build(BuildContext context) {
    final mediaPadding = MediaQuery.paddingOf(context);
    final accent = widget.isForTeacher
        ? const Color(0xFF087F70)
        : const Color(0xFF1877F2);
    final badgeIcon = _typeBadgeIcon();

    return Positioned(
      top: mediaPadding.top + 8,
      left: 12,
      right: 12,
      child: Material(
        color: Colors.transparent,
        child: SlideTransition(
          position: _slide,
          child: Dismissible(
            key: const ValueKey('chat-heads-up-dismissible'),
            direction: DismissDirection.up,
            onDismissed: (_) {
              _autoHideTimer?.cancel();
              widget.onDismiss();
            },
            child: GestureDetector(
              key: const ValueKey('chat-heads-up-banner'),
              onTap: () {
                _autoHideTimer?.cancel();
                widget.onTap();
              },
              child: Container(
                padding: const EdgeInsets.symmetric(
                  horizontal: 14,
                  vertical: 12,
                ),
                decoration: BoxDecoration(
                  color: Colors.white,
                  borderRadius: BorderRadius.circular(18),
                  border: Border.all(
                    color: accent.withValues(alpha: 0.18),
                    width: 1,
                  ),
                  boxShadow: [
                    BoxShadow(
                      color: Colors.black.withValues(alpha: 0.16),
                      blurRadius: 20,
                      offset: const Offset(0, 6),
                    ),
                  ],
                ),
                child: Row(
                  children: [
                    Stack(
                      clipBehavior: Clip.none,
                      children: [
                        CircleAvatar(
                          radius: 22,
                          backgroundColor: accent.withValues(alpha: 0.12),
                          child: Text(
                            _avatarInitial(),
                            style: TextStyle(
                              color: accent,
                              fontWeight: FontWeight.w800,
                              fontSize: 17,
                            ),
                          ),
                        ),
                        Positioned(
                          right: -2,
                          bottom: -2,
                          child: Container(
                            width: 18,
                            height: 18,
                            decoration: BoxDecoration(
                              color: accent,
                              shape: BoxShape.circle,
                              border: Border.all(color: Colors.white, width: 2),
                            ),
                            child: Icon(
                              badgeIcon ?? Icons.chat_bubble_rounded,
                              size: 9.5,
                              color: Colors.white,
                            ),
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(width: 12),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          Row(
                            children: [
                              Expanded(
                                child: Text(
                                  widget.senderName,
                                  maxLines: 1,
                                  overflow: TextOverflow.ellipsis,
                                  style: const TextStyle(
                                    fontSize: 14,
                                    fontWeight: FontWeight.w800,
                                    color: Color(0xFF102737),
                                  ),
                                ),
                              ),
                              const SizedBox(width: 6),
                              Text(
                                'Vừa xong',
                                style: TextStyle(
                                  fontSize: 11,
                                  fontWeight: FontWeight.w600,
                                  color: accent,
                                ),
                              ),
                            ],
                          ),
                          if (widget.childName.trim().isNotEmpty) ...[
                            const SizedBox(height: 1),
                            Text(
                              'Bé ${widget.childName}',
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: const TextStyle(
                                fontSize: 11.5,
                                fontWeight: FontWeight.w600,
                                color: Color(0xFF65727D),
                              ),
                            ),
                          ],
                          const SizedBox(height: 3),
                          Text(
                            widget.preview,
                            maxLines: 2,
                            overflow: TextOverflow.ellipsis,
                            style: const TextStyle(
                              fontSize: 13,
                              height: 1.3,
                              color: Color(0xFF2B3E4D),
                            ),
                          ),
                        ],
                      ),
                    ),
                    const SizedBox(width: 6),
                    IconButton(
                      onPressed: _animateDismiss,
                      icon: const Icon(
                        Icons.close_rounded,
                        size: 18,
                        color: Color(0xFF8C9BA5),
                      ),
                      padding: EdgeInsets.zero,
                      constraints: const BoxConstraints.tightFor(
                        width: 28,
                        height: 28,
                      ),
                      tooltip: 'Đóng',
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

