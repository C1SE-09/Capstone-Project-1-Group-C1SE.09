import 'package:adark_frontend/data/repositories/http_report_response_repository.dart';
import 'package:adark_frontend/domain/entities/child/child_overview.dart';
import 'package:adark_frontend/domain/entities/report/daily_report.dart';
import 'package:adark_frontend/domain/entities/report/report_status.dart';
import 'package:flutter/material.dart';
import 'package:adark_frontend/core/localization/locale_controller.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/widgets/garden_voice_navigation_scroll.dart';
import 'package:flutter_svg/flutter_svg.dart';
import 'package:intl/intl.dart';

import 'package:adark_frontend/features/kindergarten_dashboard/theme.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/widgets.dart'
    show FilterChipButton, kDateLabel, kWeekdayLabel;

enum _NotificationFilter {
  all('Tất cả', 'Chưa có thông báo.'),
  reports('Báo cáo', 'Chưa có báo cáo mới.'),
  health('Sức khỏe', 'Chưa có thông báo sức khỏe.'),
  leave('Đơn nghỉ', 'Chưa có đơn nghỉ mới.'),
  chat('Tin nhắn', 'Chưa có tin nhắn mới.');

  const _NotificationFilter(this.label, this.emptyMessage);
  final String label;
  final String emptyMessage;

  String localizedLabel(BuildContext context) {
    final l10n = context.l10n;
    return switch (this) {
      _NotificationFilter.all => l10n?.commonAll ?? label,
      _NotificationFilter.chat =>
        LocaleController.instance.isEnglish ? 'Messages' : label,
      _NotificationFilter.reports => l10n?.parentTodayReport ?? label,
      _NotificationFilter.health => l10n?.categoryHealth ?? label,
      _NotificationFilter.leave => l10n?.parentNavRequests ?? label,
    };
  }

  String localizedEmptyMessage(BuildContext context) {
    final l10n = context.l10n;
    return switch (this) {
      _NotificationFilter.all => l10n?.notificationsEmptyAll ?? emptyMessage,
      _NotificationFilter.chat =>
        LocaleController.instance.isEnglish ? 'No new messages.' : emptyMessage,
      _NotificationFilter.reports => l10n?.notificationsEmptyReports ?? emptyMessage,
      _NotificationFilter.health => l10n?.notificationsEmptyHealth ?? emptyMessage,
      _NotificationFilter.leave => l10n?.notificationsEmptyLeave ?? emptyMessage,
    };
  }
}

/// Nội dung inbox trong shell phụ huynh, giữ thanh điều hướng hiện có.
class ParentNotifications extends StatefulWidget {
  const ParentNotifications({
    super.key,
    required this.reports,
    required this.childName,
    required this.teacherName,
    required this.onOpenReport,
    required this.onMarkAllRead,
    this.children = const [],
    this.unreadChats = const [],
    this.onOpenChat,
  });

  final List<DailyReport> reports;
  final String childName;
  final String teacherName;
  final ValueChanged<DailyReport> onOpenReport;
  final VoidCallback onMarkAllRead;
  final List<ChildOverview> children;
  final List<UnreadChatItem> unreadChats;
  final ValueChanged<UnreadChatItem>? onOpenChat;

  @override
  State<ParentNotifications> createState() => _ParentNotificationsState();
}

class _ParentNotificationsState extends State<ParentNotifications> {
  final _filterScroll = ScrollController();
  final _childFilterScroll = ScrollController();
  _NotificationFilter _filter = _NotificationFilter.all;
  String? _selectedChildId; // null = tất cả bé liên kết

  @override
  void dispose() {
    _filterScroll.dispose();
    _childFilterScroll.dispose();
    super.dispose();
  }

  String _resolveChildName(DailyReport report) {
    if (widget.children.isNotEmpty && report.childId != null) {
      final match = widget.children.firstWhere(
        (c) => c.child.childId == report.childId,
        orElse: () => widget.children.first,
      );
      return match.child.fullNameWithNickname;
    }
    return widget.childName;
  }

  String _resolveTeacherName(DailyReport report) {
    final isEn = LocaleController.instance.isEnglish;
    if (widget.children.isNotEmpty && report.childId != null) {
      final match = widget.children.firstWhere(
        (c) => c.child.childId == report.childId,
        orElse: () => widget.children.first,
      );
      final formatted = match.formattedTeacherNames(isEn: isEn);
      return formatted.isNotEmpty ? formatted : match.teacherName;
    }
    final formatted = LocaleController.formatTeacherName(widget.teacherName, isEn: isEn);
    return widget.teacherName.trim().isNotEmpty ? formatted : widget.teacherName;
  }

  @override
  Widget build(BuildContext context) {
    final k = context.k;
    // Lọc theo bé nếu phụ huynh chọn lọc riêng
    final filteredByChild = _selectedChildId == null
        ? widget.reports
        : widget.reports.where((r) => r.childId == _selectedChildId).toList();

    // shortcut: API chỉ có lịch sử báo cáo, nối tin nhắn chat realtime vào inbox.
    final reports = switch (_filter) {
      _NotificationFilter.all || _NotificationFilter.reports => filteredByChild,
      _ => const <DailyReport>[],
    };
    final chats = switch (_filter) {
      _NotificationFilter.all || _NotificationFilter.chat =>
        _selectedChildId == null
            ? widget.unreadChats
            : widget.unreadChats
                .where((c) => c.childId == _selectedChildId)
                .toList(),
      _ => const <UnreadChatItem>[],
    };
    final unread = reports
        .where((r) => r.status != ReportStatus.read || r.hasUnreadResponses)
        .toList();
    final read = reports
        .where((r) => r.status == ReportStatus.read && !r.hasUnreadResponses)
        .toList();

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding:
              const EdgeInsets.fromLTRB(KSpace.x5, KSpace.x4, KSpace.x5, 0),
          child: LayoutBuilder(
            builder: (context, constraints) {
              final title = Semantics(
                header: true,
                child: Text(
                  context.l10n?.parentNavNotifications ?? 'Thông báo',
                  style: TextStyle(
                      fontSize: 24,
                      height: 1.4,
                      fontWeight: FontWeight.w700,
                      color: k.ink),
                ),
              );
              final markRead = TextButton(
                onPressed: unread.isEmpty ? null : widget.onMarkAllRead,
                style: TextButton.styleFrom(
                  minimumSize: const Size(0, 48),
                  padding: EdgeInsets.zero,
                  tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                ),
                child: Text(context.l10n?.notificationsMarkAllRead ?? 'Đánh dấu đã đọc',
                    style: TextStyle(
                        fontSize: 14,
                        fontWeight: FontWeight.w700,
                        color: unread.isEmpty ? k.inkFaint : k.brand)),
              );
              final largeText = MediaQuery.textScalerOf(context).scale(14) > 16;
              if (constraints.maxWidth < 360 || largeText) {
                return Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    title,
                    Align(alignment: Alignment.centerRight, child: markRead),
                  ],
                );
              }
              return Row(
                children: [Expanded(child: title), markRead],
              );
            },
          ),
        ),
        Padding(
          padding:
              const EdgeInsets.fromLTRB(KSpace.x5, KSpace.x3, KSpace.x5, 0),
          child: SingleChildScrollView(
            controller: _filterScroll,
            scrollDirection: Axis.horizontal,
            child: Row(
              spacing: 7,
              children: [
                for (final filter in _NotificationFilter.values)
                  Semantics(
                    key: ValueKey('parent-notification-filter-${filter.name}'),
                    label: 'Bộ lọc ${filter.label.toLowerCase()}',
                    button: true,
                    selected: _filter == filter,
                    onTap: () => setState(() => _filter = filter),
                    child: ExcludeSemantics(
                      child: SizedBox(
                        height: 48,
                        child: Center(
                          child: FilterChipButton(
                            label: filter.localizedLabel(context),
                            selected: _filter == filter,
                            onTap: () => setState(() => _filter = filter),
                            unselectedTextColor: k.ink,
                          ),
                        ),
                      ),
                    ),
                  ),
              ],
            ),
          ),
        ),
        if (widget.children.length > 1) ...[
          Padding(
            padding:
                const EdgeInsets.fromLTRB(KSpace.x5, KSpace.x2, KSpace.x5, 0),
            child: SingleChildScrollView(
              controller: _childFilterScroll,
              scrollDirection: Axis.horizontal,
              physics: const BouncingScrollPhysics(),
              child: Row(
                spacing: 8,
                children: [
                  ChoiceChip(
                    label: Text(context.l10n?.notificationsFilterAllChildren ?? 'Tất cả bé'),
                    selected: _selectedChildId == null,
                    onSelected: (_) => setState(() => _selectedChildId = null),
                    selectedColor: k.brandTint,
                    labelStyle: TextStyle(
                      fontSize: 12,
                      fontWeight: _selectedChildId == null
                          ? FontWeight.w700
                          : FontWeight.w600,
                      color: _selectedChildId == null ? k.brand : k.ink,
                    ),
                    backgroundColor: k.surfaceSunken,
                    shape: RoundedRectangleBorder(
                      borderRadius: BorderRadius.circular(16),
                      side: BorderSide(
                        color: _selectedChildId == null ? k.brand : k.line,
                      ),
                    ),
                    showCheckmark: false,
                  ),
                  for (final c in widget.children)
                    ChoiceChip(
                      label: Text(c.child.fullNameWithNickname),
                      selected: _selectedChildId == c.child.childId,
                      onSelected: (_) =>
                          setState(() => _selectedChildId = c.child.childId),
                      selectedColor: k.brandTint,
                      labelStyle: TextStyle(
                        fontSize: 12,
                        fontWeight: _selectedChildId == c.child.childId
                            ? FontWeight.w700
                            : FontWeight.w600,
                        color: _selectedChildId == c.child.childId
                            ? k.brand
                            : k.ink,
                      ),
                      backgroundColor: k.surfaceSunken,
                      shape: RoundedRectangleBorder(
                        borderRadius: BorderRadius.circular(16),
                        side: BorderSide(
                          color: _selectedChildId == c.child.childId
                              ? k.brand
                              : k.line,
                        ),
                      ),
                      showCheckmark: false,
                    ),
                ],
              ),
            ),
          ),
        ],
        const SizedBox(height: KSpace.x2),
        Expanded(
          child: ListView(
            physics: const AlwaysScrollableScrollPhysics(),
            padding: EdgeInsets.fromLTRB(
                KSpace.x5,
                0,
                KSpace.x5,
                KSpace.x6 +
                    GardenVoiceNavigationFrame.bottomPaddingOf(context)),
            children: [
              if (reports.isEmpty && chats.isEmpty)
                Padding(
                  padding: const EdgeInsets.symmetric(vertical: KSpace.x8),
                  child: Text(
                    _filter.localizedEmptyMessage(context),
                    textAlign: TextAlign.center,
                    style: TextStyle(color: k.inkSoft),
                  ),
                ),
              if (unread.isNotEmpty || chats.isNotEmpty) ...[
                _SectionTitle(context.l10n?.notificationsSectionNew ?? 'Mới'),
                const SizedBox(height: KSpace.x2),
                for (final chat in chats) ...[
                  _ChatNotification(
                    chat: chat,
                    showChildBadge: widget.children.length > 1,
                    onTap: () => widget.onOpenChat?.call(chat),
                  ),
                  const SizedBox(height: KSpace.x3),
                ],
                for (final report in unread) ...[
                  _ReportNotification(
                    report: report,
                    childName: _resolveChildName(report),
                    teacherName: _resolveTeacherName(report),
                    showChildBadge: widget.children.length > 1,
                    onTap: () => widget.onOpenReport(report),
                  ),
                  const SizedBox(height: KSpace.x3),
                ],
              ],
              if (read.isNotEmpty) ...[
                _SectionTitle(context.l10n?.notificationsSectionEarlier ?? 'Trước đó'),
                const SizedBox(height: KSpace.x2),
                for (final report in read) ...[
                  _ReportNotification(
                    report: report,
                    childName: _resolveChildName(report),
                    teacherName: _resolveTeacherName(report),
                    showChildBadge: widget.children.length > 1,
                    onTap: () => widget.onOpenReport(report),
                  ),
                  const SizedBox(height: KSpace.x3),
                ],
              ],
            ],
          ),
        ),
      ],
    );
  }
}

class _SectionTitle extends StatelessWidget {
  const _SectionTitle(this.label);
  final String label;

  @override
  Widget build(BuildContext context) => Text(
        label,
        style: TextStyle(
          fontSize: 16,
          height: 1.4,
          fontWeight: FontWeight.w700,
          color: context.k.ink,
        ),
      );
}

class _ChatNotification extends StatelessWidget {
  const _ChatNotification({
    required this.chat,
    required this.onTap,
    this.showChildBadge = false,
  });

  final UnreadChatItem chat;
  final VoidCallback onTap;
  final bool showChildBadge;

  @override
  Widget build(BuildContext context) {
    final k = context.k;
    final isEn = LocaleController.instance.isEnglish;
    final sender = chat.senderName.trim().isNotEmpty
        ? chat.senderName.trim()
        : (isEn ? 'Teacher' : 'Giáo viên');
    final shape = RoundedRectangleBorder(
      borderRadius: BorderRadius.circular(16),
      side: BorderSide(color: k.lineStrong),
    );
    return Semantics(
      label: isEn ? 'Unread message' : 'Tin nhắn chưa đọc',
      child: Material(
        color: k.reviewSurface,
        shape: shape,
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          customBorder: shape,
          onTap: onTap,
          child: ConstrainedBox(
            constraints: const BoxConstraints(minHeight: 88),
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
              child: Row(
                children: [
                  SizedBox(
                    width: 40,
                    height: 40,
                    child: Center(
                      child: Icon(Icons.chat_bubble_rounded,
                          color: k.brand, size: 24),
                    ),
                  ),
                  const SizedBox(width: KSpace.x3),
                  Expanded(
                    child: Column(
                      mainAxisAlignment: MainAxisAlignment.center,
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Wrap(
                          crossAxisAlignment: WrapCrossAlignment.center,
                          spacing: KSpace.x2,
                          runSpacing: KSpace.x1,
                          children: [
                            Container(
                              padding: const EdgeInsets.symmetric(
                                  horizontal: KSpace.x2, vertical: KSpace.x1),
                              decoration: BoxDecoration(
                                color: k.infoTint,
                                borderRadius: BorderRadius.circular(10),
                              ),
                              child: Text(
                                isEn ? 'MESSAGE' : 'TIN NHẮN',
                                style: TextStyle(
                                  fontSize: 12,
                                  height: 1.4,
                                  fontWeight: FontWeight.w700,
                                  color: k.info,
                                ),
                              ),
                            ),
                            if (showChildBadge && chat.childName.isNotEmpty)
                              Container(
                                padding: const EdgeInsets.symmetric(
                                    horizontal: 8, vertical: 2),
                                decoration: BoxDecoration(
                                  color: k.brandTint,
                                  borderRadius: BorderRadius.circular(8),
                                ),
                                child: Text(
                                  chat.childName,
                                  style: TextStyle(
                                    fontSize: 11,
                                    fontWeight: FontWeight.w700,
                                    color: k.brand,
                                  ),
                                ),
                              ),
                            if (chat.createdAt != null)
                              Text(
                                DateFormat('HH:mm').format(chat.createdAt!
                                    .toUtc()
                                    .add(const Duration(hours: 7))),
                                style:
                                    TextStyle(fontSize: 12, color: k.inkSoft),
                              ),
                            SvgPicture.asset(
                                'assets/notifications/unread_dot.svg'),
                          ],
                        ),
                        const SizedBox(height: KSpace.x1),
                        Text(
                          isEn
                              ? '$sender messaged about ${chat.childName}'
                              : '$sender nhắn tin về bé ${chat.childName}',
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                              fontSize: 14,
                              height: 1.4,
                              fontWeight: FontWeight.w700,
                              color: k.ink),
                        ),
                        const SizedBox(height: KSpace.x1),
                        Text(
                          chat.preview.isNotEmpty
                              ? chat.preview
                              : (isEn ? 'New message' : 'Có tin nhắn mới'),
                          maxLines: 2,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                              fontSize: 12, height: 1.4, color: k.inkSoft),
                        ),
                      ],
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _ReportNotification extends StatelessWidget {
  const _ReportNotification({
    required this.report,
    required this.childName,
    required this.teacherName,
    required this.onTap,
    this.showChildBadge = false,
  });

  final DailyReport report;
  final String childName;
  final String teacherName;
  final VoidCallback onTap;
  final bool showChildBadge;

  @override
  Widget build(BuildContext context) {
    final k = context.k;
    final unread =
        report.status != ReportStatus.read || report.hasUnreadResponses;
    // published_at chỉ có ngày; không tự suy ra giờ gửi báo cáo.
    final dateLabel =
        DateFormat('dd/MM').format(report.publishedAt ?? report.reportDate);
    final today = DateUtils.isSameDay(report.reportDate, DateTime.now());
    final isEn = LocaleController.instance.isEnglish;
    final details = [
      if (report.eating?.trim().isNotEmpty == true) (context.l10n?.categoryMeal ?? 'Ăn uống'),
      if (report.sleeping?.trim().isNotEmpty == true) (context.l10n?.categorySleep ?? 'Giấc ngủ'),
      if (report.activitiesText?.trim().isNotEmpty == true) (context.l10n?.categoryActivity ?? 'Hoạt động'),
    ].join(' · ');
    final weekday = kWeekdayLabel(report.reportDate, capitalize: false);
    final description = details.isNotEmpty
        ? (isEn
            ? '$details of $childName ${today ? 'today' : weekday}'
            : '$details của $childName ${today ? 'hôm nay' : weekday}')
        : report.summaryText?.trim().isNotEmpty == true
            ? report.summaryText!.trim()
            : (isEn
                ? '$teacherName sent report for ${kDateLabel(report.reportDate)}.'
                : '$teacherName đã gửi báo cáo ngày ${kDateLabel(report.reportDate)}.');
    final shape = RoundedRectangleBorder(
      borderRadius: BorderRadius.circular(16),
      side: BorderSide(color: unread ? k.lineStrong : k.line),
    );

    return Semantics(
      label: unread ? 'Chưa đọc' : 'Đã đọc',
      child: Material(
        color: k.reviewSurface,
        shape: shape,
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          customBorder: shape,
          onTap: onTap,
          child: ConstrainedBox(
            constraints: const BoxConstraints(minHeight: 104),
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
              child: Row(
                children: [
                  SizedBox(
                    width: 40,
                    height: 40,
                    child: Center(
                      child: SvgPicture.asset(
                        'assets/garden_voice/parent_notification_artist_palette.svg',
                        width: 28,
                        height: 28,
                      ),
                    ),
                  ),
                  const SizedBox(width: KSpace.x3),
                  Expanded(
                    child: Column(
                      mainAxisAlignment: MainAxisAlignment.center,
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Wrap(
                          crossAxisAlignment: WrapCrossAlignment.center,
                          spacing: KSpace.x2,
                          runSpacing: KSpace.x1,
                          children: [
                            Container(
                              padding: const EdgeInsets.symmetric(
                                  horizontal: KSpace.x2, vertical: KSpace.x1),
                              decoration: BoxDecoration(
                                color: k.activityRowTint,
                                borderRadius: BorderRadius.circular(10),
                              ),
                              child: Text(
                                'BÁO CÁO',
                                style: TextStyle(
                                  fontSize: 12,
                                  height: 1.4,
                                  fontWeight: FontWeight.w700,
                                  color: k.brand,
                                ),
                              ),
                            ),
                            if (showChildBadge && childName.isNotEmpty)
                              Container(
                                padding: const EdgeInsets.symmetric(
                                    horizontal: 8, vertical: 2),
                                decoration: BoxDecoration(
                                  color: k.brandTint,
                                  borderRadius: BorderRadius.circular(8),
                                ),
                                child: Text(
                                  childName,
                                  style: TextStyle(
                                    fontSize: 11,
                                    fontWeight: FontWeight.w700,
                                    color: k.brand,
                                  ),
                                ),
                              ),
                            Text(dateLabel,
                                style:
                                    TextStyle(fontSize: 12, color: k.inkSoft)),
                            if (unread)
                              SvgPicture.asset(
                                  'assets/notifications/unread_dot.svg'),
                          ],
                        ),
                        const SizedBox(height: KSpace.x1),
                        Text(
                          today
                              ? 'Báo cáo ngày đã sẵn sàng'
                              : 'Báo cáo ngày $weekday',
                          maxLines: 2,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                              fontSize: 14,
                              height: 1.4,
                              fontWeight: FontWeight.w700,
                              color: k.ink),
                        ),
                        const SizedBox(height: KSpace.x1),
                        Text(
                          description,
                          maxLines: 2,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                              fontSize: 12, height: 1.4, color: k.inkSoft),
                        ),
                      ],
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}
