import 'dart:ui' show PointerDeviceKind;

import 'package:adark_frontend/core/localization/locale_controller.dart';
import 'package:adark_frontend/core/notifications/chat_notification_monitor.dart';
import 'package:adark_frontend/domain/entities/auth/parent.dart';
import 'package:adark_frontend/domain/entities/child/child_overview.dart';
import 'package:adark_frontend/domain/entities/report/daily_report.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/screens/parent/profile/parent_account.dart'
    show childInitials;
import 'package:adark_frontend/features/kindergarten_dashboard/theme.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/widgets.dart'
    show kDateLabel;
import 'package:flutter/material.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/widgets/garden_voice_navigation_scroll.dart';
import 'package:flutter_svg/flutter_svg.dart';

class GardenVoiceParentOverview extends StatefulWidget {
  const GardenVoiceParentOverview({
    super.key,
    required this.parent,
    required this.overview,
    required this.report,
    required this.unreadCount,
    required this.onOpenReport,
    required this.onOpenNotifications,
    required this.onOpenTimetable,
    required this.onOpenRequests,
    this.onOpenMedication,
    this.onSelectChild,
  });

  final Parent parent;
  final ChildOverview overview;
  final DailyReport? report;
  final int unreadCount;
  final ValueChanged<DailyReport> onOpenReport;
  final VoidCallback onOpenNotifications;
  final VoidCallback onOpenTimetable;
  final VoidCallback onOpenRequests;
  final VoidCallback? onOpenMedication;
  final ValueChanged<String>? onSelectChild;

  @override
  State<GardenVoiceParentOverview> createState() =>
      _GardenVoiceParentOverviewState();
}

class _GardenVoiceParentOverviewState extends State<GardenVoiceParentOverview> {
  String? _activeChildId;
  late final ScrollController _childScrollController = ScrollController();
  final _childItemKeys = <String, GlobalKey>{};

  @override
  void initState() {
    super.initState();
    _activeChildId = widget.overview.child.childId;
  }

  @override
  void didUpdateWidget(GardenVoiceParentOverview oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.overview.child.childId != oldWidget.overview.child.childId) {
      _activeChildId = widget.overview.child.childId;
      _scrollToSelectedChild(widget.overview.child.childId);
    }
  }

  @override
  void dispose() {
    _childScrollController.dispose();
    super.dispose();
  }

  void _scrollToSelectedChild(String childId) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || !_childScrollController.hasClients) return;
      final key = _childItemKeys[childId];
      final itemContext = key?.currentContext;
      if (itemContext != null) {
        Scrollable.ensureVisible(
          itemContext,
          duration: const Duration(milliseconds: 250),
          curve: Curves.easeOutCubic,
          alignment: 0.5,
        );
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    final parent = widget.parent;
    final overview = widget.overview;
    final report = widget.report;
    final unreadCount = widget.unreadCount;
    final onOpenReport = widget.onOpenReport;
    final onOpenNotifications = widget.onOpenNotifications;
    final onOpenTimetable = widget.onOpenTimetable;
    final onOpenRequests = widget.onOpenRequests;
    final onSelectChild = widget.onSelectChild;

    final activeId = _activeChildId ?? overview.child.childId;
    final effectiveOverview = overview.allChildren.firstWhere(
      (c) => c.child.childId == activeId,
      orElse: () => overview,
    );

    final displayName = parent.fullName.isEmpty
        ? (LocaleController.instance.isEnglish ? 'Parent' : 'Phụ huynh')
        : parent.fullName;
    return GardenVoiceScope(
      child: Builder(
        builder: (context) {
          final k = context.k;
          final l10n = context.l10n;
          return ListView(
            physics: const AlwaysScrollableScrollPhysics(),
            padding: EdgeInsets.fromLTRB(20, 20, 20,
                24 + GardenVoiceNavigationFrame.bottomPaddingOf(context)),
            children: [
              Row(
                children: [
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          l10n?.parentGreetingGoodMorning ?? 'Chào buổi sáng,',
                          style: TextStyle(
                            fontSize: 14,
                            height: 1.35,
                            color: k.inkSoft,
                          ),
                        ),
                        Text(
                          displayName,
                          style: TextStyle(
                            fontSize: 24,
                            height: 1.35,
                            fontWeight: FontWeight.w700,
                            color: k.ink,
                          ),
                        ),
                      ],
                    ),
                  ),
                  _ParentNotificationButton(
                    unreadCount: unreadCount,
                    onPressed: onOpenNotifications,
                  ),
                ],
              ),
              const SizedBox(height: 23),
              _ChildOverviewCard(
                overview: effectiveOverview,
                onSelectChild: onSelectChild,
              ),
              if (overview.allChildren.length > 1) ...[
                const SizedBox(height: 12),
                SizedBox(
                  height: 38,
                  child: ScrollConfiguration(
                    behavior: ScrollConfiguration.of(context).copyWith(
                      dragDevices: {
                        PointerDeviceKind.touch,
                        PointerDeviceKind.mouse,
                        PointerDeviceKind.trackpad,
                        PointerDeviceKind.stylus,
                      },
                    ),
                    child: ListView.separated(
                      key: const PageStorageKey<String>(
                          'parent_overview_children_pills_scroll'),
                      controller: _childScrollController,
                      scrollDirection: Axis.horizontal,
                      physics: const BouncingScrollPhysics(
                        parent: AlwaysScrollableScrollPhysics(),
                      ),
                      itemCount: overview.allChildren.length,
                      separatorBuilder: (_, __) => const SizedBox(width: 8),
                      itemBuilder: (context, index) {
                        final item = overview.allChildren[index];
                        final isSelected = item.child.childId == activeId;
                        final itemKey = _childItemKeys.putIfAbsent(
                          item.child.childId,
                          () => GlobalKey(),
                        );
                        return Material(
                          key: itemKey,
                          color: isSelected ? k.brand : k.surfaceSunken,
                          borderRadius: BorderRadius.circular(19),
                          child: InkWell(
                            borderRadius: BorderRadius.circular(19),
                            onTap: () {
                              if (item.child.childId != activeId) {
                                setState(
                                    () => _activeChildId = item.child.childId);
                                _scrollToSelectedChild(item.child.childId);
                                onSelectChild?.call(item.child.childId);
                              }
                            },
                          child: Container(
                            padding: const EdgeInsets.symmetric(horizontal: 14),
                            alignment: Alignment.center,
                            decoration: BoxDecoration(
                              borderRadius: BorderRadius.circular(19),
                              border: Border.all(
                                color: isSelected ? k.brand : k.line,
                                width: isSelected ? 1.5 : 1,
                              ),
                            ),
                            child: Row(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                Container(
                                  width: 22,
                                  height: 22,
                                  alignment: Alignment.center,
                                  decoration: BoxDecoration(
                                    color: isSelected ? k.surface : k.brand,
                                    shape: BoxShape.circle,
                                  ),
                                  child: Text(
                                    childInitials(item.child.fullName),
                                    style: TextStyle(
                                      fontSize: 10,
                                      fontWeight: FontWeight.w800,
                                      color: isSelected ? k.brand : k.surface,
                                    ),
                                  ),
                                ),
                                const SizedBox(width: 8),
                                Text(
                                  item.child.fullNameWithNickname,
                                  style: TextStyle(
                                    fontSize: 13,
                                    fontWeight: isSelected
                                        ? FontWeight.w700
                                        : FontWeight.w600,
                                    color: isSelected ? k.surface : k.ink,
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
              ),
            ],
              const SizedBox(height: 14),
              Row(
                children: [
                  Expanded(
                    child: Wrap(
                      crossAxisAlignment: WrapCrossAlignment.center,
                      spacing: 8,
                      runSpacing: 4,
                      children: [
                        Text(
                          l10n?.parentTodayReport ?? 'Báo cáo hôm nay',
                          style: TextStyle(
                            fontSize: 19,
                            height: 1.35,
                            fontWeight: FontWeight.w700,
                            color: k.ink,
                          ),
                        ),
                        if (report != null &&
                            (ChatNotificationMonitor.instance.hasPolled
                                ? ChatNotificationMonitor.instance
                                    .hasUnreadForReport(report.dailyReportId)
                                : report.hasUnreadResponses)) ...[
                          const SizedBox(width: 8),
                          Container(
                            key: const ValueKey('parent-report-unread-dot'),
                            width: 8,
                            height: 8,
                            decoration: BoxDecoration(
                              color: k.bad,
                              shape: BoxShape.circle,
                            ),
                          ),
                        ],
                      ],
                    ),
                  ),
                  const SizedBox(width: 8),
                  Text(
                    report == null
                        ? kDateLabel(DateTime.now())
                        : kDateLabel(report.reportDate),
                    style: TextStyle(
                      fontSize: 12,
                      fontWeight: FontWeight.w600,
                      color: k.inkSoft,
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 14),
              _DailyReportSummary(
                report: report,
                onTap: report == null ? null : () => onOpenReport(report),
              ),
              const SizedBox(height: 14),
              LayoutBuilder(
                builder: (context, constraints) {
                  final stacked = constraints.maxWidth < 260 ||
                      MediaQuery.textScalerOf(context).scale(12) > 15;
                  final actions = [
                    _ParentShortcut(
                      icon: 'assets/garden_voice/calendar.svg',
                      background: k.infoTint,
                      label: l10n?.parentTimetableShortcut ?? 'Lịch học',
                      onTap: onOpenTimetable,
                    ),
                    _ParentShortcut(
                      icon: 'assets/garden_voice/calendar_leave.svg',
                      background: k.badTint.withValues(alpha: .7),
                      label: l10n?.parentRequestsShortcut ?? 'Xin nghỉ · Trễ',
                      onTap: onOpenRequests,
                    ),
                  ];
                  if (stacked) {
                    return Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        for (var index = 0;
                            index < actions.length;
                            index++) ...[
                          actions[index],
                          if (index < actions.length - 1)
                            const SizedBox(height: 10),
                        ],
                      ],
                    );
                  }
                  return Row(
                    children: [
                      for (var index = 0; index < actions.length; index++) ...[
                        Expanded(child: actions[index]),
                        if (index < actions.length - 1)
                          const SizedBox(width: 10),
                      ],
                    ],
                  );
                },
              ),
              if ((report?.summaryText ?? '').trim().isNotEmpty) ...[
                const SizedBox(height: 14),
                _TeacherNote(
                  teacherName: overview
                          .formattedTeacherNames(
                            isEn: LocaleController.instance.isEnglish,
                          )
                          .isNotEmpty
                      ? overview.formattedTeacherNames(
                          isEn: LocaleController.instance.isEnglish,
                        )
                      : overview.teacherName,
                  message: report!.summaryText!.trim(),
                ),
              ],
            ],
          );
        },
      ),
    );
  }
}

class _ParentNotificationButton extends StatelessWidget {
  const _ParentNotificationButton({
    required this.unreadCount,
    required this.onPressed,
  });

  final int unreadCount;
  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) {
    final k = context.k;
    final l10n = context.l10n;
    return Stack(
      clipBehavior: Clip.none,
      children: [
        Material(
          color: k.infoTint,
          borderRadius: BorderRadius.circular(21),
          child: IconButton(
            tooltip: l10n?.navNotifications ?? 'Thông báo',
            onPressed: onPressed,
            icon: ExcludeSemantics(
              child: SvgPicture.asset(
                'assets/garden_voice/parent_bell.svg',
                width: 23,
                height: 23,
              ),
            ),
          ),
        ),
        if (unreadCount > 0)
          Positioned(
            top: -4,
            right: -4,
            child: Semantics(
              label: l10n?.parentUnreadReportsBadge(unreadCount) ?? '$unreadCount báo cáo chưa đọc',
              child: Container(
                key: const ValueKey('garden-voice-parent-unread-badge'),
                constraints: const BoxConstraints(minWidth: 18, minHeight: 18),
                alignment: Alignment.center,
                padding: const EdgeInsets.symmetric(horizontal: 4),
                decoration: BoxDecoration(
                  color: k.bad,
                  borderRadius: BorderRadius.circular(9),
                ),
                child: Text(
                  unreadCount > 99 ? '99+' : '$unreadCount',
                  style: TextStyle(
                    fontSize: 10,
                    fontWeight: FontWeight.w700,
                    color: k.surface,
                  ),
                ),
              ),
            ),
          ),
      ],
    );
  }
}

class _ChildOverviewCard extends StatelessWidget {
  const _ChildOverviewCard({
    required this.overview,
    this.onSelectChild,
  });

  final ChildOverview overview;
  final ValueChanged<String>? onSelectChild;

  @override
  Widget build(BuildContext context) {
    final k = context.k;
    final l10n = context.l10n;
    final allergy = overview.child.allergy;
    final rawClassName = overview.className.trim();
    final isEn = LocaleController.instance.isEnglish;
    final classLabel = rawClassName.isEmpty
        ? (isEn ? 'CLASS' : 'LỚP HỌC')
        : LocaleController.formatClassName(rawClassName, isEn: isEn).toUpperCase();
    final teacherLines = overview.formattedTeacherNameList(isEn: isEn);
    final teacherDisplay = teacherLines.join('\n');
    return Container(
      key: const ValueKey('garden-voice-parent-child-card'),
      constraints: const BoxConstraints(minHeight: 160),
      decoration: BoxDecoration(
        color: k.brandTint,
        borderRadius: BorderRadius.circular(24),
      ),
      child: Stack(
        clipBehavior: Clip.none,
        children: [
          Positioned(
            right: 6,
            top: -12,
            width: 147,
            height: 135,
            child: Image.asset(
              'assets/garden_voice/parent_child_reading.png',
              fit: BoxFit.contain,
              excludeFromSemantics: true,
            ),
          ),
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 14, 14, 11),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              mainAxisSize: MainAxisSize.min,
              children: [
                Padding(
                  padding: const EdgeInsets.only(right: 132),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          Flexible(
                            child: Text(
                              classLabel,
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: TextStyle(
                                fontSize: 11,
                                height: 1.28,
                                fontWeight: FontWeight.w700,
                                letterSpacing: .66,
                                color: k.brandStrong,
                              ),
                            ),
                          ),
                          if (overview.allChildren.length > 1) ...[
                            const SizedBox(width: 6),
                            Container(
                              padding: const EdgeInsets.symmetric(
                                  horizontal: 6, vertical: 1.5),
                              decoration: BoxDecoration(
                                color: k.brand,
                                borderRadius: BorderRadius.circular(10),
                              ),
                              child: Text(
                                '${overview.allChildren.length} bé',
                                style: TextStyle(
                                  fontSize: 10,
                                  fontWeight: FontWeight.w700,
                                  color: k.surface,
                                ),
                              ),
                            ),
                          ],
                        ],
                      ),
                      const SizedBox(height: 3),
                      Text(
                        overview.child.fullNameWithNickname,
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(
                          fontSize: 21,
                          height: 1.28,
                          fontWeight: FontWeight.w800,
                          color: k.ink,
                        ),
                      ),
                      if (teacherDisplay.isNotEmpty) ...[
                        const SizedBox(height: 3),
                        Text(
                          teacherDisplay,
                          maxLines: 2,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            fontSize: 13,
                            height: 1.28,
                            fontWeight: FontWeight.w600,
                            color: k.inkSoft,
                          ),
                        ),
                      ],
                    ],
                  ),
                ),
                const SizedBox(height: 10),
                Container(
                  constraints: const BoxConstraints(minHeight: 33),
                  alignment: Alignment.centerLeft,
                  padding: const EdgeInsets.symmetric(
                      horizontal: 11, vertical: 6),
                  decoration: BoxDecoration(
                    color: allergy == null ? k.surface : k.badTint,
                    borderRadius: BorderRadius.circular(12),
                  ),
                  child: Text(
                    allergy == null
                        ? (l10n?.parentNoAttendanceToday ?? 'Chưa có cập nhật điểm danh hôm nay')
                        : (l10n?.parentAllergyPrefix(allergy) ?? 'Dị ứng: $allergy'),
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(
                      fontSize: 13,
                      height: 1.28,
                      fontWeight: FontWeight.w600,
                      color: allergy == null ? k.inkSoft : k.bad,
                    ),
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _DailyReportSummary extends StatelessWidget {
  const _DailyReportSummary({required this.report, this.onTap});

  final DailyReport? report;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final k = context.k;
    final l10n = context.l10n;
    if (report == null) {
      return Container(
        padding: const EdgeInsets.all(16),
        decoration: BoxDecoration(
          color: k.surfaceSunken,
          borderRadius: BorderRadius.circular(16),
        ),
        child: Text(
          l10n?.parentNoReportToday ?? 'Chưa có báo cáo hôm nay.',
          style: TextStyle(color: k.inkSoft),
        ),
      );
    }
    return Material(
      color: k.surfaceSunken,
      borderRadius: BorderRadius.circular(16),
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(16),
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 4),
          child: Column(
            children: [
              _ReportRow(
                icon: 'assets/garden_voice/utensils.svg',
                background: k.accentTint,
                label: l10n?.recordMealItem ?? 'Ăn uống',
                detail: report!.eating ?? (l10n?.commonNotUpdated ?? 'Chưa cập nhật'),
              ),
              Divider(height: 1, color: k.line),
              _ReportRow(
                icon: 'assets/garden_voice/moon.svg',
                background: k.infoTint.withValues(alpha: .7),
                label: l10n?.recordNapItem ?? 'Giấc ngủ',
                detail: _stripSleepMinutes(report!.sleeping) ?? (l10n?.commonNotUpdated ?? 'Chưa cập nhật'),
              ),
              Divider(height: 1, color: k.line),
              _ReportRow(
                icon: 'assets/garden_voice/sparkles.svg',
                background: k.infoTint,
                label: l10n?.recordActivityItem ?? 'Hoạt động',
                detail: report!.activitiesText ?? (l10n?.commonNotUpdated ?? 'Chưa cập nhật'),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _ReportRow extends StatelessWidget {
  const _ReportRow({
    required this.icon,
    required this.background,
    required this.label,
    required this.detail,
  });

  final String icon;
  final Color background;
  final String label;
  final String detail;

  @override
  Widget build(BuildContext context) {
    final k = context.k;
    final largeText = MediaQuery.textScalerOf(context).scale(12.5) > 15;
    return SizedBox(
      height: largeText ? 116 : 68,
      child: Row(
        children: [
          Container(
            width: 36,
            height: 36,
            alignment: Alignment.center,
            decoration: BoxDecoration(
              color: background,
              borderRadius: BorderRadius.circular(18),
            ),
            child: ExcludeSemantics(
              child: SvgPicture.asset(icon, width: 20, height: 20),
            ),
          ),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              mainAxisAlignment: MainAxisAlignment.center,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  label,
                  maxLines: largeText ? 2 : 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(
                    fontSize: 15,
                    height: 1.28,
                    fontWeight: FontWeight.w800,
                    color: k.ink,
                  ),
                ),
                Text(
                  detail,
                  maxLines: largeText ? 2 : 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(
                    fontSize: 12.5,
                    height: 1.28,
                    color: k.inkSoft,
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _ParentShortcut extends StatelessWidget {
  const _ParentShortcut({
    required this.icon,
    required this.background,
    required this.label,
    required this.onTap,
  });

  final String icon;
  final Color background;
  final String label;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final largeText = MediaQuery.textScalerOf(context).scale(12) > 15;
    final k = context.k;
    return Semantics(
      button: true,
      label: label,
      child: Material(
        color: background,
        borderRadius: BorderRadius.circular(16),
        child: InkWell(
          onTap: onTap,
          borderRadius: BorderRadius.circular(16),
          child: SizedBox(
            height: largeText ? 96 : 66,
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 6),
              child: Column(
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  ExcludeSemantics(
                    child: SvgPicture.asset(icon, width: 24, height: 24),
                  ),
                  const SizedBox(height: 5),
                  if (largeText)
                    Text(
                      label,
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                      textAlign: TextAlign.center,
                      style: TextStyle(
                        fontSize: 12,
                        height: 1.28,
                        fontWeight: FontWeight.w700,
                        color: k.ink,
                      ),
                    )
                  else
                    FittedBox(
                      fit: BoxFit.scaleDown,
                      child: Text(
                        label,
                        maxLines: 1,
                        textAlign: TextAlign.center,
                        style: TextStyle(
                          fontSize: 12,
                          height: 1.28,
                          fontWeight: FontWeight.w700,
                          color: k.ink,
                        ),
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

class _TeacherNote extends StatelessWidget {
  const _TeacherNote({required this.teacherName, required this.message});

  final String teacherName;
  final String message;

  @override
  Widget build(BuildContext context) {
    final k = context.k;
    final l10n = context.l10n;
    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: k.surfaceSunken,
        border: Border(bottom: BorderSide(color: k.lineStrong)),
        borderRadius: BorderRadius.circular(16),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              ClipRRect(
                borderRadius: BorderRadius.circular(16),
                child: Image.asset(
                  'assets/garden_voice/parent_teacher.png',
                  width: 32,
                  height: 32,
                  fit: BoxFit.cover,
                  excludeFromSemantics: true,
                ),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: Text(
                  l10n?.parentTeacherNoteTitle(teacherName) ?? 'Lời nhắn của $teacherName',
                  style: TextStyle(
                    fontSize: 14,
                    height: 1.28,
                    fontWeight: FontWeight.w800,
                    color: k.ink,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 8),
          Text(
            message,
            style: TextStyle(fontSize: 13, height: 1.28, color: k.inkSoft),
          ),
        ],
      ),
    );
  }
}

String? _stripSleepMinutes(String? value) {
  if (value == null) return null;
  final trimmed = value.trim();
  if (trimmed.isEmpty) return null;
  final stripped = trimmed
      .replaceAll(
          RegExp(r'\s*(?:[·,–-]\s*)?\d+\s*phút\b', caseSensitive: false), '')
      .trim();
  return stripped.isEmpty ? trimmed : stripped;
}
