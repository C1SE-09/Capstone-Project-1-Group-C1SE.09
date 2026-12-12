// Thẻ22: mở/thu gọn, nội dung và ETA thật; không coi báo trễ là check-in.
import 'package:adark_frontend/core/localization/locale_controller.dart';
import 'package:adark_frontend/core/utils/phone_utils.dart';
import 'package:adark_frontend/domain/entities/leave_request.dart';
import 'package:flutter/material.dart';
import 'package:url_launcher/url_launcher.dart';

import 'package:adark_frontend/features/kindergarten_dashboard/widgets/garden_voice_cards.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/screens/parent/requests/parent_requests_widgets.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/theme.dart';

class LeaveRequestCard extends StatefulWidget {
  const LeaveRequestCard(
      {super.key,
      required this.item,
      required this.onApprove,
      this.onAttachment,
      this.processing = false,
      this.initiallyExpanded = true,
      this.className});
  final LeaveRequestEntity item;
  final ValueChanged<String?> onApprove;
  final VoidCallback? onAttachment;
  final bool processing, initiallyExpanded;
  final String? className;
  @override
  State<LeaveRequestCard> createState() => _LeaveRequestCardState();
}

class _LeaveRequestCardState extends State<LeaveRequestCard> {
  late bool _open = widget.initiallyExpanded;
  final TextEditingController _noteController = TextEditingController();

  @override
  void dispose() {
    _noteController.dispose();
    super.dispose();
  }
  Future<void> _call() async {
    final uri = phoneCallUri(widget.item.contactPhone);
    if (uri == null) return;
    try {
      if (await launchUrl(uri, mode: LaunchMode.externalApplication)) return;
    } catch (_) {/* Giữ thông tin liên hệ trên thẻ để giáo viên thử lại. */}
    if (mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text(context.l10n?.cannotOpenPhoneApp ?? 'Không mở được ứng dụng gọi điện.')));
    }
  }

  @override
  Widget build(BuildContext context) {
    final item = widget.item, k = context.k;
    final l10n = context.l10n;
    final isEn = Localizations.localeOf(context).languageCode == 'en';
    final pending = item.status == LeaveStatus.pending;
    final late = item.requestType == LeaveRequestType.lateArrival;
    final name = item.childName ?? (l10n?.student ?? 'Chưa có tên học sinh');
    final words = name
        .trim()
        .split(RegExp(r'\s+'))
        .where((word) => word.isNotEmpty)
        .toList();
    final initials = words.reversed
        .take(2)
        .toList()
        .reversed
        .map((word) => String.fromCharCode(word.runes.first))
        .join()
        .toUpperCase();
    return MedicationCard(
        child:
            Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Semantics(
          button: true,
          expanded: _open,
          label: l10n?.leaveRequestDetailOf(name) ?? 'Chi tiết đơn của $name',
          child: InkWell(
              onTap: () => setState(() {
                    _open = !_open;
                  }),
              child: Padding(
                  padding: const EdgeInsets.symmetric(vertical: 2),
                  child: Row(children: [
                    CircleAvatar(
                        radius: 21,
                        backgroundColor: late ? k.warnTint : k.brandTint,
                        backgroundImage: item.childAvatarUrl == null
                            ? null
                            : NetworkImage(item.childAvatarUrl!),
                        child: item.childAvatarUrl == null
                            ? Text(initials,
                                style: TextStyle(
                                    fontSize: 12.5,
                                    fontWeight: FontWeight.w700,
                                    color: late ? k.warnDeep : k.brand))
                            : null),
                    const SizedBox(width: 10),
                    Expanded(
                        child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                          Text(name,
                              style: const TextStyle(
                                  fontSize: 14, fontWeight: FontWeight.w700)),
                          Text(
                              late
                                  ? (isEn
                                      ? 'Late arrival ${requestDate(item.fromDate)} · expected at ${item.expectedArrivalTime?.split(':').take(2).join(':') ?? (l10n?.notUpdated ?? 'not updated')}'
                                      : 'Báo đi trễ ${requestDate(item.fromDate)} · dự kiến đến ${item.expectedArrivalTime?.split(':').take(2).join(':') ?? (l10n?.notUpdated ?? 'chưa cập nhật')}')
                                  : (isEn
                                      ? '${widget.className == null ? '' : '${widget.className} · '}Leave ${item.totalDays} day${item.totalDays == 1 ? '' : 's'} · sent ${requestTimestamp(item.createdAt).split(', ').last}'
                                      : '${widget.className == null ? '' : '${widget.className} · '}Nghỉ ${item.totalDays} ngày · gửi ${requestTimestamp(item.createdAt).split(', ').last}'),
                              style: TextStyle(fontSize: 11, color: k.inkSoft)),
                        ])),
                    const SizedBox(width: 8),
                    Flexible(
                        flex: MediaQuery.textScalerOf(context).scale(1) > 1.3
                            ? 1
                            : 0,
                        child: Column(
                            crossAxisAlignment: CrossAxisAlignment.end,
                            children: [
                              MedicationBadge(late ? (l10n?.statusLate ?? 'Đi trễ') : (l10n?.filterLeaveRequests ?? 'Xin nghỉ'),
                                  tone: late
                                      ? MedicationTone.warn
                                      : MedicationTone.brand),
                              if (!pending) ...[
                                const SizedBox(height: 4),
                                ParentRequestStatus(item.status)
                              ],
                            ])),
                    if (!_open) ...[
                      const SizedBox(width: 4),
                      Icon(Icons.chevron_right, size: 18, color: k.inkFaint),
                    ],
                  ])))),
      if (_open) ...[
        const SizedBox(height: 10),
        ParentRequestInfo(
            l10n?.dayTab ?? 'Ngày',
            Text(
                late
                    ? (isEn
                        ? '${requestDate(item.fromDate)} · Expected at ${item.expectedArrivalTime?.split(':').take(2).join(':') ?? (l10n?.notUpdated ?? 'Not updated')}'
                        : '${requestDate(item.fromDate)} · Dự kiến đến ${item.expectedArrivalTime?.split(':').take(2).join(':') ?? (l10n?.notUpdated ?? 'Chưa cập nhật')}')
                    : requestRange(item),
                style: const TextStyle(
                    fontWeight: FontWeight.w600, fontSize: 12))),
        ParentRequestInfo(late ? (l10n?.lateArrivalReasonLabel ?? 'Lý do đi trễ:') : (l10n?.leaveReasonLabel ?? 'Lý do xin nghỉ:'),
            Text(item.reason, style: const TextStyle(fontSize: 12))),
        if (item.attachmentUrl != null)
          ParentRequestInfo(
              l10n?.attachmentLabel ?? 'Đính kèm',
              TextButton(
                  onPressed: widget.onAttachment,
                  child: Text(l10n?.viewAttachment ?? 'Xem ảnh đính kèm',
                      style: const TextStyle(fontSize: 12)))),
        ParentRequestInfo(
            l10n?.contactPhoneLabel ?? 'SĐT liên hệ',
            TextButton(
                onPressed:
                    phoneCallUri(item.contactPhone) == null ? null : _call,
                child: Text(maskedPhone(item.contactPhone),
                    style: const TextStyle(fontSize: 12)))),
        if (item.teacherNote?.isNotEmpty == true)
          Padding(
              padding: const EdgeInsets.only(top: 6),
              child: Container(
                  width: double.infinity,
                  padding:
                      const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
                  decoration: BoxDecoration(
                      color: k.brandTint,
                      borderRadius: BorderRadius.circular(10)),
                  child: Text('Ghi chú của giáo viên: ${item.teacherNote}',
                      style: TextStyle(fontSize: 12, color: k.ink)))),
        if (pending) ...[
          const SizedBox(height: 10),
          TextField(
            controller: _noteController,
            enabled: !widget.processing,
            maxLines: 2,
            maxLength: 500,
            decoration: InputDecoration(
              hintText: 'Ghi chú của giáo viên (tùy chọn)...',
              counterText: '',
              filled: true,
              fillColor: k.surfaceSunken,
              contentPadding:
                  const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
              border: OutlineInputBorder(
                borderRadius: BorderRadius.circular(14),
                borderSide: BorderSide(color: k.line),
              ),
              enabledBorder: OutlineInputBorder(
                borderRadius: BorderRadius.circular(14),
                borderSide: BorderSide(color: k.line),
              ),
            ),
            style: TextStyle(fontSize: 13, color: k.ink),
          ),
          const SizedBox(height: 10),
          MedicationAction(
              label: l10n?.approveAction ?? 'Duyệt đơn',
              onPressed: widget.processing
                  ? null
                  : () {
                      final note = _noteController.text.trim();
                      widget.onApprove(note.isEmpty ? null : note);
                    }),
        ],
      ],
    ]));
  }
}
