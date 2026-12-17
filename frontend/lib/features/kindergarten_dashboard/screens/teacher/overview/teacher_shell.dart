import 'dart:async';

import 'package:flutter/material.dart';
import 'package:adark_frontend/core/localization/locale_controller.dart';
import 'package:adark_frontend/core/notifications/chat_notification_monitor.dart';
import 'package:adark_frontend/core/services/app_update_service.dart';
import 'package:adark_frontend/core/notifications/push_notification_service.dart';
import 'package:adark_frontend/data/repositories/http_attendance_repository.dart';
import 'package:adark_frontend/data/repositories/http_dashboard_repository.dart';
import 'package:adark_frontend/data/repositories/http_leave_request_repository.dart';
import 'package:adark_frontend/data/repositories/http_report_response_repository.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/adapters.dart';
import 'package:adark_frontend/data/repositories/http_class_data_repository.dart';
import 'package:adark_frontend/domain/entities/class/class_dashboard_summary.dart';
import 'package:adark_frontend/domain/entities/child/child.dart'
    as domain_child;

import 'package:adark_frontend/features/kindergarten_dashboard/models.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/theme.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/screens/record/report_editor.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/screens/record/record_screens.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/screens/teacher/overview/teacher_tabs.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/screens/teacher/attendance/attendance_screen.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/screens/teacher/timetable/timetable_screens.dart';
import 'package:adark_frontend/domain/entities/report/daily_report.dart';

import 'package:adark_frontend/features/kindergarten_dashboard/screens/auth/no_assignment_screen.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/screens/teacher/attendance/leave_request_review_screen.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/screens/teacher/overview/teacher_notifications_screen.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/widgets/teacher_emergency_sheet.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/widgets/garden_voice_teacher_navigation.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/widgets/garden_voice_navigation_scroll.dart';

enum TeacherTab { overview, classList, history, account }

class TeacherShell extends StatefulWidget {
  const TeacherShell(
      {super.key,
      required this.onLogout,
      this.classId,
      this.repository,
      this.classRepository,
      this.leaveRequestRepository,
      this.attendanceRepository,
      this.initialAttendanceDate,
      this.initialReportId,
      this.initialChildId,
      this.initialOpenChat = false,
      this.notificationId});
  final VoidCallback onLogout;
  final String? classId;
  final HttpDashboardRepository? repository;
  final HttpClassDataRepository? classRepository;
  final HttpLeaveRequestRepository? leaveRequestRepository;
  final HttpAttendanceRepository? attendanceRepository;
  final String? initialAttendanceDate;
  final String? initialReportId;
  final String? initialChildId;
  final bool initialOpenChat;
  final String? notificationId;

  @override
  State<TeacherShell> createState() => _TeacherShellState();
}

class _TeacherShellState extends State<TeacherShell> {
  TeacherTab tab = TeacherTab.overview;
  final _pages = <TeacherTab, Widget>{};
  late final HttpDashboardRepository repository =
      widget.repository ?? HttpDashboardRepository();
  late final HttpClassDataRepository classRepository =
      widget.classRepository ?? HttpClassDataRepository();
  late final HttpLeaveRequestRepository leaveRequestRepository =
      widget.leaveRequestRepository ?? HttpLeaveRequestRepository();
  late final HttpAttendanceRepository attendanceRepository =
      widget.attendanceRepository ?? HttpAttendanceRepository();
  late Future<String> classNameFuture;
  late Future<List<Child>> childrenFuture;
  late Future<void> _initFuture;
  String? _activeClassId;
  List<String> _rawTeacherNames = const [];
  String? get _teacherName {
    if (_rawTeacherNames.isEmpty) return null;
    final formatted = LocaleController.formatTeacherNames(
      _rawTeacherNames,
      isEn: LocaleController.instance.isEnglish,
    );
    return formatted.isEmpty ? null : formatted;
  }
  int? _pendingLeaveCount;
  int _unreadChatCount = 0;
  bool _hasNoClass = false;
  bool _notificationOpened = false;

  int? get _totalNotificationCount {
    if (_pendingLeaveCount == null && _unreadChatCount == 0) return null;
    return (_pendingLeaveCount ?? 0) + _unreadChatCount;
  }

  void _onUnreadChatChanged() {
    if (!mounted) return;
    final items = ChatNotificationMonitor.instance.latestUnreadNotifier.value;
    final total = ChatNotificationMonitor.instance.unreadCountNotifier.value;
    final activeClassId = _activeClassId;
    final allMatchActive = activeClassId == null ||
        activeClassId.isEmpty ||
        items.every((e) => e.classId.isEmpty || e.classId == activeClassId);
    final count = allMatchActive
        ? total
        : items
            .where((e) => e.classId.isEmpty || e.classId == activeClassId)
            .length;
    if (count != _unreadChatCount) {
      setState(() => _unreadChatCount = count);
    }
  }

  @override
  void initState() {
    super.initState();
    _activeClassId = widget.classId;
    if (widget.repository == null) {
      ChatNotificationMonitor.instance.latestUnreadNotifier
          .addListener(_onUnreadChatChanged);
      ChatNotificationMonitor.instance.start();
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) AppUpdateService.instance.checkOnStartupOnce(context);
      });
    }
    _initData();
  }

  @override
  void dispose() {
    if (widget.repository == null) {
      ChatNotificationMonitor.instance.latestUnreadNotifier
          .removeListener(_onUnreadChatChanged);
      ChatNotificationMonitor.instance.stop();
    }
    super.dispose();
  }

  @override
  void didUpdateWidget(TeacherShell oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.classId != oldWidget.classId ||
        widget.initialAttendanceDate != oldWidget.initialAttendanceDate ||
        widget.initialReportId != oldWidget.initialReportId ||
        widget.initialChildId != oldWidget.initialChildId ||
        widget.initialOpenChat != oldWidget.initialOpenChat ||
        widget.notificationId != oldWidget.notificationId) {
      _activeClassId = widget.classId;
      _pages.clear();
      _notificationOpened = false;
      _initData();
    }
  }

  Future<void> _openInitialAttendance() async {
    final date = widget.initialAttendanceDate;
    if (_notificationOpened ||
        date == null ||
        DateTime.tryParse(date) == null) {
      return;
    }
    final loading = _initFuture;
    try {
      await loading;
      if (!mounted || _initFuture != loading || _hasNoClass) return;
      final values = await Future.wait([classNameFuture, childrenFuture]);
      if (!mounted || _initFuture != loading) return;
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted &&
            _initFuture == loading &&
            ModalRoute.of(context)?.isCurrent == true) {
          _notificationOpened = true;
          openAttendance(values[0] as String, values[1] as List<Child>,
              date: date);
          PushNotificationService.instance
              .completePendingNotification(widget.notificationId);
        }
      });
      WidgetsBinding.instance.ensureVisualUpdate();
    } catch (_) {
      // Màn tổng quan giữ trạng thái lỗi/thử lại, không đẩy route với dữ liệu thiếu.
    }
  }

  Future<void> _openInitialChat() async {
    final reportId = widget.initialReportId;
    final childId = widget.initialChildId;
    if (_notificationOpened ||
        !widget.initialOpenChat ||
        reportId == null ||
        reportId.isEmpty ||
        childId == null ||
        childId.isEmpty) {
      return;
    }
    final loading = _initFuture;
    try {
      await loading;
      if (!mounted || _initFuture != loading || _hasNoClass) return;
      final children = await childrenFuture;
      final reports = await repository.getRecentReports(
        childId,
        limit: 30,
        includeDraft: true,
      );
      if (!mounted || _initFuture != loading) return;
      DailyReport? targetReport;
      for (final r in reports) {
        if (r.dailyReportId == reportId) {
          targetReport = r;
          break;
        }
      }
      if (targetReport == null) return;
      Child? targetChild;
      for (final c in children) {
        if (c.id == childId) {
          targetChild = c;
          break;
        }
      }
      targetChild ??= Child(
        id: childId,
        name: LocaleController.instance.isEnglish ? 'Student' : 'Học sinh',
        status: ReportStatus.submitted,
        present: true,
        time: '',
        severity: Severity.none,
      );
      final resolvedChild = targetChild;
      final resolvedReport = targetReport;
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted &&
            _initFuture == loading &&
            ModalRoute.of(context)?.isCurrent == true) {
          _notificationOpened = true;
          openReport(resolvedChild, resolvedReport, true);
          PushNotificationService.instance
              .completePendingNotification(widget.notificationId);
        }
      });
      WidgetsBinding.instance.ensureVisualUpdate();
    } catch (_) {}
  }

  void _initData() {
    _initFuture = _resolveClassId().then((_) async {
      if (_hasNoClass || _activeClassId == null || _activeClassId!.isEmpty) {
        _hasNoClass = true;
        return;
      }
      childrenFuture = _loadChildren();
      classNameFuture = _loadClassName();
      await Future.wait<dynamic>([
        childrenFuture,
        classNameFuture,
        _refreshPendingLeaveCount(),
      ]);
    });
    _openInitialAttendance();
    _openInitialChat();
  }

  Future<void> _refreshPendingLeaveCount() async {
    final classId = _activeClassId;
    if (classId == null || classId.isEmpty) return;
    try {
      final result = await leaveRequestRepository.getLeaveRequests(
        classId: classId,
        tab: 'pending',
        limit: 1,
      );
      if (!mounted || _activeClassId != classId) return;
      setState(() => _pendingLeaveCount = result.pendingCount);
    } catch (_) {
      // Giữ giá trị hiện tại nếu mạng lỗi hoặc đang chạy mock cục bộ.
    }
  }

  Future<void> _resolveClassId() async {
    // Nếu có classId được truyền vào và không phải ID rỗng
    if (_activeClassId != null && _activeClassId!.isNotEmpty) {
      _hasNoClass = false;
      return;
    }

    try {
      final teacherClasses = await repository.getTeacherClasses();
      if (teacherClasses.isNotEmpty) {
        _activeClassId = teacherClasses.first.classInfo.classId;
        _hasNoClass = false;
        return;
      }
    } catch (_) {}

    try {
      final teacher = await repository.getCurrentTeacher();
      if (teacher.classId != null && teacher.classId!.isNotEmpty) {
        _activeClassId = teacher.classId;
        _hasNoClass = false;
        return;
      }
    } catch (_) {}

    _activeClassId = null;
    _hasNoClass = true;
  }

  Future<String> _loadClassName() async {
    if (_activeClassId == null || _activeClassId!.isEmpty) {
      return LocaleController.instance.isEnglish ? 'Classroom' : 'Lớp học';
    }
    final info = await classRepository.getClassInfo(_activeClassId!);
    return info.name;
  }

  // Loads roster and maps report status with existing adapters.
  Future<List<Child>> _loadChildren() async {
    if (_activeClassId == null || _activeClassId!.isEmpty) return [];
    final values = await Future.wait([
      repository.getClassChildren(_activeClassId!),
      repository.getClassDashboard(_activeClassId!, DateTime.now()),
    ]);
    final roster = values[0] as List<domain_child.Child>;
    final dashboard = values[1] as ClassDashboardSummary;
    final resolvedTeachers = dashboard.resolvedTeacherNames;
    if (resolvedTeachers.isNotEmpty) {
      _rawTeacherNames = resolvedTeachers;
    }
    final statuses = {
      for (final item in dashboard.pendingChildren) item.child.childId: item
    };
    return roster.map((child) {
      final item = statuses[child.childId];
      return item == null
          ? uiChildFromDomain(
              child: child,
              reportStatus: ReportStatus.none,
              severity: severityFromDescription(null))
          : uiChildFromDomainWithReport(
              child: child,
              reportStatus: item.status,
              severity: severityFromDescription(null),
              updatedAt: item.updatedAt);
    }).toList();
  }

  bool healthOnly = false;

  Child childByName(String name, List<Child> children) {
    final clean = name.trim().toLowerCase();
    for (final child in children) {
      final childClean = child.name.trim().toLowerCase();
      final fullWithNick = child.fullNameWithNickname.trim().toLowerCase();
      final nick = (child.nickname ?? '').trim().toLowerCase();
      if (childClean == clean ||
          fullWithNick == clean ||
          nick == clean ||
          clean.contains(childClean) ||
          childClean.contains(clean) ||
          clean.contains(fullWithNick) ||
          fullWithNick.contains(clean)) {
        return child;
      }
    }
    return Child(
      id: '',
      name: name.trim().isEmpty
          ? (LocaleController.instance.isEnglish ? 'Child' : 'Trẻ')
          : name.trim(),
      status: ReportStatus.submitted,
      present: true,
      time: '',
      severity: Severity.none,
    );
  }

  void openReport(
    Child child, [
    DailyReport? report,
    bool initialOpenChat = false,
  ]) {
    final reportStatus = report != null
        ? uiReportStatusFromBackend(report.status.name)
        : child.status;
    final readOnly = {
      ReportStatus.submitted,
      ReportStatus.read,
      ReportStatus.attention
    }.contains(reportStatus);
    Navigator.of(context)
        .push(MaterialPageRoute(
          builder: (_) => ReportEditorScreen(
            classId: _activeClassId ?? '',
            repository: repository,
            classRepository: classRepository,
            child: child,
            initialReport: report,
            readOnly: readOnly,
            initialOpenChat: initialOpenChat,
            onSent: () {
              Navigator.of(context).pop();
              ScaffoldMessenger.of(context).showSnackBar(SnackBar(
                  content: Text(context.l10n?.reportDraftSavedSnackBar ??
                      'Đã lưu bản nháp báo cáo')));
            },
          ),
        ))
        .then((_) {
      if (widget.repository == null) {
        unawaited(ChatNotificationMonitor.instance.refreshNow());
      }
    });
  }

  void openRecord(String className) {
    Navigator.of(context).push(MaterialPageRoute(
      builder: (_) => RecordHubScreen(
        classId: _activeClassId ?? '',
        repository: repository,
        classRepository: classRepository,
        onClass: () => _openRecordFlow(RecordMode.classroom, className),
        onChild: (child) => _openRecordFlow(RecordMode.child, className, child),
        onNavigationSelected: (destination) => _selectTeacherDestination(
          destination,
          className,
          popCurrentRoute: true,
        ),
      ),
    ));
  }

  void _openRecordFlow(RecordMode mode, String className, [Child? child]) {
    Navigator.of(context).push(MaterialPageRoute(
      builder: (_) => RecordFlowScreen(
        mode: mode,
        child: child,
        classId: _activeClassId ?? '',
        className: className,
        repository: repository,
      ),
    ));
  }

  void openChildActions(Child child, String className) {
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (_) => ChildActionsScreen(
          child: child,
          className: className,
          onRecord: () => _openRecordFlow(RecordMode.child, className, child),
          onEdit: () => openReport(child),
        ),
      ),
    );
  }

  Future<void> openTimetable(String className,
      [List<Child>? children, bool replace = false]) async {
    final route = PageRouteBuilder<void>(
      pageBuilder: (_, __, ___) => GardenVoiceScope(
        child: TimetableScreen(
          classId: _activeClassId ?? '',
          className: className,
          teacherName: _teacherName,
          notificationCount: _totalNotificationCount,
          pendingLeaveCount: _pendingLeaveCount,
          isReadOnly: true,
          onNavigationSelected: (destination) => _selectTeacherDestination(
            destination,
            className,
            popCurrentRoute: true,
          ),
          onOpenClassList: () =>
              Navigator.of(context).popUntil((r) => r.isFirst),
          onOpenAttendance: children == null
              ? null
              : () => openAttendance(className, children, replace: true),
          onOpenLeaveRequests: children == null
              ? null
              : () => openLeaveRequests(className, children, replace: true),
          onOpenNotifications: children == null
              ? null
              : () => openNotifications(className, children),
        ),
      ),
      transitionDuration: Duration.zero,
      reverseTransitionDuration: Duration.zero,
    );
    if (replace) {
      await Navigator.of(context).pushReplacement(route);
    } else {
      await Navigator.of(context).push(route);
    }
    if (mounted) setState(() => _initData());
  }

  Future<void> openAttendance(String className, List<Child> children,
      {String? date, bool replace = false}) async {
    final now = DateTime.now();
    final dateStr = date ??
        '${now.year.toString().padLeft(4, '0')}-'
            '${now.month.toString().padLeft(2, '0')}-'
            '${now.day.toString().padLeft(2, '0')}';
    final route = PageRouteBuilder<void>(
      pageBuilder: (_, __, ___) => GardenVoiceScope(
        child: AttendanceScreen(
          classId: _activeClassId ?? '',
          className: className,
          date: dateStr,
          roster: children,
          teacherName: _teacherName,
          notificationCount: _totalNotificationCount,
          pendingLeaveCount: _pendingLeaveCount,
          onNavigationSelected: (destination) => _selectTeacherDestination(
              destination, className,
              popCurrentRoute: true),
          onOpenClassList: () =>
              Navigator.of(context).popUntil((r) => r.isFirst),
          onOpenLeaveRequests: () =>
              openLeaveRequests(className, children, replace: true),
          onOpenNotifications: () => openNotifications(className, children),
          onOpenTimetable: () =>
              openTimetable(className, children, true),
        ),
      ),
      transitionDuration: Duration.zero,
      reverseTransitionDuration: Duration.zero,
    );
    if (replace) {
      await Navigator.of(context).pushReplacement(route);
    } else {
      await Navigator.of(context).push(route);
    }
    if (mounted) setState(() => _initData());
  }

  Future<void> _openChatFromNotification(
    UnreadChatItem chatItem,
    List<Child> children,
  ) async {
    try {
      final reports = await repository.getRecentReports(
        chatItem.childId,
        limit: 30,
        includeDraft: true,
      );
      if (!mounted) return;
      DailyReport? targetReport;
      for (final r in reports) {
        if (r.dailyReportId == chatItem.reportId) {
          targetReport = r;
          break;
        }
      }
      if (targetReport == null) return;
      Child? targetChild;
      for (final c in children) {
        if (c.id == chatItem.childId) {
          targetChild = c;
          break;
        }
      }
      targetChild ??= Child(
        id: chatItem.childId,
        name: chatItem.childName.isNotEmpty
            ? chatItem.childName
            : (LocaleController.instance.isEnglish ? 'Student' : 'Học sinh'),
        status: ReportStatus.submitted,
        present: true,
        time: '',
        severity: Severity.none,
      );
      openReport(targetChild, targetReport, true);
    } catch (_) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(LocaleController.instance.isEnglish
              ? 'Unable to open this conversation right now.'
              : 'Không thể mở cuộc trò chuyện lúc này. Vui lòng thử lại.'),
        ),
      );
    }
  }

  Future<void> openNotifications(String className, List<Child> children) async {
    await Navigator.of(context).push(MaterialPageRoute<void>(
        builder: (_) => TeacherNotificationsScreen(
              classId: _activeClassId ?? '',
              className: className,
              repository: leaveRequestRepository,
              attendanceRepository: attendanceRepository,
              dashboardRepository: repository,
              onNavigationSelected: (destination) => _selectTeacherDestination(
                  destination, className,
                  popCurrentRoute: true),
              onOpenAttendance: () => openAttendance(className, children),
              onOpenTimetable: () => openTimetable(className, children),
              onOpenChat: (chatItem) =>
                  _openChatFromNotification(chatItem, children),
            )));
    if (mounted) {
      if (widget.repository == null) {
        unawaited(ChatNotificationMonitor.instance.refreshNow());
      }
      setState(() => _initData());
    }
  }

  Future<void> openLeaveRequests(String className, List<Child> children,
      {bool replace = false}) async {
    final route = PageRouteBuilder<void>(
      pageBuilder: (_, __, ___) => LeaveRequestReviewScreen(
        classId: _activeClassId ?? '',
        className: className,
        teacherName: _teacherName,
        notificationCount: _totalNotificationCount,
        onOpenNotifications: () => openNotifications(className, children),
        repository: leaveRequestRepository,
        onNavigationSelected: (destination) => _selectTeacherDestination(
            destination, className,
            popCurrentRoute: true),
        onOpenClassList: () =>
            Navigator.of(context).popUntil((r) => r.isFirst),
        onOpenAttendance: () =>
            openAttendance(className, children, replace: true),
        onOpenAttendanceForDate: (date) {
          final dateStr = '${date.year.toString().padLeft(4, '0')}-'
              '${date.month.toString().padLeft(2, '0')}-'
              '${date.day.toString().padLeft(2, '0')}';
          openAttendance(className, children, date: dateStr, replace: true);
        },
        onOpenTimetable: () =>
            openTimetable(className, children, true),
      ),
      transitionDuration: Duration.zero,
      reverseTransitionDuration: Duration.zero,
    );
    if (replace) {
      await Navigator.of(context).pushReplacement(route);
    } else {
      await Navigator.of(context).push(route);
    }
    if (mounted) setState(() => _initData());
  }

  void _selectTeacherDestination(
    GardenVoiceTeacherDestination destination,
    String className, {
    bool popCurrentRoute = false,
  }) {
    if (destination == GardenVoiceTeacherDestination.record) {
      openRecord(className);
      return;
    }
    if (popCurrentRoute) {
      Navigator.of(context).popUntil((r) => r.isFirst);
    }
    setState(() {
      tab = switch (destination) {
        GardenVoiceTeacherDestination.home => TeacherTab.overview,
        GardenVoiceTeacherDestination.classList => TeacherTab.classList,
        GardenVoiceTeacherDestination.reports => TeacherTab.history,
        GardenVoiceTeacherDestination.account => TeacherTab.account,
        GardenVoiceTeacherDestination.record => tab,
      };
    });
  }

  void openEmergencySheet(List<Child> children) {
    TeacherEmergencySheet.show(context, children: children);
  }

  @override
  Widget build(BuildContext context) => FutureBuilder<void>(
        future: _initFuture,
        builder: (context, initSnapshot) {
          if (initSnapshot.connectionState != ConnectionState.done &&
              _pages.isEmpty) {
            return const Scaffold(
                body: Center(child: CircularProgressIndicator()));
          }
          if (_hasNoClass ||
              _activeClassId == null ||
              _activeClassId!.isEmpty) {
            return NoAssignmentScreen(
              title: context.l10n?.noClassTitle ?? 'Chưa được phân lớp',
              message: context.l10n?.noClassMessage ??
                  'Tài khoản của bạn chưa được Ban giám hiệu phân vào lớp nào. Vui lòng liên hệ nhà trường để được hỗ trợ, hoặc thử đăng nhập lại sau.',
              onBack: widget.onLogout,
              gardenVoice: true,
            );
          }
          final currentClassId = _activeClassId!;
          return FutureBuilder<List<Child>>(
            future: childrenFuture,
            builder: (context, snapshot) {
              if (snapshot.connectionState != ConnectionState.done &&
                  !snapshot.hasData) {
                return const Scaffold(
                    body: Center(child: CircularProgressIndicator()));
              }
              if (snapshot.hasError) {
                return Scaffold(
                  body: Center(
                    child: TextButton(
                      onPressed: () => setState(_initData),
                      child:
                          Text(context.l10n?.loadClassListErrorRetry ?? 'Không tải được danh sách lớp · Thử lại'),
                    ),
                  ),
                );
              }
              final children = snapshot.data ?? const <Child>[];
              return FutureBuilder<String>(
                future: classNameFuture,
                builder: (context, classSnapshot) {
                  if (classSnapshot.connectionState != ConnectionState.done &&
                  !classSnapshot.hasData) {
                    return const Scaffold(
                        body: Center(child: CircularProgressIndicator()));
                  }
                  if (classSnapshot.hasError || classSnapshot.data == null) {
                    return Scaffold(
                      body: Center(
                        child: TextButton(
                          onPressed: () => setState(() => _initData()),
                          child: Text(
                              context.l10n?.loadClassInfoErrorRetry ?? 'Không tải được thông tin lớp · Thử lại'),
                        ),
                      ),
                    );
                  }
                  final className = classSnapshot.data!;
                  final page = switch (tab) {
                    TeacherTab.overview => OverviewScreen(
                        classId: currentClassId,
                        notificationCount: _totalNotificationCount,
                        repository: repository,
                        attendanceRepository: attendanceRepository,
                        onStartReport: () => openRecord(className),
                        onOpenTimetable: () =>
                            openTimetable(className, children),
                        onOpenAttendance: () =>
                            openAttendance(className, children),
                        onEmergencyAlert: () => openEmergencySheet(children),
                        onOpenNotifications: () =>
                            openNotifications(className, children),
                        onOpenReport: (name) =>
                            openReport(childByName(name, children)),
                        onHistory: () =>
                            setState(() => tab = TeacherTab.history),
                        onHealth: () => setState(() {
                          healthOnly = true;
                          tab = TeacherTab.classList;
                        }),
                        onSelectChild: (childId) {
                          final match = children.where((c) => c.id == childId);
                          if (match.isNotEmpty) {
                            openChildActions(match.first, className);
                          }
                        },
                      ),
                    TeacherTab.classList => ClassListScreen(
                        initialHealthOnly: healthOnly,
                        children: children,
                        classId: currentClassId,
                        className: className,
                        teacherName: _teacherName,
                        notificationCount: _totalNotificationCount,
                        pendingLeaveCount: _pendingLeaveCount,
                        schoolName: context.l10n?.noSchoolInfo ?? 'Chưa có thông tin trường',
                        onRefresh: () async {
                          final errorMsg = context.l10n?.loadClassListError ??
                              'Không tải được danh sách lớp. Vui lòng thử lại.';
                          unawaited(_refreshPendingLeaveCount());
                          try {
                            final c = await _loadChildren();
                            if (mounted) {
                              setState(() => childrenFuture = Future.value(c));
                            }
                          } catch (_) {
                            if (mounted) {
                              ScaffoldMessenger.of(this.context)
                                  .showSnackBar(SnackBar(
                                content: Text(errorMsg),
                              ));
                            }
                          }
                        },
                        onOpenTimetable: () =>
                            openTimetable(className, children),
                        onOpenAttendance: () =>
                            openAttendance(className, children),
                        onOpenLeaveRequests: () =>
                            openLeaveRequests(className, children),
                        onOpenNotifications: () =>
                            openNotifications(className, children),
                        onRecord: (child) => Navigator.of(context).push(
                            MaterialPageRoute(
                                builder: (_) => RecordFlowScreen(
                                    mode: RecordMode.child,
                                    child: child,
                                    classId: currentClassId,
                                    className: className,
                                    repository: repository))),
                        onEdit: openReport,
                      ),
                    TeacherTab.history => HistoryScreen(
                        children: children,
                        repository: repository,
                        onOpenReport: (child, report) =>
                            openReport(child, report)),
                    TeacherTab.account => AccountScreen(
                        onLogout: widget.onLogout,
                        classId: currentClassId,
                        notificationCount: _totalNotificationCount,
                        repository: repository,
                        classRepository: classRepository,
                        onOpenNotifications: () =>
                            openNotifications(className, children),
                      ),
                  };
                  _pages[tab] = page;
                  return GardenVoiceScope(
                    child: Builder(
                      builder: (context) => Scaffold(
                        backgroundColor: context.k.canvas,
                        body: GardenVoiceNavigationFrame(
                          activeTab: tab,
                          autoHide: true,
                          body: SafeArea(
                            bottom: false,
                            child: LayoutBuilder(
                              builder: (context, constraints) => Align(
                                alignment: Alignment.topCenter,
                                child: SizedBox(
                                  width: constraints.maxWidth > 480
                                      ? 480
                                      : constraints.maxWidth,
                                  height: constraints.maxHeight,
                                  child: IndexedStack(
                                    index: tab.index,
                                    children: [
                                      for (final value in TeacherTab.values)
                                        TickerMode(
                                            enabled: value == tab,
                                            child: _pages[value] ??
                                                const SizedBox.shrink())
                                    ],
                                  ),
                                ),
                              ),
                            ),
                          ),
                          navigation: _TeacherNavigation(
                            tab: tab,
                            onTab: (value) => setState(() {
                              tab = value;
                            }),
                            onRecord: () => openRecord(className),
                          ),
                        ),
                      ),
                    ),
                  );
                },
              );
            },
          );
        },
      );
}

class _TeacherNavigation extends StatelessWidget {
  const _TeacherNavigation(
      {required this.tab, required this.onTab, required this.onRecord});
  final TeacherTab tab;
  final ValueChanged<TeacherTab> onTab;
  final VoidCallback onRecord;

  @override
  Widget build(BuildContext context) => GardenVoiceTeacherNavigation(
        selected: switch (tab) {
          TeacherTab.overview => GardenVoiceTeacherDestination.home,
          TeacherTab.classList => GardenVoiceTeacherDestination.classList,
          TeacherTab.history => GardenVoiceTeacherDestination.reports,
          TeacherTab.account => GardenVoiceTeacherDestination.account,
        },
        onSelected: (destination) => switch (destination) {
          GardenVoiceTeacherDestination.home => onTab(TeacherTab.overview),
          GardenVoiceTeacherDestination.classList =>
            onTab(TeacherTab.classList),
          GardenVoiceTeacherDestination.record => onRecord(),
          GardenVoiceTeacherDestination.reports => onTab(TeacherTab.history),
          GardenVoiceTeacherDestination.account => onTab(TeacherTab.account),
        },
      );
}
