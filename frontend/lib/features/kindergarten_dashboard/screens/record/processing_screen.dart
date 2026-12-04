import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/screens/record/record_hub_screen.dart';
import 'package:adark_frontend/core/localization/locale_controller.dart';
import 'package:flutter_svg/flutter_svg.dart';

import 'package:file_picker/file_picker.dart';
import 'package:adark_frontend/data/repositories/auth_repository.dart';
import 'package:adark_frontend/data/repositories/teacher_repository.dart';
import 'package:adark_frontend/core/utils/error_helper.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/models.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/theme.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/screens/common/bug_report_sheet.dart';

import 'package:adark_frontend/features/kindergarten_dashboard/screens/record/record_models.dart';

class ProcessingScreen extends StatefulWidget {
  const ProcessingScreen({
    super.key,
    required this.mode,
    required this.onBack,
    required this.onDone,
    this.file,
    this.session,
    this.editedMergedTranscript,
    this.classId = '',
    this.child,
    this.teacherRepository,
  });
  final RecordMode mode;
  final VoidCallback onBack;
  final void Function(VoiceRecord? record, ExtractionData? extraction) onDone;
  final PlatformFile? file;
  final VoiceRecordingSession? session;
  final String? editedMergedTranscript;
  final String classId;
  final Child? child;
  final TeacherRepository? teacherRepository;

  @override
  State<ProcessingScreen> createState() => _ProcessingScreenState();
}

class _ProcessingScreenState extends State<ProcessingScreen> {
  int active = 0;
  String? errorMessage;
  bool isProcessing = false;
  VoiceRecord? uploadedRecord;
  String? completedTranscript;
  late final TeacherRepository repository =
      widget.teacherRepository ?? TeacherRepository();

  List<String> get steps => [
        widget.session != null
            ? 'Đã ghép ${widget.session!.completedCount} bản ghi'
            : 'Đã nhận bản ghi âm',
        'Đang chuyển giọng nói thành văn bản',
        'Đang phân tích & tổng hợp nội dung',
        widget.mode == RecordMode.classroom
            ? 'Đang tách thông tin từng bé'
            : 'Đang lưu nháp & gửi báo cáo',
      ];

  // Kiểm tra nội dung transcript có liên quan đến học sinh / hoạt động lớp học không.
  bool _isRelevantToStudent(String text) {
    if (text.trim().isEmpty) return true; // transcript rỗng → xử lý bình thường
    final lower = text.toLowerCase();
    // Từ khoá liên quan đến học sinh / môi trường mầm non.
    final keywords = [
      'bé',
      'em',
      'con',
      'trẻ',
      'học sinh',
      'cháu',
      'ăn',
      'ngủ',
      'chơi',
      'học',
      'hoạt động',
      'lớp',
      'sức khỏe',
      'tâm trạng',
      'cô',
      'giáo viên',
      'buổi sáng',
      'buổi chiều',
      'hôm nay',
      'ngày',
      'vui',
      'khóc',
      'ngoan',
      'nghịch',
      'tích cực',
      'kể',
      'nói',
      'nhắc',
      'báo cáo',
      'nhật ký',
      'ho',
      'sốt',
      'nhẹ',
      'ốm',
      'bệnh',
      'mệt',
      'khỏe',
      'đau',
      'quấy',
      'khóc',
      'buồn',
      'ngoan',
      'nói',
      'chuyện',
      'kể',
      'đùa',
      'hát',
      'vẽ',
      'chơi',
    ];
    return keywords.any((kw) => lower.contains(kw));
  }

  @override
  void initState() {
    super.initState();
    _start();
  }

  @override
  void dispose() {
    super.dispose();
  }

  Future<void> _start() async {
    if (isProcessing) return;
    setState(() {
      isProcessing = true;
      errorMessage = null;
      active = completedTranscript != null
          ? 2
          : uploadedRecord != null
              ? 1
              : 0;
    });

    final file = widget.file;
    final session = widget.session;
    if (file == null && session == null) {
      setState(() {
        isProcessing = false;
        errorMessage =
            'Không tìm thấy bản ghi âm. Vui lòng quay lại và ghi âm lại.';
      });
      return;
    }

    try {
      final teacherId = AuthRepository.currentUser?.teacherId ??
          session?.teacherId ??
          '';
      if (teacherId.isEmpty && widget.teacherRepository == null) {
        setState(() {
          isProcessing = false;
          errorMessage =
              'Phiên đăng nhập chưa có thông tin giáo viên. Vui lòng đăng nhập lại.';
        });
        return;
      }
      final childId = widget.mode == RecordMode.child ? widget.child?.id : null;

      VoiceRecord? currentRecord = uploadedRecord;
      String? transcript = completedTranscript;

      if (session != null && (currentRecord == null || transcript == null)) {
        setState(() => active = 1);
        final mergeRes = await repository.mergeVoiceSession(
          sessionId: session.sessionId,
          teacherId: teacherId,
          editedTranscript: widget.editedMergedTranscript,
        );
        final repId = mergeRes.representativeVoiceRecordId ??
            (session.clips.isNotEmpty
                ? session.clips.first.voiceRecordId
                : null);
        if (repId == null || repId.isEmpty) {
          throw Exception('Không tìm thấy bản ghi đại diện để phân tích.');
        }
        transcript = mergeRes.mergedTranscript;
        currentRecord = VoiceRecord(
          id: repId,
          status: 'completed',
          editedTranscript: transcript,
        );
        uploadedRecord = currentRecord;
      } else if (currentRecord == null) {
        // 1. Upload audio file to backend / MinIO
        setState(() => active = 0);

        String safeFilePath = '';
        if (!kIsWeb) {
          try {
            safeFilePath = file!.path ?? '';
          } catch (_) {
            safeFilePath = '';
          }
        }

        Uint8List? fileBytes;
        try {
          fileBytes = file!.bytes;
        } catch (_) {}

        if (fileBytes == null && file!.readStream != null) {
          try {
            final chunks = <int>[];
            await for (final chunk in file.readStream!) {
              chunks.addAll(chunk);
            }
            fileBytes = Uint8List.fromList(chunks);
          } catch (_) {}
        }

        currentRecord = await repository.uploadAudio(
          filePath: safeFilePath,
          fileBytes: fileBytes,
          fileName: file!.name,
          classId: widget.classId,
          teacherId: teacherId,
          childId: childId,
        );
        uploadedRecord = currentRecord;
      }

      if (!mounted) return;
      final voiceRecord = currentRecord;

      // 2. Poll for PhoWhisper speech-to-text unless a prior attempt finished it.
      if (transcript == null) {
        setState(() => active = 1);
        for (var attempt = 0; attempt < 60; attempt++) {
          await Future.delayed(const Duration(seconds: 2));
          if (!mounted) return;

          try {
            currentRecord = await repository.getVoiceRecord(
              voiceId: voiceRecord.id,
              teacherId: teacherId,
            );
            uploadedRecord = currentRecord;
          } catch (e) {
            if (attempt >= 58) rethrow;
            continue;
          }

          if (currentRecord.status == 'completed') {
            transcript = currentRecord.effectiveTranscript;
            break;
          } else if (currentRecord.status == 'failed') {
            uploadedRecord = null;
            final errMsg = currentRecord.errorMessage?.trim();
            throw Exception((errMsg != null && errMsg.isNotEmpty)
                ? errMsg
                : 'Quá trình nhận dạng giọng nói thất bại.');
          }
        }

        if (transcript == null && currentRecord?.status != 'completed') {
          throw Exception(
            'Quá trình xử lý âm thanh quá thời gian chờ (hơn 2 phút). Vui lòng thử lại hoặc chọn file âm thanh ngắn hơn.',
          );
        }
      }

      final effectiveTranscript = transcript?.trim() ?? '';
      if (effectiveTranscript.isEmpty) {
        throw Exception(
          'Không nhận diện được nội dung giọng nói từ bản ghi. Vui lòng nói to, rõ ràng hơn hoặc thử lại.',
        );
      }

      if (!mounted) return;
      completedTranscript = effectiveTranscript;

      // 3. Run NLP model extraction
      setState(() => active = 2);
      late final ExtractionData extraction;
      try {
        extraction = await repository.analyzeTranscript(
          voiceId: voiceRecord.id,
          teacherId: teacherId,
          editedTranscript: effectiveTranscript,
        );
      } on TeacherRepositoryException catch (e) {
        // ─── HTTP 400: Backend validation — nội dung không liên quan học sinh ───
        if (e.statusCode == 400) {
          if (!mounted) return;
          setState(() => isProcessing = false);
          final isEn = LocaleController.instance.isEnglish;
          final msg = _formatIrrelevantMessage(e.message, isEn: isEn);
          await _showIrrelevantContentDialog(
            message: msg,
            barrierDismissible: false,
            onRecordAgain: widget.onBack,
          );
          return; // dừng – onBack() đã xử lý navigation
        }
        rethrow;
      } catch (_) {
        rethrow;
      }

      if (!mounted) return;

      // 3b. Kiểm tra transcript có liên quan đến học sinh không.
      final effectiveText = extraction.transcript ?? effectiveTranscript;
      if (!_isRelevantToStudent(effectiveText)) {
        setState(() {
          isProcessing = false;
          errorMessage = null;
        });
        if (!mounted) return;
        final isEn = LocaleController.instance.isEnglish;
        await _showIrrelevantContentDialog(
          message: _formatIrrelevantMessage('', isEn: isEn),
          barrierDismissible: true,
          onRecordAgain: widget.onBack,
          onContinueAnyway: () => widget.onDone(currentRecord, extraction),
        );
        return;
      }

      // 4. Final step
      setState(() => active = 3);
      await Future.delayed(const Duration(milliseconds: 600));

      if (!mounted) return;
      widget.onDone(currentRecord, extraction);
    } catch (e) {
      if (!mounted) return;
      final friendlyMsg = getFriendlyErrorMessage(e);
      setState(() {
        isProcessing = false;
        errorMessage = friendlyMsg;
      });
    }
  }

  String _formatIrrelevantMessage(String raw, {required bool isEn}) {
    final trimmed = raw.trim();
    if (trimmed.isEmpty) {
      return isEn
          ? 'The audio recording does not contain enough student report information. Please check or record again.'
          : 'Bản ghi âm chưa có đủ thông tin báo cáo học sinh. Thầy cô vui lòng kiểm tra hoặc ghi âm lại nhé.';
    }
    if (!isEn && trimmed.toLowerCase().startsWith('transcript ')) {
      return 'Bản ghi âm ${trimmed.substring('transcript '.length)}';
    }
    return trimmed;
  }

  Future<void> _showIrrelevantContentDialog({
    required String message,
    required bool barrierDismissible,
    required VoidCallback onRecordAgain,
    VoidCallback? onContinueAnyway,
  }) {
    final isEn = LocaleController.instance.isEnglish;
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final palette = isDark ? KPalette.gardenVoiceDark : KPalette.gardenVoice;

    return showDialog<void>(
      context: context,
      barrierDismissible: barrierDismissible,
      barrierColor: palette.ink.withValues(alpha: 0.45),
      builder: (_) => GardenVoiceScope(
        child: Builder(
          builder: (dialogContext) {
            final k = dialogContext.k;
            return Dialog(
              backgroundColor: k.surface,
              surfaceTintColor: Colors.transparent,
              insetPadding:
                  const EdgeInsets.symmetric(horizontal: 24, vertical: 24),
              shape: RoundedRectangleBorder(
                borderRadius: BorderRadius.circular(28),
                side: BorderSide(color: k.line),
              ),
              child: SingleChildScrollView(
                padding: const EdgeInsets.fromLTRB(24, 24, 24, 20),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Container(
                      width: 64,
                      height: 64,
                      alignment: Alignment.center,
                      decoration: BoxDecoration(
                        color: k.warnTint.withValues(alpha: 0.55),
                        shape: BoxShape.circle,
                      ),
                      child: Container(
                        width: 48,
                        height: 48,
                        alignment: Alignment.center,
                        decoration: BoxDecoration(
                          color: k.warnTint,
                          shape: BoxShape.circle,
                        ),
                        child: Icon(
                          Icons.warning_amber_rounded,
                          color: k.warn,
                          size: 26,
                        ),
                      ),
                    ),
                    const SizedBox(height: 14),
                    Text(
                      isEn ? 'Irrelevant Content' : 'Nội dung không liên quan',
                      textAlign: TextAlign.center,
                      style: TextStyle(
                        fontSize: 18,
                        fontWeight: FontWeight.w700,
                        color: k.ink,
                      ),
                    ),
                    const SizedBox(height: 8),
                    Text(
                      message,
                      textAlign: TextAlign.center,
                      style: TextStyle(
                        fontSize: 14,
                        height: 1.5,
                        color: k.inkSoft,
                      ),
                    ),
                    const SizedBox(height: 16),
                    Container(
                      padding: const EdgeInsets.all(14),
                      decoration: BoxDecoration(
                        color: k.reviewSurface,
                        border: Border.all(color: k.line),
                        borderRadius: BorderRadius.circular(16),
                      ),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Row(
                            children: [
                              Icon(
                                Icons.lightbulb_outline_rounded,
                                size: 16,
                                color: k.brand,
                              ),
                              const SizedBox(width: 6),
                              Expanded(
                                child: Text(
                                  isEn
                                      ? 'Suggested topics to describe'
                                      : 'Gợi ý nội dung nên mô tả về bé',
                                  style: TextStyle(
                                    fontSize: 12,
                                    fontWeight: FontWeight.w600,
                                    color: k.inkSoft,
                                  ),
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: 10),
                          Row(
                            children: [
                              Expanded(
                                child: _SuggestionTopicChip(
                                  icon: Icons.restaurant_rounded,
                                  label: isEn ? 'Eating' : 'Ăn uống',
                                  backgroundColor: k.foodRowTint,
                                  foregroundColor: k.foodRowText,
                                ),
                              ),
                              const SizedBox(width: 8),
                              Expanded(
                                child: _SuggestionTopicChip(
                                  icon: Icons.bedtime_rounded,
                                  label: isEn ? 'Sleeping' : 'Giấc ngủ',
                                  backgroundColor: k.sleepRowTint,
                                  foregroundColor: k.sleepRowText,
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: 8),
                          Row(
                            children: [
                              Expanded(
                                child: _SuggestionTopicChip(
                                  icon: Icons.sentiment_satisfied_alt_rounded,
                                  label: isEn ? 'Mood' : 'Tâm trạng',
                                  backgroundColor: k.okTint,
                                  foregroundColor: k.ok,
                                ),
                              ),
                              const SizedBox(width: 8),
                              Expanded(
                                child: _SuggestionTopicChip(
                                  icon: Icons.star_outline_rounded,
                                  label: isEn ? 'Activities' : 'Hoạt động',
                                  backgroundColor: k.activityRowTint,
                                  foregroundColor: k.activityRowText,
                                ),
                              ),
                            ],
                          ),
                        ],
                      ),
                    ),
                    const SizedBox(height: 20),
                    if (onContinueAnyway == null)
                      SizedBox(
                        width: double.infinity,
                        height: 48,
                        child: FilledButton.icon(
                          onPressed: () {
                            Navigator.pop(dialogContext);
                            onRecordAgain();
                          },
                          icon: const Icon(Icons.mic_none_rounded, size: 18),
                          label: Text(isEn ? 'Record again' : 'Ghi âm lại'),
                          style: FilledButton.styleFrom(
                            backgroundColor: k.brand,
                            foregroundColor: Colors.white,
                            shape: const StadiumBorder(),
                          ),
                        ),
                      )
                    else
                      Row(
                        children: [
                          Expanded(
                            child: OutlinedButton.icon(
                              onPressed: () {
                                Navigator.pop(dialogContext);
                                onRecordAgain();
                              },
                              icon:
                                  const Icon(Icons.mic_none_rounded, size: 18),
                              label: Text(isEn ? 'Record again' : 'Ghi âm lại'),
                              style: OutlinedButton.styleFrom(
                                minimumSize: const Size(0, 48),
                                foregroundColor: k.brand,
                                side: BorderSide(color: k.lineStrong),
                                shape: const StadiumBorder(),
                              ),
                            ),
                          ),
                          const SizedBox(width: 10),
                          Expanded(
                            child: FilledButton(
                              onPressed: () {
                                Navigator.pop(dialogContext);
                                onContinueAnyway();
                              },
                              style: FilledButton.styleFrom(
                                minimumSize: const Size(0, 48),
                                backgroundColor: k.brand,
                                foregroundColor: Colors.white,
                                shape: const StadiumBorder(),
                              ),
                              child: Text(
                                isEn ? 'Continue anyway' : 'Vẫn tiếp tục',
                              ),
                            ),
                          ),
                        ],
                      ),
                  ],
                ),
              ),
            );
          },
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final progressStep = active == 0
        ? 0
        : active < 3
            ? 1
            : 2;
    return GardenVoiceScope(
      child: Builder(
        builder: (context) {
          final k = context.k;
          if (errorMessage != null) {
            return Scaffold(
              backgroundColor: k.canvas,
              body: SafeArea(
                child: Column(
                  children: [
                    Padding(
                      padding: const EdgeInsets.fromLTRB(20, 16, 20, 0),
                      child: GardenVoiceRecordHeader(
                        title: 'Thông báo sự cố',
                        subtitle: 'Phân tích bản ghi âm',
                        onBack: widget.onBack,
                      ),
                    ),
                    Expanded(
                      child: ListView(
                        padding: const EdgeInsets.fromLTRB(20, 52, 20, 20),
                        children: [
                          Center(
                            child: SvgPicture.asset(
                              'assets/garden_voice/process_error.svg',
                              width: 76,
                              height: 76,
                            ),
                          ),
                          const SizedBox(height: 20),
                          Text('Chưa xử lý được bản ghi âm',
                              textAlign: TextAlign.center,
                              style: TextStyle(
                                  fontSize: 20,
                                  fontWeight: FontWeight.w700,
                                  color: k.ink)),
                          const SizedBox(height: 12),
                          Text(errorMessage!,
                              textAlign: TextAlign.center,
                              style: TextStyle(
                                  fontSize: 14, height: 1.4, color: k.inkSoft)),
                          const SizedBox(height: 20),
                          Container(
                            padding: const EdgeInsets.symmetric(
                                horizontal: 16, vertical: 14),
                            decoration: BoxDecoration(
                              color: const Color(0xFFF9FCFB),
                              border: Border.all(color: k.lineStrong),
                              borderRadius: BorderRadius.circular(16),
                            ),
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                    LocaleController.instance.isEnglish
                                        ? 'You can'
                                        : 'Thầy cô có thể',
                                    style: TextStyle(
                                        fontSize: 14,
                                        fontWeight: FontWeight.w700,
                                        color: k.ink)),
                                const SizedBox(height: 4),
                                Text(
                                  LocaleController.instance.isEnglish
                                      ? 'Try again in a few moments, or go back to select another recording.'
                                      : 'Thử lại sau ít phút, hoặc quay lại để chọn bản ghi khác.',
                                  style:
                                      TextStyle(fontSize: 12, color: k.inkSoft),
                                ),
                              ],
                            ),
                          ),
                        ],
                      ),
                    ),
                    SafeArea(
                      top: false,
                      child: Padding(
                        padding: const EdgeInsets.fromLTRB(20, 8, 20, 16),
                        child: widget.file == null
                            ? SizedBox(
                                width: double.infinity,
                                child: FilledButton(
                                  onPressed: widget.onBack,
                                  style: FilledButton.styleFrom(
                                    backgroundColor: k.brand,
                                    foregroundColor: Colors.white,
                                    minimumSize: const Size(0, 48),
                                    shape: const StadiumBorder(),
                                  ),
                                  child: const Text('Chọn bản ghi'),
                                ),
                              )
                            : Row(
                                children: [
                                  Expanded(
                                    child: OutlinedButton(
                                      onPressed: widget.onBack,
                                      style: OutlinedButton.styleFrom(
                                        minimumSize: const Size(0, 48),
                                        shape: const StadiumBorder(),
                                      ),
                                      child: const Text('Quay lại'),
                                    ),
                                  ),
                                  const SizedBox(width: 10),
                                  Expanded(
                                    child: FilledButton(
                                      onPressed: _start,
                                      style: FilledButton.styleFrom(
                                        backgroundColor: k.brand,
                                        foregroundColor: Colors.white,
                                        minimumSize: const Size(0, 48),
                                        shape: const StadiumBorder(),
                                      ),
                                      child: const Text('Thử lại'),
                                    ),
                                  ),
                                ],
                              ),
                      ),
                    ),
                  ],
                ),
              ),
            );
          }

          final statusText = switch (active) {
            0 => 'Đang tải bản ghi âm lên',
            1 => 'Đang chuyển giọng nói thành văn bản',
            2 => 'Đang phân tích nội dung',
            _ => 'Đang hoàn tất báo cáo',
          };
          return Scaffold(
            backgroundColor: k.canvas,
            body: SafeArea(
              child: Column(
                children: [
                  Padding(
                    padding: const EdgeInsets.fromLTRB(20, 16, 20, 0),
                    child: GardenVoiceRecordHeader(
                      title: 'Đang xử lý',
                      subtitle: 'Phân tích bản ghi âm',
                      onBack: widget.onBack,
                      showProgress: true,
                      progressStep: progressStep,
                    ),
                  ),
                  Expanded(
                    child: ListView(
                      padding: const EdgeInsets.fromLTRB(20, 14, 20, 20),
                      children: [
                        Container(
                          padding: const EdgeInsets.all(16),
                          decoration: BoxDecoration(
                            color: k.reviewSurface,
                            border: Border.all(
                              color: k.lineStrong.withValues(alpha: 0.7),
                            ),
                            borderRadius: BorderRadius.circular(16),
                            boxShadow: const [
                              BoxShadow(
                                color: Color(0x0D212E2B),
                                blurRadius: 16,
                                offset: Offset(0, 4),
                              ),
                            ],
                          ),
                          child: Row(
                            children: [
                              Container(
                                width: 56,
                                height: 56,
                                alignment: Alignment.center,
                                decoration: BoxDecoration(
                                  color: k.brandTint,
                                  shape: BoxShape.circle,
                                ),
                                child: isProcessing
                                    ? Stack(
                                        alignment: Alignment.center,
                                        children: [
                                          SizedBox(
                                            width: 44,
                                            height: 44,
                                            child: CircularProgressIndicator(
                                              strokeWidth: 3.5,
                                              color: k.brand,
                                              backgroundColor: k.inputBorder,
                                            ),
                                          ),
                                          Icon(
                                            Icons.auto_awesome_rounded,
                                            size: 16,
                                            color: k.brand,
                                          ),
                                        ],
                                      )
                                    : Container(
                                        width: 44,
                                        height: 44,
                                        alignment: Alignment.center,
                                        decoration: BoxDecoration(
                                          shape: BoxShape.circle,
                                          border: Border.all(
                                            color: k.lineStrong,
                                            width: 3,
                                          ),
                                        ),
                                        child: Icon(
                                          Icons.pause_rounded,
                                          size: 18,
                                          color: k.brand,
                                        ),
                                      ),
                              ),
                              const SizedBox(width: 14),
                              Expanded(
                                child: Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: [
                                    Text(
                                      statusText,
                                      style: TextStyle(
                                        fontSize: 15,
                                        fontWeight: FontWeight.w700,
                                        color: k.ink,
                                      ),
                                    ),
                                    const SizedBox(height: 4),
                                    Text(
                                      'Hệ thống AI đang trích xuất thông tin từng bé từ bản ghi.',
                                      style: TextStyle(
                                        fontSize: 13,
                                        height: 1.45,
                                        color: k.inkSoft,
                                      ),
                                    ),
                                  ],
                                ),
                              ),
                            ],
                          ),
                        ),
                        const SizedBox(height: 14),
                        Container(
                          padding: const EdgeInsets.all(16),
                          decoration: BoxDecoration(
                            color: k.surface,
                            border: Border.all(color: k.line),
                            borderRadius: BorderRadius.circular(16),
                            boxShadow: const [
                              BoxShadow(
                                color: Color(0x0A102737),
                                blurRadius: 14,
                                offset: Offset(0, 4),
                              ),
                            ],
                          ),
                          child: Column(
                            children: [
                              for (var index = 0;
                                  index < steps.length;
                                  index++)
                                Row(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: [
                                    SizedBox(
                                      width: 24,
                                      child: Column(
                                        children: [
                                          Container(
                                            width: 24,
                                            height: 24,
                                            alignment: Alignment.center,
                                            decoration: BoxDecoration(
                                              color: index < active
                                                  ? k.ok
                                                  : index == active
                                                      ? k.brandTint
                                                      : k.surfaceSunken,
                                              shape: BoxShape.circle,
                                              border: index == active
                                                  ? Border.all(
                                                      color: k.brand,
                                                      width: 2,
                                                    )
                                                  : index > active
                                                      ? Border.all(
                                                          color: k.line,
                                                          width: 1,
                                                        )
                                                      : null,
                                            ),
                                            child: index < active
                                                ? const Icon(
                                                    Icons.check_rounded,
                                                    size: 14,
                                                    color: Colors.white,
                                                  )
                                                : index == active
                                                    ? Container(
                                                        width: 10,
                                                        height: 10,
                                                        decoration:
                                                            BoxDecoration(
                                                          color: k.brand,
                                                          shape:
                                                              BoxShape.circle,
                                                        ),
                                                      )
                                                    : Container(
                                                        width: 8,
                                                        height: 8,
                                                        decoration:
                                                            BoxDecoration(
                                                          color: k.lineStrong,
                                                          shape:
                                                              BoxShape.circle,
                                                        ),
                                                      ),
                                          ),
                                          if (index < steps.length - 1)
                                            Container(
                                              width: 2,
                                              height: 22,
                                              margin:
                                                  const EdgeInsets.symmetric(
                                                vertical: 4,
                                              ),
                                              color: index < active
                                                  ? k.ok.withValues(alpha: 0.35)
                                                  : index == active
                                                      ? k.brand.withValues(
                                                          alpha: 0.45,
                                                        )
                                                      : k.line,
                                            ),
                                        ],
                                      ),
                                    ),
                                    const SizedBox(width: 12),
                                    Expanded(
                                      child: Padding(
                                        padding: const EdgeInsets.only(top: 2),
                                        child: Row(
                                          children: [
                                            Expanded(
                                              child: Text(
                                                steps[index],
                                                style: TextStyle(
                                                  fontSize: 13,
                                                  fontWeight: index == active
                                                      ? FontWeight.w700
                                                      : index < active
                                                          ? FontWeight.w600
                                                          : FontWeight.w500,
                                                  color: index <= active
                                                      ? k.ink
                                                      : k.inkSoft,
                                                ),
                                              ),
                                            ),
                                            const SizedBox(width: 8),
                                            if (index < active)
                                              Container(
                                                padding:
                                                    const EdgeInsets.symmetric(
                                                  horizontal: 8,
                                                  vertical: 2,
                                                ),
                                                decoration: BoxDecoration(
                                                  color: k.okTint,
                                                  borderRadius:
                                                      BorderRadius.circular(
                                                          999),
                                                ),
                                                child: Text(
                                                  'Xong',
                                                  style: TextStyle(
                                                    fontSize: 12,
                                                    fontWeight: FontWeight.w600,
                                                    color: k.ok,
                                                  ),
                                                ),
                                              )
                                            else if (index == active)
                                              Container(
                                                padding:
                                                    const EdgeInsets.symmetric(
                                                  horizontal: 8,
                                                  vertical: 2,
                                                ),
                                                decoration: BoxDecoration(
                                                  color: k.brandTint,
                                                  borderRadius:
                                                      BorderRadius.circular(
                                                          999),
                                                ),
                                                child: Text(
                                                  'Đang chạy',
                                                  style: TextStyle(
                                                    fontSize: 12,
                                                    fontWeight: FontWeight.w700,
                                                    color: k.brand,
                                                  ),
                                                ),
                                              )
                                            else
                                              Text(
                                                'Chờ',
                                                style: TextStyle(
                                                  fontSize: 12,
                                                  fontWeight: FontWeight.w500,
                                                  color: k.inkSoft,
                                                ),
                                              ),
                                          ],
                                        ),
                                      ),
                                    ),
                                  ],
                                ),
                            ],
                          ),
                        ),
                        const SizedBox(height: 12),
                        Container(
                          padding: const EdgeInsets.symmetric(
                            horizontal: 14,
                            vertical: 12,
                          ),
                          decoration: BoxDecoration(
                            color: k.brandTint.withValues(alpha: 0.8),
                            border: Border.all(color: k.lineStrong),
                            borderRadius: BorderRadius.circular(16),
                          ),
                          child: Row(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Icon(
                                Icons.info_outline_rounded,
                                color: k.brand,
                                size: 20,
                              ),
                              const SizedBox(width: 10),
                              Expanded(
                                child: Text(
                                  widget.file == null
                                      ? 'Vui lòng giữ màn hình này mở cho đến khi quá trình phân tích hoàn tất.'
                                      : 'Đang xử lý file "${widget.file!.name}". Vui lòng giữ màn hình này mở cho đến khi hoàn tất.',
                                  style: TextStyle(
                                    fontSize: 13,
                                    height: 1.45,
                                    color: k.ink,
                                  ),
                                ),
                              ),
                            ],
                          ),
                        ),
                      ],
                    ),
                  ),
                  Container(
                    decoration: BoxDecoration(
                      color: k.canvas,
                      border: Border(
                        top: BorderSide(color: k.line.withValues(alpha: 0.7)),
                      ),
                    ),
                    child: SafeArea(
                      top: false,
                      child: Padding(
                        padding: const EdgeInsets.fromLTRB(20, 8, 20, 16),
                        child: Row(
                          children: [
                            Expanded(
                              flex: 13,
                              child: OutlinedButton(
                                onPressed: () =>
                                    showBugReportBottomSheet(context),
                                style: OutlinedButton.styleFrom(
                                  foregroundColor: k.brand,
                                  side: BorderSide(color: k.line),
                                  minimumSize: const Size(0, 48),
                                  shape: const StadiumBorder(),
                                ),
                                child: const Text('Sự cố'),
                              ),
                            ),
                            const SizedBox(width: 10),
                            Expanded(
                              flex: 21,
                              child: FilledButton(
                                onPressed: widget.onBack,
                                style: FilledButton.styleFrom(
                                  backgroundColor: k.brand,
                                  foregroundColor: Colors.white,
                                  minimumSize: const Size(0, 48),
                                  shape: const StadiumBorder(),
                                ),
                                child: const Text('Xem lại'),
                              ),
                            ),
                          ],
                        ),
                      ),
                    ),
                  ),
                ],
              ),
            ),
          );
        },
      ),
    );
  }
}

class _SuggestionTopicChip extends StatelessWidget {
  const _SuggestionTopicChip({
    required this.icon,
    required this.label,
    required this.backgroundColor,
    required this.foregroundColor,
  });

  final IconData icon;
  final String label;
  final Color backgroundColor;
  final Color foregroundColor;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
      decoration: BoxDecoration(
        color: backgroundColor,
        borderRadius: BorderRadius.circular(12),
      ),
      child: Row(
        children: [
          Icon(icon, size: 16, color: foregroundColor),
          const SizedBox(width: 8),
          Expanded(
            child: Text(
              label,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(
                fontSize: 12,
                fontWeight: FontWeight.w600,
                color: foregroundColor,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

