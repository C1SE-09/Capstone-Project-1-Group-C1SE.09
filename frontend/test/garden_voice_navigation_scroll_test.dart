import 'package:adark_frontend/data/repositories/http_leave_request_repository.dart';
import 'package:adark_frontend/data/repositories/http_schedule_repository.dart';
import 'package:adark_frontend/domain/entities/leave_request.dart';
import 'package:adark_frontend/domain/entities/timetable/class_schedule.dart';
import 'package:adark_frontend/domain/entities/timetable/subject.dart';
import 'package:adark_frontend/domain/entities/timetable/time_slot.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/models.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/screens/teacher/attendance/attendance_screen.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/screens/teacher/attendance/leave_request_review_screen.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/screens/teacher/timetable/timetable_screens.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/theme.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/widgets/garden_voice_navigation_scroll.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/widgets/garden_voice_teacher_navigation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  for (final reduced in [false, true]) {
    testWidgets(
        'overlay threshold, bottom hit testing, last item and reduced=$reduced',
        (tester) async {
      tester.view.physicalSize = const Size(390, 844);
      tester.view.devicePixelRatio = 1;
      tester.view.padding = const FakeViewPadding(bottom: 24);
      addTearDown(tester.view.reset);
      final controller = ScrollController();
      addTearDown(controller.dispose);
      var taps = 0;
      await tester.pumpWidget(MaterialApp(
        theme: kinderTheme(),
        builder: (context, child) => MediaQuery(
            data: MediaQuery.of(context).copyWith(disableAnimations: reduced),
            child: child!),
        home: Scaffold(
            body: GardenVoiceNavigationFrame(
          activeTab: 0,
          autoHide: true,
          navigation: GardenVoiceTeacherNavigation(
              selected: GardenVoiceTeacherDestination.home, onSelected: (_) {}),
          body: Builder(
              builder: (context) => ListView(
                    controller: controller,
                    padding: EdgeInsets.only(
                        bottom: 24 +
                            GardenVoiceNavigationFrame.bottomPaddingOf(
                                context)),
                    children: [
                      for (var i = 0; i < 50; i++)
                        SizedBox(
                            height: 64,
                            child: TextButton(
                                onPressed: () => taps++, child: Text('Row $i')))
                    ],
                  )),
        )),
      ));
      await tester.pumpAndSettle();
      final nav = find.byKey(const ValueKey('garden-voice-teacher-navigation'));
      final list = find.byType(ListView);
      final viewport = tester.getRect(list);
      expect(viewport.bottom, 820);
      final navRect = tester.getRect(nav);
      controller.jumpTo(128);
      await tester.pumpAndSettle();
      expect(tester.getRect(nav), navRect);
      void scroll(double delta, {bool horizontal = false}) {
        ScrollUpdateNotification(
          metrics: horizontal
              ? FixedScrollMetrics(
                  minScrollExtent: 0,
                  maxScrollExtent: 1000,
                  pixels: 100,
                  viewportDimension: 390,
                  axisDirection: AxisDirection.right,
                  devicePixelRatio: 1)
              : controller.position,
          context: tester.element(list),
          dragDetails: DragUpdateDetails(globalPosition: Offset.zero),
          scrollDelta: delta,
        ).dispatch(tester.element(list));
      }

      scroll(40, horizontal: true);
      scroll(9);
      scroll(10);
      await tester.pumpAndSettle();
      expect(tester.getRect(nav), navRect);
      scroll(1);
      await tester.pumpAndSettle();
      expect(tester.getRect(list), viewport);
      if (reduced) {
        expect(tester.getRect(nav), navRect);
      } else {
        expect(tester.getRect(nav).top, greaterThan(844));
        await tester.tapAt(const Offset(180, 780));
        expect(taps, 1);
        scroll(-10);
        scroll(9);
        await tester.pumpAndSettle();
        expect(tester.getRect(nav).top, greaterThan(844));
        scroll(-20);
        await tester.pumpAndSettle();
        expect(tester.getRect(nav), navRect);
      }
      controller.jumpTo(controller.position.maxScrollExtent);
      await tester.pumpAndSettle();
      expect(tester.getRect(find.text('Row 49')).bottom, lessThan(navRect.top));
      await tester.tap(find.text('Row 49'));
      expect(taps, reduced ? 1 : 2);
      controller.jumpTo(0);
      await tester.pumpAndSettle();
      expect(tester.getRect(nav), navRect);
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('AttendanceScreen hides navbar on scroll down and shows on scroll up',
      (tester) async {
    tester.view.physicalSize = const Size(390, 844);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);

    final roster = List.generate(
      20,
      (i) => Child(
        id: 'c-$i',
        name: 'Bé Số $i',
        status: ReportStatus.none,
        present: true,
        time: '07:30',
        severity: Severity.none,
      ),
    );
    await tester.pumpWidget(MaterialApp(
      theme: kinderTheme(),
      home: GardenVoiceScope(
        child: AttendanceScreen(
          classId: 'cls-1',
          className: 'Lớp Mầm 1',
          date: '2026-10-27',
          roster: roster,
          initialRecords: {for (final c in roster) c.id: AttendanceStatus.arrived},
        ),
      ),
    ));
    await tester.pumpAndSettle();

    final nav = find.byKey(const ValueKey('garden-voice-teacher-navigation'));
    final navRect = tester.getRect(nav);
    await tester.drag(find.byType(ListView), const Offset(0, -300));
    await tester.pumpAndSettle();
    expect(tester.getRect(nav).top, greaterThan(844));

    await tester.drag(find.byType(ListView), const Offset(0, 300));
    await tester.pumpAndSettle();
    expect(tester.getRect(nav), navRect);
  });

  testWidgets('LeaveRequestReviewScreen hides navbar on scroll down and shows on scroll up',
      (tester) async {
    tester.view.physicalSize = const Size(390, 844);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);

    await tester.pumpWidget(MaterialApp(
      theme: kinderTheme(),
      home: LeaveRequestReviewScreen(
        classId: 'cls-1',
        className: 'Lớp Mầm 1',
        repository: _ScrollTestLeaveRepository(),
      ),
    ));
    await tester.pumpAndSettle();

    final nav = find.byKey(const ValueKey('garden-voice-teacher-navigation'));
    final navRect = tester.getRect(nav);
    await tester.drag(find.byType(ListView), const Offset(0, -300));
    await tester.pumpAndSettle();
    expect(tester.getRect(nav).top, greaterThan(844));

    await tester.drag(find.byType(ListView), const Offset(0, 300));
    await tester.pumpAndSettle();
    expect(tester.getRect(nav), navRect);

    await tester.tap(find.text('Đã xử lý'));
    await tester.pumpAndSettle();
    expect(tester.getRect(nav), navRect);
  });

  testWidgets('TimetableScreen hides navbar on scroll down and shows on scroll up',
      (tester) async {
    tester.view.physicalSize = const Size(390, 844);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);

    final today = DateTime.now().weekday;
    final dayOfWeek = today >= 1 && today <= 6 ? today + 1 : 2;
    final items = List.generate(
      14,
      (i) => ClassSchedule(
        scheduleId: 's-$i',
        classId: 'cls-1',
        subjectId: 'sub-$i',
        slotId: 'slot-$i',
        dayOfWeek: dayOfWeek,
        activityName: 'Hoạt động số $i',
        isActive: true,
        timeSlot: TimeSlot(
          slotId: 'slot-$i',
          name: 'Tiết $i',
          startTime: '${(7 + i).toString().padLeft(2, '0')}:00',
          endTime: '${(7 + i).toString().padLeft(2, '0')}:45',
        ),
      ),
    );
    await tester.pumpWidget(MaterialApp(
      theme: kinderTheme(),
      home: GardenVoiceScope(
        child: TimetableScreen(
          classId: 'cls-1',
          className: 'Lớp Mầm 1',
          isReadOnly: true,
          repository: _ScrollTestScheduleRepository(items),
        ),
      ),
    ));
    await tester.pumpAndSettle();

    final nav = find.byKey(const ValueKey('garden-voice-teacher-navigation'));
    final navRect = tester.getRect(nav);
    await tester.drag(find.byType(ListView), const Offset(0, -300));
    await tester.pumpAndSettle();
    expect(tester.getRect(nav).top, greaterThan(844));

    await tester.drag(find.byType(ListView), const Offset(0, 300));
    await tester.pumpAndSettle();
    expect(tester.getRect(nav), navRect);
  });
}

class _ScrollTestLeaveRepository extends HttpLeaveRequestRepository {
  @override
  Future<LeaveRequestBatchResult> getLeaveRequests({
    required String classId,
    required String tab,
    int offset = 0,
    int limit = 50,
  }) async {
    final items = tab == 'pending'
        ? List.generate(
            12,
            (i) => LeaveRequestEntity(
              requestId: 'req-$i',
              childId: 'child-$i',
              parentId: 'parent-$i',
              classId: classId,
              fromDate: DateTime(2026, 10, 27),
              toDate: DateTime(2026, 10, 28),
              reason: 'Bé bị ốm xin nghỉ học số $i',
              status: LeaveStatus.pending,
              createdAt: DateTime(2026, 10, 26, 10, 0),
              childName: 'Bé Số $i',
              parentName: 'Phụ huynh $i',
            ),
          )
        : <LeaveRequestEntity>[];
    return LeaveRequestBatchResult(
      items: items,
      pendingCount: 12,
      reviewedCount: 0,
    );
  }
}

class _ScrollTestScheduleRepository implements ScheduleRepository {
  _ScrollTestScheduleRepository(this.items);
  final List<ClassSchedule> items;

  @override
  Future<List<ClassSchedule>> getClassSchedule(String classId) async => items;

  @override
  Future<List<TimeSlot>> getTimeSlots() async => const [];

  @override
  Future<List<Subject>> getSubjects() async => const [];

  @override
  Future<ClassSchedule> createSchedule({
    required String classId,
    required String subjectId,
    required String slotId,
    required int dayOfWeek,
    String? activityName,
    String? roomName,
    String? teacherId,
  }) async =>
      throw UnimplementedError();

  @override
  Future<ClassSchedule> updateSchedule(
    String scheduleId, {
    String? subjectId,
    String? slotId,
    int? dayOfWeek,
    String? activityName,
    String? roomName,
    bool? isActive,
  }) async =>
      throw UnimplementedError();

  @override
  Future<void> deleteSchedule(String scheduleId) async =>
      throw UnimplementedError();
}
