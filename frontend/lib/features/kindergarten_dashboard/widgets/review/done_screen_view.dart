import 'dart:typed_data';
import 'package:flutter/material.dart';
import 'package:flutter_svg/flutter_svg.dart';
import 'package:just_audio/just_audio.dart';
import 'package:adark_frontend/core/localization/locale_controller.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/theme.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/widgets/review/audio_player_card.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/widgets/review/review_common_widgets.dart';

class DoneScreenView extends StatefulWidget {
  const DoneScreenView({
    super.key,
    required this.parentReportsCount,
    required this.healthRecordsCount,
    required this.recordingTime,
    required this.onBack,
    this.recordedBytes,
    this.recordedClips,
  });

  final int parentReportsCount;
  final int healthRecordsCount;
  final String recordingTime;
  final VoidCallback onBack;

  /// Bytes ghi âm local (ưu tiên nếu có)
  final Uint8List? recordedBytes;
  final List<Uint8List>? recordedClips;

  @override
  State<DoneScreenView> createState() => _DoneScreenViewState();
}

class _DoneScreenViewState extends State<DoneScreenView> {
  AudioPlayer? _player;
  bool _isPlaying = false;
  bool _isLoading = false;
  int _activeClipIndex = 0;
  bool _showAllClips = false;
  final Map<int, Duration> _clipDurations = <int, Duration>{};

  List<Uint8List> get _effectiveClips {
    final clips = widget.recordedClips
        ?.where((bytes) => bytes.isNotEmpty)
        .toList(growable: false);
    if (clips != null && clips.isNotEmpty) return clips;
    if (widget.recordedBytes != null && widget.recordedBytes!.isNotEmpty) {
      return [widget.recordedBytes!];
    }
    return const [];
  }

  @override
  void initState() {
    super.initState();
    _initPlayer();
  }

  Future<void> _initPlayer() async {
    final clips = _effectiveClips;
    if (clips.isEmpty) return;

    final player = AudioPlayer();
    _player = player;

    player.playerStateStream.listen((state) {
      if (!mounted) return;
      setState(() {
        _isPlaying = state.playing;
        if (state.processingState == ProcessingState.completed) {
          _isPlaying = false;
          player.seek(Duration.zero);
          player.pause();
        }
      });
    });
    player.durationStream.listen((dur) {
      if (!mounted) return;
      setState(() {
        _clipDurations[_activeClipIndex] = dur ?? Duration.zero;
      });
    });

    try {
      setState(() => _isLoading = true);
      await player.setAudioSource(BytesAudioSource(clips.first));
    } catch (e) {
      debugPrint('Audio player init error: $e');
    } finally {
      if (mounted) setState(() => _isLoading = false);
    }
  }

  @override
  void dispose() {
    _player?.dispose();
    super.dispose();
  }

  Future<void> _togglePlayClip(int index) async {
    final player = _player;
    final clips = _effectiveClips;
    if (player == null || index < 0 || index >= clips.length) return;
    if (index == _activeClipIndex) {
      if (_isPlaying) {
        await player.pause();
      } else {
        await player.play();
      }
      return;
    }

    try {
      setState(() {
        _activeClipIndex = index;
        _isPlaying = false;
        _isLoading = true;
      });
      await player.stop();
      await player.setAudioSource(BytesAudioSource(clips[index]));
      if (!mounted) return;
      setState(() => _isLoading = false);
      await player.play();
    } catch (e) {
      debugPrint('Audio player switch clip error: $e');
      if (mounted) setState(() => _isLoading = false);
    }
  }

  String _formatDuration(Duration d) {
    final m = d.inMinutes.remainder(60).toString().padLeft(2, '0');
    final s = d.inSeconds.remainder(60).toString().padLeft(2, '0');
    return '$m:$s';
  }

  @override
  Widget build(BuildContext context) {
    final clips = _effectiveClips;
    final hasAudio = _player != null && clips.isNotEmpty;
    final isEn = LocaleController.instance.isEnglish;
    return Scaffold(
      body: ListView(
        padding: const EdgeInsets.fromLTRB(20, 58, 20, 24),
        children: [
          SizedBox(
            height: 90,
            child: Center(
              child: SvgPicture.asset('assets/garden_voice/report_mascot.svg'),
            ),
          ),
          const SizedBox(height: 16),
          Text(
            context.l10n?.sttSubmittedSuccess ?? 'Đã gửi thành công.',
            textAlign: TextAlign.center,
            style: TextStyle(
                fontSize: 24,
                height: 1.4,
                fontWeight: FontWeight.w700,
                color: context.k.ink),
          ),
          const SizedBox(height: 16),
          Text(
            context.l10n?.sttNoNeedToReenter ??
                'Không phải nhập lại ở đâu cả. Báo cáo đã được gửi tới phụ huynh.',
            textAlign: TextAlign.center,
            style:
                TextStyle(fontSize: 12, height: 1.4, color: context.k.inkSoft),
          ),
          const SizedBox(height: 16),
          SurfaceBox(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                _summaryRow(
                  context,
                  widget.parentReportsCount,
                  context.l10n?.sttParentReportsLabel ??
                      'phiếu liên lạc cho phụ huynh',
                ),
                if (widget.healthRecordsCount > 0) ...[
                  const SizedBox(height: 12),
                  _summaryRow(
                    context,
                    widget.healthRecordsCount,
                    context.l10n?.sttHealthRecordsLabel ??
                        'ghi nhận vào sổ sức khỏe',
                  ),
                ],
              ],
            ),
          ),
          const SizedBox(height: 14),
          SurfaceBox(
            borderColor: Colors.transparent,
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
            child: Text(
              context.l10n?.sttReportsSummary(
                    widget.parentReportsCount,
                    widget.healthRecordsCount,
                    widget.recordingTime,
                  ) ??
                  '${widget.parentReportsCount} phụ huynh nhận phiếu. Sổ sức khỏe có ${widget.healthRecordsCount} dòng mới. Tất cả đến từ ghi âm lúc ${widget.recordingTime}.',
              style: TextStyle(
                  fontSize: 12, height: 1.4, color: context.k.inkSoft),
            ),
          ),
          // ── Audio player ──────────────────────────────────────────────────
          if (hasAudio) ...[
            for (var i = 0; i < (_showAllClips ? clips.length : 1); i++) ...[
              const SizedBox(height: 12),
              InkWell(
                onTap: () => _togglePlayClip(i),
                borderRadius: BorderRadius.circular(16),
                child: Container(
                  decoration: BoxDecoration(
                    color: const Color(0xFFF9FCFB),
                    borderRadius: BorderRadius.circular(16),
                    border:
                        Border(bottom: BorderSide(color: context.k.lineStrong)),
                    boxShadow: const [
                      BoxShadow(
                          color: Color(0x0E212E2B),
                          blurRadius: 16,
                          offset: Offset(0, 4)),
                    ],
                  ),
                  padding:
                      const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
                  child: Row(
                    children: [
                      Container(
                        width: 36,
                        height: 36,
                        decoration: BoxDecoration(
                            color: context.k.brand, shape: BoxShape.circle),
                        child: (_isLoading && _activeClipIndex == i)
                            ? const Padding(
                                padding: EdgeInsets.all(10),
                                child: CircularProgressIndicator(
                                    strokeWidth: 2, color: Colors.white),
                              )
                            : (_isPlaying && _activeClipIndex == i)
                                ? const Icon(Icons.pause_rounded,
                                    color: Colors.white, size: 20)
                                : SvgPicture.asset(
                                    'assets/garden_voice/done_replay.svg'),
                      ),
                      const SizedBox(width: 12),
                      Text(
                        clips.length > 1
                            ? (isEn
                                ? 'Replay clip ${i + 1}'
                                : 'Nghe lại đoạn ${i + 1}')
                            : (context.l10n?.sttListenAgain ??
                                'Nghe lại bản ghi'),
                        style: TextStyle(fontSize: 14, color: context.k.ink),
                      ),
                      const Spacer(),
                      Text(
                        _formatDuration(_clipDurations[i] ?? Duration.zero),
                        style: TextStyle(fontSize: 12, color: context.k.inkSoft),
                      ),
                    ],
                  ),
                ),
              ),
            ],
            if (clips.length > 1)
              Align(
                alignment: Alignment.centerLeft,
                child: Padding(
                  padding: const EdgeInsets.only(top: 4),
                  child: TextButton.icon(
                    key: const ValueKey('done-audio-clips-toggle'),
                    onPressed: () =>
                        setState(() => _showAllClips = !_showAllClips),
                    icon: Icon(
                      _showAllClips
                          ? Icons.keyboard_arrow_up_rounded
                          : Icons.keyboard_arrow_down_rounded,
                      size: 18,
                      color: context.k.brand,
                    ),
                    label: Text(
                      _showAllClips
                          ? (isEn ? 'Collapse' : 'Thu gọn')
                          : (isEn
                              ? 'Show more (${clips.length - 1} more ${clips.length - 1 == 1 ? 'clip' : 'clips'})'
                              : 'Xem thêm (${clips.length - 1} đoạn khác)'),
                      style: TextStyle(
                        fontSize: 12,
                        fontWeight: FontWeight.w600,
                        color: context.k.brand,
                      ),
                    ),
                    style: TextButton.styleFrom(
                      padding: const EdgeInsets.symmetric(
                          horizontal: 8, vertical: 4),
                      visualDensity: VisualDensity.compact,
                    ),
                  ),
                ),
              ),
          ],
          const SizedBox(height: 16),
          FilledButton(
            onPressed: widget.onBack,
            style: FilledButton.styleFrom(
              backgroundColor: context.k.brand,
              foregroundColor: Colors.white,
              minimumSize: const Size(double.infinity, 48),
              shape: const StadiumBorder(),
            ),
            child: Text(
              context.l10n?.sttBackToClassOverview ?? 'Về tổng quan lớp',
            ),
          ),
        ],
      ),
    );
  }

  Widget _summaryRow(BuildContext context, int count, String label) {
    return Row(
      children: [
        Text('$count',
            style: TextStyle(
                fontSize: 20,
                height: 1.4,
                fontWeight: FontWeight.w700,
                color: context.k.brand)),
        const SizedBox(width: 12),
        Expanded(
          child:
              Text(label, style: TextStyle(fontSize: 14, color: context.k.ink)),
        ),
      ],
    );
  }
}
