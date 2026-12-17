import 'package:flutter/material.dart';
import 'package:url_launcher/url_launcher.dart';
import 'package:adark_frontend/core/localization/locale_controller.dart';
import 'package:adark_frontend/core/notifications/chat_notification_monitor.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/widgets/garden_voice_navigation_scroll.dart';
import 'package:flutter_svg/flutter_svg.dart';
import 'package:adark_frontend/data/repositories/http_attendance_repository.dart';
import 'package:adark_frontend/data/repositories/http_dashboard_repository.dart';
import 'package:adark_frontend/data/repositories/http_schedule_repository.dart';
import 'package:adark_frontend/domain/entities/report/daily_report.dart';
import 'package:adark_frontend/domain/entities/class/class_dashboard_summary.dart';
import 'package:adark_frontend/domain/entities/auth/teacher.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/adapters/report_status_adapter.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/adapters/severity_adapter.dart';

import 'package:adark_frontend/features/kindergarten_dashboard/models.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/theme.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/widgets.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/widgets/garden_voice_teacher_overview.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/widgets/garden_voice_class_header.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/screens/teacher/overview/teacher_account_screen.dart';
export 'package:adark_frontend/features/kindergarten_dashboard/screens/teacher/overview/teacher_account_screen.dart'
    show TeacherAccountScreen;

class OverviewScreen extends StatefulWidget {
  const OverviewScreen({
    super.key,
    this.onOpenReport,
    this.onHistory,
    this.onHealth,
    this.onSelectClass,
    this.onOpenTimetable,
    this.onOpenAttendance,
    this.onEmergencyAlert,
    this.onOpenNotifications,
    this.onStartReport,
    this.onSelectChild,
    this.notificationCount,
    this.classId = '',
    this.repository,
    this.scheduleRepository,
    this.attendanceRepository,
  });
  final ValueChanged<String>? onOpenReport;
  final VoidCallback? onHistory;
  final VoidCallback? onHealth;
  final VoidCallback? onSelectClass;
  final VoidCallback? onOpenTimetable;
  final VoidCallback? onOpenAttendance;
  final VoidCallback? onEmergencyAlert;
  final VoidCallback? onOpenNotifications;
  final VoidCallback? onStartReport;
  final ValueChanged<String>? onSelectChild;
  final int? notificationCount;
  final String classId;
  final HttpDashboardRepository? repository;
  final ScheduleRepository? scheduleRepository;
  final HttpAttendanceRepository? attendanceRepository;
  @override
  State<OverviewScreen> createState() => _OverviewScreenState();
}

class _OverviewScreenState extends State<OverviewScreen> {
  late final HttpDashboardRepository repository =
      widget.repository ?? HttpDashboardRepository();
  late final HttpAttendanceRepository attendanceRepository =
      widget.attendanceRepository ?? HttpAttendanceRepository();
  late Future<_OverviewData> future;
  @override
  void initState() {
    super.initState();
    future = _load();
  }

  // Tải dữ liệu thật cho các khối Garden Voice; số không có nguồn không được suy diễn.
  Future<_OverviewData> _load() async {
    final today = DateTime.now();
    final values = await Future.wait<dynamic>([
      repository.getCurrentTeacher(),
      repository.getClassDashboard(widget.classId, today),
      attendanceRepository.getClassAttendanceDetails(widget.classId, today),
    ]);
    return _OverviewData(
      values[0] as Teacher,
      values[1] as ClassDashboardSummary,
      values[2] as Map<String, AttendanceChildRecord>,
    );
  }

  // Renders overview loading, error and data states.
  @override
  Widget build(BuildContext context) => GardenVoiceScope(
        child: FutureBuilder<_OverviewData>(
          future: future,
          builder: (context, snapshot) {
            if (snapshot.connectionState != ConnectionState.done) {
              return const Center(child: CircularProgressIndicator());
            }
            if (snapshot.hasError || snapshot.data == null) {
              return Center(
                child: TextButton(
                  onPressed: () => setState(() => future = _load()),
                  child: Text(context.l10n?.teacherOverviewLoadError ?? 'Không tải được tổng quan · Thử lại'),
                ),
              );
            }
            final data = snapshot.data!;
            return GardenVoiceTeacherOverview(
              teacher: data.teacher,
              dashboard: data.dashboard,
              attendance: data.attendance,
              notificationCount: widget.notificationCount,
              onStartReport: widget.onStartReport,
              onOpenNotifications: widget.onOpenNotifications,
              onOpenAttendance: widget.onOpenAttendance,
              onEmergencyAlert: widget.onEmergencyAlert,
              onHealth: widget.onHealth,
              onSelectChild: widget.onSelectChild,
              onRefresh: () async {
                final refreshed = await _load();
                if (mounted) setState(() => future = Future.value(refreshed));
              },
            );
          },
        ),
      );
}

class _OverviewData {
  const _OverviewData(
    this.teacher,
    this.dashboard,
    this.attendance,
  );

  final Teacher teacher;
  final ClassDashboardSummary dashboard;
  final Map<String, AttendanceChildRecord> attendance;
}

class ClassListScreen extends StatefulWidget {
  const ClassListScreen({
    super.key,
    required this.initialHealthOnly,
    required this.onRecord,
    required this.onEdit,
    required this.children,
    this.onSelectClass,
    this.onOpenTimetable,
    this.onOpenAttendance,
    this.onOpenLeaveRequests,
    this.onOpenNotifications,
    this.onRefresh,
    this.teacherName,
    this.notificationCount,
    this.pendingLeaveCount,
    this.className = 'Lớp',
    this.schoolName = 'Chưa có thông tin trường',
    this.classId = '',
  });
  final bool initialHealthOnly;
  final ValueChanged<Child> onRecord;
  final ValueChanged<Child> onEdit;
  final List<Child> children;
  final VoidCallback? onSelectClass;
  final VoidCallback? onOpenTimetable;
  final VoidCallback? onOpenAttendance;
  final VoidCallback? onOpenLeaveRequests;
  final VoidCallback? onOpenNotifications;
  final Future<void> Function()? onRefresh;
  final String? teacherName;
  final int? notificationCount;
  final int? pendingLeaveCount;
  final String classId;
  final String className;
  final String schoolName;

  @override
  State<ClassListScreen> createState() => _ClassListScreenState();
}

class _ClassListScreenState extends State<ClassListScreen> {
  String query = '';
  late bool healthOnly = widget.initialHealthOnly;

  @override
  void didUpdateWidget(covariant ClassListScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.initialHealthOnly != oldWidget.initialHealthOnly) {
      healthOnly = widget.initialHealthOnly;
    }
  }

  @override
  Widget build(BuildContext context) {
    final list = widget.children.where((child) {
      final matches = child.fullNameWithNickname
          .toLowerCase()
          .contains(query.toLowerCase());
      return matches &&
          (!healthOnly ||
              child.severity != Severity.none ||
              (child.allergy != null && child.allergy!.trim().isNotEmpty));
    }).toList();
    final isEn = LocaleController.instance.isEnglish;
    final resolvedSchoolName = LocaleController.formatSchoolName(widget.schoolName, isEn: isEn);
    final rawTeacher = (widget.teacherName?.trim().isNotEmpty ?? false)
        ? LocaleController.formatTeacherName(widget.teacherName!, isEn: isEn)
        : '';
    final subtitleText = rawTeacher.isNotEmpty ? rawTeacher : resolvedSchoolName;
    final content = Builder(
      builder: (context) {
        final k = context.k;
        return ColoredBox(
          color: k.canvas,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              GardenVoiceClassHeader(
                className: LocaleController.formatClassName(widget.className, isEn: isEn),
                subtitle: subtitleText,
                selectedTab: GardenVoiceClassTab.roster,
                notificationCount: widget.notificationCount,
                pendingLeaveCount: widget.pendingLeaveCount,
                showNotifications: false,
                onSelectClass: widget.onSelectClass,
                onOpenNotifications: widget.onOpenNotifications,
                onTabSelected: (tab) {
                  switch (tab) {
                    case GardenVoiceClassTab.roster:
                      if (healthOnly) setState(() => healthOnly = false);
                    case GardenVoiceClassTab.attendance:
                      widget.onOpenAttendance?.call();
                    case GardenVoiceClassTab.leaveRequests:
                      widget.onOpenLeaveRequests?.call();
                    case GardenVoiceClassTab.timetable:
                      widget.onOpenTimetable?.call();
                  }
                },
              ),
              Padding(
                padding: const EdgeInsets.fromLTRB(14, 15, 14, 15),
                child: Container(
                  constraints: const BoxConstraints(minHeight: 39),
                  padding:
                      const EdgeInsets.symmetric(horizontal: 11, vertical: 6),
                  decoration: BoxDecoration(
                    color: k.surface,
                    borderRadius: BorderRadius.circular(12),
                    border: Border.all(color: k.lineStrong),
                  ),
                  child: Row(
                    children: [
                      SvgPicture.asset(
                        'assets/garden_voice/class_search.svg',
                        width: 24,
                        height: 24,
                      ),
                      const SizedBox(width: 10),
                      Expanded(
                        child: TextField(
                          onChanged: (value) => setState(() => query = value),
                          style: TextStyle(
                            fontSize: 15,
                            height: 1.24,
                            color: k.ink,
                          ),
                          decoration: InputDecoration(
                            hintText: context.l10n?.incidentSearchStudentHint ?? 'Tìm tên bé…',
                            hintStyle: TextStyle(
                              fontSize: 15,
                              fontWeight: FontWeight.w600,
                              height: 1.24,
                              color: k.inkSoft,
                            ),
                            border: InputBorder.none,
                            enabledBorder: InputBorder.none,
                            focusedBorder: InputBorder.none,
                            filled: false,
                            isDense: true,
                            contentPadding: EdgeInsets.zero,
                          ),
                        ),
                      ),
                    ],
                  ),
                ),
              ),
              Expanded(
                child: RefreshIndicator(
                  onRefresh: widget.onRefresh ?? () async {},
                  child: list.isEmpty
                      ? LayoutBuilder(
                          builder: (context, constraints) =>
                              SingleChildScrollView(
                            physics: const AlwaysScrollableScrollPhysics(),
                            child: ConstrainedBox(
                              constraints: BoxConstraints(
                                  minHeight: constraints.maxHeight),
                              child: Center(
                                child: Text(
                                  context.l10n?.noChildMatched ?? 'Không tìm thấy trẻ phù hợp.',
                                  style: TextStyle(color: k.inkFaint),
                                ),
                              ),
                            ),
                          ),
                        )
                      : ListView(
                          physics: const AlwaysScrollableScrollPhysics(),
                          padding: EdgeInsets.fromLTRB(
                              20,
                              0,
                              20,
                              20 +
                                  GardenVoiceNavigationFrame.bottomPaddingOf(
                                      context)),
                          children: [
                            Container(
                              padding: const EdgeInsets.symmetric(
                                  horizontal: 16, vertical: 6),
                              decoration: BoxDecoration(
                                color: k.reviewSurface,
                                borderRadius: BorderRadius.circular(16),
                                border: Border.all(color: k.lineStrong),
                                boxShadow: const [
                                  BoxShadow(
                                    color: Color(0x0D102737),
                                    blurRadius: 24,
                                    offset: Offset(0, 8),
                                  ),
                                  BoxShadow(
                                    color: Color(0x08102737),
                                    blurRadius: 4,
                                    offset: Offset(0, 2),
                                  ),
                                ],
                              ),
                              child: Column(
                                children: [
                                  for (var index = 0;
                                      index < list.length;
                                      index++) ...[
                                    _ChildRow(
                                      child: list[index],
                                      onTap: () => _showActions(list[index]),
                                    ),
                                    if (index < list.length - 1)
                                      Divider(
                                          height: 1,
                                          thickness: 1,
                                          color: k.line),
                                  ],
                                ],
                              ),
                            ),
                          ],
                        ),
                ),
              ),
            ],
          ),
        );
      },
    );
    return context.k.isGardenVoice ? content : GardenVoiceScope(child: content);
  }

  void _showActions(Child child) {
    Navigator.of(context).push(MaterialPageRoute<void>(
      builder: (_) => ChildActionsScreen(
        child: child,
        className: widget.className,
        onRecord: () => widget.onRecord(child),
        onEdit: () => widget.onEdit(child),
      ),
    ));
  }
}

class ChildActionsScreen extends StatelessWidget {
  const ChildActionsScreen({
    super.key,
    required this.child,
    required this.className,
    required this.onRecord,
    required this.onEdit,
  });

  final Child child;
  final String className;
  final VoidCallback onRecord;
  final VoidCallback onEdit;

  Future<void> _callParent(BuildContext context, String phone) async {
    final cleaned = phone.replaceAll(RegExp(r'[\s\-\.\(\)]'), '');
    if (cleaned.isEmpty) return;
    final messenger = ScaffoldMessenger.of(context);
    try {
      final launched = await launchUrl(
        Uri(scheme: 'tel', path: cleaned),
        mode: LaunchMode.externalApplication,
      );
      if (!launched) {
        messenger.showSnackBar(
          const SnackBar(
            content: Text('Không thể mở ứng dụng gọi điện trên thiết bị này.'),
          ),
        );
      }
    } catch (_) {
      messenger.showSnackBar(
        const SnackBar(
          content: Text('Không thể mở ứng dụng gọi điện trên thiết bị này.'),
        ),
      );
    }
  }

  @override
  Widget build(BuildContext context) => GardenVoiceScope(
        child: Builder(
          builder: (context) {
            final k = context.k;
            final allergy = (child.allergy ?? '').trim();
            final careNotes = (child.careNotes ?? '').trim();
            final l10n = context.l10n;
            final note = careNotes.isNotEmpty
                ? careNotes
                : allergy.isNotEmpty
                    ? allergy.toLowerCase().startsWith('dị ứng')
                        ? allergy
                        : (l10n?.allergyTag(allergy) ?? 'Dị ứng ${allergy[0].toLowerCase()}${allergy.substring(1)}')
                    : (l10n?.noCareNotes ?? 'Chưa có lưu ý chăm sóc.');
            return Scaffold(
              backgroundColor: k.canvas,
              appBar: KAppBar(
                title: child.fullNameWithNickname,
                onBack: () => Navigator.of(context).pop(),
              ),
              body: SafeArea(
                child: SingleChildScrollView(
                  padding: const EdgeInsets.all(20),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      Text(
                        className,
                        style: TextStyle(
                          color: k.inkSoft,
                          fontSize: 15,
                          height: 1.4,
                        ),
                      ),
                      const SizedBox(height: 14),
                      Container(
                        padding: const EdgeInsets.all(15),
                        decoration: BoxDecoration(
                          color: k.surfaceSunken,
                          borderRadius: BorderRadius.circular(16),
                        ),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              LocaleController.instance.isEnglish
                                  ? 'Parent Information'
                                  : 'Thông tin phụ huynh',
                              style: TextStyle(
                                color: k.brandStrong,
                                fontSize: 14,
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                            const SizedBox(height: 8),
                            if (child.parents.isEmpty)
                              Text(
                                LocaleController.instance.isEnglish
                                    ? 'No parent information linked yet.'
                                    : 'Chưa có thông tin phụ huynh.',
                                style: TextStyle(
                                  color: k.inkSoft,
                                  fontSize: 14.5,
                                  fontWeight: FontWeight.w500,
                                ),
                              )
                            else
                              for (var i = 0; i < child.parents.length; i++) ...[
                                if (i > 0)
                                  Divider(height: 18, color: k.line),
                                _ParentContactRow(
                                  parent: child.parents[i],
                                  onCall: child.parents[i].phone.isNotEmpty
                                      ? () => _callParent(
                                            context,
                                            child.parents[i].phone,
                                          )
                                      : null,
                                ),
                              ],
                          ],
                        ),
                      ),
                      const SizedBox(height: 14),
                      Container(
                        padding: const EdgeInsets.all(15),
                        decoration: BoxDecoration(
                          color: k.surfaceSunken,
                          borderRadius: BorderRadius.circular(16),
                        ),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              LocaleController.instance.isEnglish
                                  ? 'Notes'
                                  : 'Ghi nhận',
                              style: TextStyle(
                                color: k.brandStrong,
                                fontSize: 14,
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                            const SizedBox(height: 4),
                            Text(
                              note,
                              style: TextStyle(
                                color: k.ink,
                                fontSize: 17,
                                fontWeight: FontWeight.w600,
                              ),
                            ),
                          ],
                        ),
                      ),
                      const SizedBox(height: 14),
                      KButton(
                        label: l10n?.recordForChildAction ?? 'Ghi âm cho bé',
                        onPressed: () {
                          Navigator.of(context).pop();
                          onRecord();
                        },
                      ),
                      const SizedBox(height: 14),
                      KButton(
                        label: l10n?.sttComposeReport ?? 'Soạn báo cáo',
                        secondary: true,
                        onPressed: () {
                          Navigator.of(context).pop();
                          onEdit();
                        },
                      ),
                      const SizedBox(height: 14),
                      KButton(
                        label: l10n?.viewParentDiscussionAction ?? 'Xem trao đổi với phụ huynh',
                        secondary: true,
                        onPressed: () {
                          Navigator.of(context).pop();
                          onEdit();
                        },
                      ),
                    ],
                  ),
                ),
              ),
            );
          },
        ),
      );
}

class _ParentContactRow extends StatelessWidget {
  const _ParentContactRow({
    required this.parent,
    this.onCall,
  });

  final ChildParentInfo parent;
  final VoidCallback? onCall;

  @override
  Widget build(BuildContext context) {
    final k = context.k;
    final rel = (parent.relationship ?? '').trim();
    final nameText = parent.fullName.isNotEmpty
        ? parent.fullName
        : (LocaleController.instance.isEnglish ? 'Parent' : 'Phụ huynh');
    final phoneText = parent.phone.trim();

    return Row(
      children: [
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Flexible(
                    child: Text(
                      nameText,
                      style: TextStyle(
                        color: k.ink,
                        fontSize: 15.5,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ),
                  if (rel.isNotEmpty) ...[
                    const SizedBox(width: 6),
                    Container(
                      padding: const EdgeInsets.symmetric(
                        horizontal: 8,
                        vertical: 2,
                      ),
                      decoration: BoxDecoration(
                        color: k.brand.withValues(alpha: 0.12),
                        borderRadius: BorderRadius.circular(999),
                      ),
                      child: Text(
                        rel,
                        style: TextStyle(
                          color: k.brandStrong,
                          fontSize: 11.5,
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                    ),
                  ],
                ],
              ),
              if (phoneText.isNotEmpty) ...[
                const SizedBox(height: 4),
                InkWell(
                  onTap: onCall,
                  borderRadius: BorderRadius.circular(6),
                  child: Padding(
                    padding: const EdgeInsets.symmetric(vertical: 2),
                    child: Text(
                      phoneText,
                      style: TextStyle(
                        color: k.brandStrong,
                        fontSize: 14.5,
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                  ),
                ),
              ],
            ],
          ),
        ),
        if (onCall != null) ...[
          const SizedBox(width: 12),
          Material(
            color: k.brand.withValues(alpha: 0.12),
            shape: const CircleBorder(),
            child: InkWell(
              customBorder: const CircleBorder(),
              onTap: onCall,
              child: SizedBox(
                width: 44,
                height: 44,
                child: Icon(
                  Icons.phone_rounded,
                  color: k.brandStrong,
                  size: 20,
                ),
              ),
            ),
          ),
        ],
      ],
    );
  }
}

class _ChildRow extends StatelessWidget {
  const _ChildRow({required this.child, required this.onTap});
  final Child child;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final k = context.k;
    final allergyText = (child.allergy ?? '').trim();
    final careNotesText = (child.careNotes ?? '').trim();
    String? subtitle;
    Color subtitleColor = k.inkSoft;
    final l10n = context.l10n;
    if (careNotesText.isNotEmpty) {
      subtitle = careNotesText;
      subtitleColor = k.inkSoft;
    } else if (allergyText.isNotEmpty) {
      subtitle = allergyText.toLowerCase().startsWith('dị ứng')
          ? allergyText
          : (l10n?.allergyTag(allergyText) ?? 'Dị ứng: $allergyText');
      subtitleColor = k.warn;
    } else if (child.severity != Severity.none) {
      subtitle = l10n?.healthStatusLabel(child.severity.label) ?? 'Sức khỏe: ${child.severity.label}';
      subtitleColor = k.warn;
    }
    final statusLabel = switch (child.status) {
      ReportStatus.none => l10n?.unrecordedStatus ?? 'Chưa ghi',
      ReportStatus.submitted || ReportStatus.read => l10n?.recordedStatus ?? 'Đã ghi',
      _ => null,
    };
    return InkWell(
      onTap: onTap,
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 10),
        child: Row(
          children: [
            Avatar(name: child.name, size: 40),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    child.fullNameWithNickname,
                    style: TextStyle(
                      fontSize: 14.5,
                      fontWeight: FontWeight.w800,
                      fontVariations: const [FontVariation('wght', 800)],
                      height: 1.4,
                      color: k.ink,
                    ),
                  ),
                  if (subtitle != null) ...[
                    const SizedBox(height: 2),
                    Text(
                      subtitle,
                      style: TextStyle(
                        fontSize: 12,
                        fontWeight: FontWeight.w600,
                        height: 1.4,
                        color: subtitleColor,
                      ),
                    ),
                  ],
                ],
              ),
            ),
            const SizedBox(width: 12),
            StatusBadge(child.status, labelOverride: statusLabel),
          ],
        ),
      ),
    );
  }
}

class HistoryScreen extends StatefulWidget {
  const HistoryScreen({
    super.key,
    required this.onOpenReport,
    required this.children,
    this.repository,
    this.referenceDate,
  });
  final void Function(Child child, DailyReport? report) onOpenReport;
  final List<Child> children;
  final HttpDashboardRepository? repository;
  final DateTime? referenceDate;

  @override
  State<HistoryScreen> createState() => _HistoryScreenState();
}

enum HistoryReportFilter { all, draft, submitted, read }

typedef _HistoryResult = ({List<_HistoryRow> rows, List<Child> failed});

class _HistoryScreenState extends State<HistoryScreen> {
  String query = '';
  HistoryReportFilter filter = HistoryReportFilter.all;
  late final HttpDashboardRepository repository =
      widget.repository ?? HttpDashboardRepository();
  late Future<_HistoryResult> future;

  void _onUnreadChatChanged() {
    if (mounted) setState(() {});
  }

  @override
  void initState() {
    super.initState();
    ChatNotificationMonitor.instance.latestUnreadNotifier
        .addListener(_onUnreadChatChanged);
    future = _load();
  }

  @override
  void dispose() {
    ChatNotificationMonitor.instance.latestUnreadNotifier
        .removeListener(_onUnreadChatChanged);
    super.dispose();
  }

  // Loads the latest report history for each roster child.
  void _reload([_HistoryResult? previous]) {
    setState(() {
      future = _load(previous);
    });
  }

  Future<_HistoryResult> _load([_HistoryResult? previous]) async {
    final validChildren = previous?.failed ??
        widget.children.where((c) => c.id.isNotEmpty).toList();
    final failed = <Child>[];
    final childLists = await Future.wait(
      validChildren.map((child) async {
        try {
          final reports =
              await repository.getRecentReports(child.id, includeDraft: true);
          return reports.map((report) => _HistoryRow(child, report)).toList();
        } on Exception {
          failed.add(child);
          return <_HistoryRow>[];
        }
      }),
    );
    if (previous == null && failed.isNotEmpty && failed.length == validChildren.length) {
      throw Exception('history_unavailable');
    }
    final rows = <_HistoryRow>[...?previous?.rows];
    for (final list in childLists) {
      rows.addAll(list);
    }
    rows.sort((a, b) => b.report.reportDate.compareTo(a.report.reportDate));
    return (rows: rows, failed: failed);
  }

  ReportStatus _rowStatus(_HistoryRow row) {
    final healthText = (row.report.health ?? '').toLowerCase();
    final hasSeverity =
        severityFromDescription(row.report.health) != Severity.none ||
            healthText.contains('mild') ||
            healthText.contains('moderate') ||
            healthText.contains('cần chú ý') ||
            row.report.activities.any(
              (a) =>
                  severityFromDescription(a['description']?.toString()) !=
                  Severity.none,
            ) ||
            row.child.severity != Severity.none;
    return uiReportStatusFromDomain(
      row.report.status,
      hasSeverity: hasSeverity,
    );
  }

  String _rowTimeLabel(_HistoryRow row) {
    final rep = row.report;
    // 1. Kiểm tra các mốc thời gian có thể mang timestamp thực tế (theo múi giờ địa phương)
    final candidates = [
      rep.sentAt,
      rep.publishedAt,
      rep.createdAt,
    ];
    for (final dt in candidates) {
      if (dt != null) {
        final local = dt.toLocal();
        // Chỉ lấy khi có thông tin giờ phút thực tế (khác 00:00)
        if (local.hour != 0 || local.minute != 0) {
          return '${local.hour.toString().padLeft(2, '0')}:${local.minute.toString().padLeft(2, '0')}';
        }
      }
    }
    // 2. Kiểm tra nếu reportDate có chứa giờ phút (khác 00:00)
    final d = rep.reportDate.toLocal();
    if (d.hour != 0 || d.minute != 0) {
      return '${d.hour.toString().padLeft(2, '0')}:${d.minute.toString().padLeft(2, '0')}';
    }
    // 3. Kiểm tra child.time nếu hợp lệ và không phải 00:00
    final childTime = row.child.time.trim();
    if (childTime.isNotEmpty && childTime != '00:00') {
      return childTime;
    }
    // 4. Nếu bản ghi cũ trong database chỉ lưu ngày (date-only) dẫn đến 00:00,
    // fallback về khung giờ báo cáo chiều mặc định (16:00) của trường mầm non thay vì 00:00.
    return '16:00';
  }

  @override
  Widget build(BuildContext context) {
    final content = FutureBuilder<_HistoryResult>(
      future: future,
      builder: (context, snapshot) {
        final loading = snapshot.connectionState != ConnectionState.done;
        if (loading && !snapshot.hasData) {
          return const Center(child: CircularProgressIndicator());
        }
        final result = snapshot.data;
        if (result == null) {
          return Center(
            child: TextButton(
              onPressed: loading ? null : () => _reload(),
              child: Text(context.l10n?.loadHistoryErrorRetry ?? 'Không tải được lịch sử · Thử lại'),
            ),
          );
        }
        final k = context.k;
        final l10n = context.l10n;
        final now = widget.referenceDate ?? DateTime.now();
        final historyRows = result.rows;
        final groupsMap = <String, List<_HistoryRow>>{};
        for (final row in historyRows) {
          groupsMap
              .putIfAbsent(
                  _historyGroupLabel(row.report.reportDate, now, context), () => [])
              .add(row);
        }
        bool allowed(ReportStatus status) => switch (filter) {
              HistoryReportFilter.draft => status == ReportStatus.draft ||
                  status == ReportStatus.attention,
              HistoryReportFilter.submitted => status == ReportStatus.submitted ||
                  status == ReportStatus.attention,
              HistoryReportFilter.read => status == ReportStatus.read,
              HistoryReportFilter.all => true,
            };
        final groups = groupsMap.entries
            .map((entry) => MapEntry(
                entry.key,
                entry.value
                    .where((row) =>
                        (row.child.fullNameWithNickname
                                .toLowerCase()
                                .contains(query.toLowerCase()) ||
                            (row.child.nickname ?? '')
                                .toLowerCase()
                                .contains(query.toLowerCase())) &&
                        allowed(_rowStatus(row)))
                    .toList()))
            .where((entry) => entry.value.isNotEmpty)
            .toList();
        return ColoredBox(
          color: k.canvas,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Padding(
                padding: const EdgeInsets.fromLTRB(20, 20, 20, 12),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      l10n?.reportsTitle ?? 'Báo cáo',
                      style: TextStyle(
                        fontSize: 24,
                        fontWeight: FontWeight.w700,
                        height: 1.4,
                        color: k.ink,
                      ),
                    ),
                    const SizedBox(height: 12),
                    SearchField(
                      hint: l10n?.searchByChildNameHint ?? 'Tìm theo tên bé…',
                      onChanged: (value) => setState(() => query = value),
                    ),
                    const SizedBox(height: 12),
                    SingleChildScrollView(
                      scrollDirection: Axis.horizontal,
                      child: Row(
                        children: HistoryReportFilter.values
                            .map(
                              (value) => Padding(
                                padding: const EdgeInsets.only(right: 8),
                                child: FilterChipButton(
                                  label: switch (value) {
                                    HistoryReportFilter.all => l10n?.filterAll ?? 'Tất cả',
                                    HistoryReportFilter.draft => l10n?.commonDraft ?? 'Bản nháp',
                                    HistoryReportFilter.submitted => l10n?.commonSent ?? 'Đã gửi',
                                    HistoryReportFilter.read => l10n?.commonRead ?? 'Đã đọc',
                                  },
                                  selected: filter == value,
                                  onTap: () => setState(() => filter = value),
                                ),
                              ),
                            )
                            .toList(),
                      ),
                    ),
                    if (result.failed.isNotEmpty)
                      Semantics(
                        liveRegion: true,
                        child: Wrap(
                          crossAxisAlignment: WrapCrossAlignment.center,
                          children: [
                            Text(l10n?.historyPartial(result.failed.length) ??
                                'Chưa tải được báo cáo của ${result.failed.length} trẻ.'),
                            TextButton(
                              onPressed: loading ? null : () => _reload(result),
                              child: Text(l10n?.commonRetry ?? 'Thử lại'),
                            ),
                          ],
                        ),
                      ),
                  ],
                ),
              ),
              Expanded(
                child: RefreshIndicator(
                  onRefresh: () async {
                    if (!loading) _reload();
                    // FutureBuilder hiển thị lỗi; RefreshIndicator chỉ chờ tải xong.
                    await future.then<void>((_) {}, onError: (Object _) {});
                  },
                  child: groups.isEmpty
                      ? LayoutBuilder(
                          builder: (context, constraints) =>
                              SingleChildScrollView(
                            physics: const AlwaysScrollableScrollPhysics(),
                            child: ConstrainedBox(
                              constraints: BoxConstraints(
                                  minHeight: constraints.maxHeight),
                              child: Center(
                                child: Text(
                                  historyRows.isEmpty && result.failed.isNotEmpty
                                      ? ''
                                      : historyRows.isEmpty
                                          ? l10n?.historyEmpty ?? 'Chưa có báo cáo.'
                                          : l10n?.noReportsMatchFilter ?? 'Không có báo cáo nào khớp với bộ lọc này.',
                                  style: TextStyle(color: k.inkFaint),
                                ),
                              ),
                            ),
                          ),
                        )
                      : ListView(
                          physics: const AlwaysScrollableScrollPhysics(),
                          padding: EdgeInsets.fromLTRB(
                              20,
                              0,
                              20,
                              20 +
                                  GardenVoiceNavigationFrame.bottomPaddingOf(
                                      context)),
                          children: [
                            for (var groupIndex = 0;
                                groupIndex < groups.length;
                                groupIndex++) ...[
                              Padding(
                                padding: EdgeInsets.only(
                                  top: groupIndex == 0 ? 0 : 12,
                                  bottom: 12,
                                ),
                                child: Text(
                                  groups[groupIndex].key,
                                  style: TextStyle(
                                    fontSize: 17,
                                    fontWeight: FontWeight.w800,
                                    height: 1.28,
                                    color: k.ink,
                                  ),
                                ),
                              ),
                              Container(
                                padding: const EdgeInsets.symmetric(
                                  horizontal: 16,
                                  vertical: 4,
                                ),
                                decoration: BoxDecoration(
                                  color: k.surface,
                                  borderRadius: BorderRadius.circular(18),
                                  border: Border.all(color: k.lineStrong),
                                ),
                                child: Column(
                                  children: [
                                    for (var index = 0;
                                        index < groups[groupIndex].value.length;
                                        index++) ...[
                                      InkWell(
                                        onTap: () {
                                          final row = groups[groupIndex]
                                              .value[index];
                                          widget.onOpenReport(
                                            row.child,
                                            row.report,
                                          );
                                        },
                                        child: ConstrainedBox(
                                          constraints: const BoxConstraints(
                                              minHeight: 66),
                                          child: Padding(
                                            padding: const EdgeInsets.symmetric(
                                                vertical: 10),
                                            child: Row(
                                              children: [
                                                Avatar(
                                                  name: groups[groupIndex]
                                                      .value[index]
                                                      .child
                                                      .name,
                                                  size: 40,
                                                ),
                                                const SizedBox(width: 12),
                                                Expanded(
                                                  child: Column(
                                                    crossAxisAlignment:
                                                        CrossAxisAlignment
                                                            .start,
                                                    mainAxisAlignment:
                                                        MainAxisAlignment
                                                            .center,
                                                    children: [
                                                      Text(
                                                        groups[groupIndex]
                                                            .value[index]
                                                            .child
                                                            .name,
                                                        style: TextStyle(
                                                          fontSize: 14.5,
                                                          fontWeight:
                                                              FontWeight.w800,
                                                          height: 1.28,
                                                          color: k.ink,
                                                        ),
                                                      ),
                                                      const SizedBox(height: 2),
                                                      Text(
                                                        l10n?.dailyReportDateRow(_rowTimeLabel(groups[groupIndex].value[index])) ??
                                                            'Báo cáo ngày · ${_rowTimeLabel(groups[groupIndex].value[index])}',
                                                        style: TextStyle(
                                                          fontSize: 12,
                                                          fontWeight:
                                                              FontWeight.w600,
                                                          height: 1.28,
                                                          color: k.inkSoft,
                                                        ),
                                                      ),
                                                    ],
                                                  ),
                                                ),
                                                const SizedBox(width: 12),
                                                Column(
                                                  crossAxisAlignment:
                                                      CrossAxisAlignment.end,
                                                  mainAxisAlignment:
                                                      MainAxisAlignment.center,
                                                  children: [
                                                    Row(
                                                      mainAxisSize:
                                                          MainAxisSize.min,
                                                      children: [
                                                        if (ChatNotificationMonitor
                                                                .instance
                                                                .hasPolled
                                                            ? ChatNotificationMonitor
                                                                .instance
                                                                .hasUnreadForReport(
                                                                groups[groupIndex]
                                                                    .value[
                                                                        index]
                                                                    .report
                                                                    .dailyReportId,
                                                              )
                                                            : groups[groupIndex]
                                                                .value[index]
                                                                .report
                                                                .hasUnreadResponses) ...[
                                                          Container(
                                                            key: const ValueKey(
                                                                'teacher-unread-response-dot'),
                                                            width: 8,
                                                            height: 8,
                                                            margin:
                                                                const EdgeInsets
                                                                    .only(
                                                                    right: 6),
                                                            decoration:
                                                                BoxDecoration(
                                                              color: k.bad,
                                                              shape: BoxShape
                                                                  .circle,
                                                            ),
                                                          ),
                                                        ],
                                                        _HistoryStatusPill(
                                                          status: _rowStatus(
                                                            groups[groupIndex]
                                                                .value[index],
                                                          ),
                                                        ),
                                                      ],
                                                    ),
                                                  ],
                                                ),
                                              ],
                                            ),
                                          ),
                                        ),
                                      ),
                                      if (index <
                                          groups[groupIndex].value.length - 1)
                                        Divider(
                                          height: 0.6,
                                          thickness: 0.6,
                                          color: k.line,
                                        ),
                                    ],
                                  ],
                                ),
                              ),
                            ],
                          ],
                        ),
                ),
              ),
            ],
          ),
        );
      },
    );
    return context.k.isGardenVoice ? content : GardenVoiceScope(child: content);
  }
}

class _HistoryStatusPill extends StatelessWidget {
  const _HistoryStatusPill({required this.status});

  final ReportStatus status;

  @override
  Widget build(BuildContext context) {
    final k = context.k;
    final l10n = context.l10n;
    final (bg, fg, label) = switch (status) {
      ReportStatus.submitted => (
          k.activityRowTint,
          k.activityRowText,
          l10n?.commonSent ?? 'Đã gửi'
        ),
      ReportStatus.read => (k.okTint, k.ok, l10n?.commonRead ?? 'Đã đọc'),
      ReportStatus.attention => (k.accentTint, k.warn, l10n?.needsAttentionFilter ?? 'Cần chú ý'),
      ReportStatus.draft || ReportStatus.processing || ReportStatus.none => (
          k.surfaceSunken,
          k.inkSoft,
          l10n?.commonDraft ?? 'Bản nháp'
        ),
    };
    return Container(
      constraints: const BoxConstraints(minHeight: 26),
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
      decoration: BoxDecoration(
        color: bg,
        borderRadius: BorderRadius.circular(13),
      ),
      alignment: Alignment.center,
      child: Text(
        label,
        style: TextStyle(
          fontSize: 11.5,
          fontWeight: FontWeight.w700,
          height: 1.28,
          color: fg,
        ),
      ),
    );
  }
}

class _HistoryRow {
  const _HistoryRow(this.child, this.report);
  final Child child;
  final DailyReport report;
}

typedef AccountScreen = TeacherAccountScreen;

String _longDate(DateTime d) =>
    '${d.day.toString().padLeft(2, '0')}/${d.month.toString().padLeft(2, '0')}/${d.year}';
String _shortDate(DateTime d) => _longDate(d);

String _historyGroupLabel(DateTime d, DateTime now, [BuildContext? context]) {
  final day = DateTime(d.year, d.month, d.day);
  final today = DateTime(now.year, now.month, now.day);
  final diff = today.difference(day).inDays;
  if (diff == 0) return context?.l10n?.todayText ?? 'Hôm nay';
  if (diff == 1) return context?.l10n?.yesterdayText ?? 'Hôm qua';
  return _shortDate(d);
}
