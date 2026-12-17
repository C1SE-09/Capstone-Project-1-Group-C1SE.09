import 'dart:typed_data';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/screens/record/record_screens.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/screens/record/review_sub_views.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/theme.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/models.dart'
    show Child, ReportStatus, Severity;
import 'package:adark_frontend/data/repositories/teacher_repository.dart';
import 'package:adark_frontend/data/repositories/http_dashboard_repository.dart';
import 'package:adark_frontend/domain/entities/child/child.dart'
    as domain_child;
import 'package:adark_frontend/domain/entities/class/class_dashboard_summary.dart';
import 'package:adark_frontend/domain/entities/class/class_info.dart';
import 'package:adark_frontend/domain/entities/auth/teacher.dart'
    as domain_teacher;

class MockDashboardRepository extends HttpDashboardRepository {
  @override
  Future<List<domain_child.Child>> getClassChildren(String classId) async {
    return [
      domain_child.Child(
        childId: 'child-1',
        classId: 'class-1',
        fullName: 'Bé Nguyễn Văn A',
        nickname: 'Bi',
        dateOfBirth: DateTime(2020, 1, 1),
        gender: 'male',
      ),
      domain_child.Child(
        childId: 'child-2',
        classId: 'class-1',
        fullName: 'Bé Trần Thị B',
        nickname: 'Bông',
        dateOfBirth: DateTime(2020, 2, 2),
        gender: 'female',
      ),
    ];
  }

  @override
  Future<ClassDashboardSummary> getClassDashboard(
      String classId, DateTime date) async {
    return const ClassDashboardSummary(
      classInfo: ClassInfo(
        classId: 'class-1',
        schoolId: 'school-1',
        name: 'Lớp Mầm A',
      ),
      teacherName: 'Cô Mai',
      totalChildren: 2,
      completedCount: 0,
      draftCount: 0,
      missingCount: 2,
      pendingChildren: [],
    );
  }

  @override
  Future<domain_teacher.Teacher> getCurrentTeacher() async {
    return const domain_teacher.Teacher(
      teacherId: 'teacher-1',
      fullName: 'Cô Mai',
      email: 'mai@example.com',
      classId: 'class-1',
    );
  }
}

void main() {
  _singleChildFlowRegressionTests();

  testWidgets(
      'ReviewScreen handles integer unmatched_segments from backend without crashing',
      (WidgetTester tester) async {
    // Backend returns integer count for unmatched_segments, e.g. "unmatched_segments": 0
    final extraction = const ExtractionData(
      transcript: 'Hôm nay các bé ăn cơm ngoan, ngủ trưa đúng giờ.',
      rawJson: {
        'unmatched_segments':
            0, // Integer from backend that previously caused type cast error
        'child_extractions': {
          'child-1': {
            'meals': 'Ăn hết 2 bát cơm',
            'sleeping': 'Ngủ đủ 120 phút',
          },
          'child-2': {
            'meals': 'Ăn đủ suất',
            'sleeping': 'Ngủ ngoan',
          },
        },
      },
      childExtractions: {
        'child-1': {
          'meals': 'Ăn hết 2 bát cơm',
          'sleeping': 'Ngủ đủ 120 phút',
        },
        'child-2': {
          'meals': 'Ăn đủ suất',
          'sleeping': 'Ngủ ngoan',
        },
      },
    );

    await tester.pumpWidget(
      MaterialApp(
        home: ReviewScreen(
          classId: 'class-1',
          className: 'Lớp Mầm A',
          extraction: extraction,
          repository: MockDashboardRepository(),
          onBack: () {},
          onCompleted: () {},
        ),
      ),
    );

    // Initial pump shows loading
    expect(find.byType(CircularProgressIndicator), findsOneWidget);

    // Wait for future to complete
    await tester.pumpAndSettle();

    // Verify error message is NOT shown
    expect(find.text('Không tải được danh sách trẻ · Thử lại'), findsNothing);

    // Verify header and child observation items are rendered
    expect(find.text('Xem lại báo cáo'), findsOneWidget);
    expect(find.text('Bước 3/3 · Xem lại'), findsOneWidget);
    expect(find.text('Bé Nguyễn Văn A'), findsOneWidget);
    expect(find.text('Bé Trần Thị B'), findsOneWidget);
    expect(find.textContaining('Ăn hết 2 bát cơm'), findsOneWidget);
    expect(tester.widget<CounterPill>(find.byType(CounterPill)).total, 2);

    // Verify Analyzed Text card is rendered
    expect(find.text('Văn bản đã phân tích'), findsOneWidget);
    expect(find.text('Đã tách 2 bé'), findsOneWidget);
  });

  testWidgets(
      'ReviewScreen expands analyzed text and shows unapprove button after approve',
      (WidgetTester tester) async {
    final extraction = const ExtractionData(
      transcript: 'Hôm nay các bé ăn cơm ngoan, ngủ trưa đúng giờ.',
      childExtractions: {
        'child-1': {
          'meals': 'Ăn hết 2 bát cơm',
          'sleeping': 'Ngủ đủ 120 phút',
        },
      },
    );

    tester.view.physicalSize = const Size(1080, 1920);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(() {
      tester.view.resetPhysicalSize();
      tester.view.resetDevicePixelRatio();
    });

    final mockTeacher = MockTeacherRepo();

    await tester.pumpWidget(
      MaterialApp(
        home: ReviewScreen(
          classId: 'class-1',
          className: 'Lớp Mầm A',
          extraction: extraction,
          transcript: 'Hôm nay các bé ăn cơm ngoan, ngủ trưa đúng giờ.',
          voiceRecord: const VoiceRecord(id: 'voice-1', status: 'completed'),
          repository: MockDashboardRepository(),
          teacherRepository: mockTeacher,
          onBack: () {},
          onCompleted: () {},
        ),
      ),
    );

    await tester.pumpAndSettle();

    // 1. Check Analyzed Text Card
    expect(find.text('Văn bản đã phân tích'), findsOneWidget);
    expect(find.text('Hôm nay các bé ăn cơm ngoan, ngủ trưa đúng giờ.'),
        findsOneWidget);
    await tester.tap(find.text('Văn bản đã phân tích'));
    await tester.pumpAndSettle();
    expect(find.text('Hôm nay các bé ăn cơm ngoan, ngủ trưa đúng giờ.'),
        findsNothing);
    await tester.tap(find.text('Văn bản đã phân tích'));
    await tester.pumpAndSettle();
    expect(find.text('Hôm nay các bé ăn cơm ngoan, ngủ trưa đúng giờ.'),
        findsOneWidget);

    // 2. Check initial Duyệt button and Send button disabled
    expect(find.text('Duyệt'), findsOneWidget);
    expect(find.text('Chưa duyệt mục nào để gửi'), findsOneWidget);
    final initialButton =
        tester.widget<FilledButton>(find.byType(FilledButton).last);
    expect(initialButton.onPressed, isNull);

    // Tap Duyệt
    await tester.ensureVisible(find.text('Duyệt'));
    await tester.tap(find.text('Duyệt'));
    await tester.pumpAndSettle();

    // 3. Now it should show both "Đã duyệt" and "Bỏ duyệt", send button enabled
    expect(find.text('Đã duyệt'), findsWidgets);
    expect(find.text('Bỏ duyệt'), findsOneWidget);
    expect(find.text('Bỏ duyệt tất cả'), findsNothing);
    expect(find.text('Gửi báo cáo'), findsOneWidget);
    expect(find.byIcon(Icons.send_rounded), findsOneWidget);
    final approvedButton =
        tester.widget<FilledButton>(find.byType(FilledButton).last);
    expect(approvedButton.onPressed, isNotNull);

    // Tap Bỏ duyệt
    await tester.ensureVisible(find.text('Bỏ duyệt'));
    await tester.tap(find.text('Bỏ duyệt'));
    await tester.pumpAndSettle();

    // 4. Returns to "Duyệt", send button disabled again, and drafts deleted
    expect(find.text('Duyệt'), findsOneWidget);
    expect(find.text('Bỏ duyệt'), findsNothing);
    expect(find.text('Chưa duyệt mục nào để gửi'), findsOneWidget);
    final unapprovedButton =
        tester.widget<FilledButton>(find.byType(FilledButton).last);
    expect(unapprovedButton.onPressed, isNull);
    expect(mockTeacher.deletedReportIds, contains('draft-123'));
  });

  testWidgets('ReviewScreen opens full-screen edit form and saves content',
      (WidgetTester tester) async {
    final extraction = const ExtractionData(
      transcript: 'Hôm nay các bé ăn cơm ngoan.',
      childExtractions: {
        'child-1': {
          'meals': 'Ăn hết 2 bát cơm',
          'sleeping': 'Ngủ từ 12:00 đến 13:45, ngủ ngon, không quấy khóc.',
        },
      },
    );

    tester.view.physicalSize = const Size(1080, 1920);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(() {
      tester.view.resetPhysicalSize();
      tester.view.resetDevicePixelRatio();
    });

    await tester.pumpWidget(
      MaterialApp(
        home: ReviewScreen(
          classId: 'class-1',
          className: 'Lớp Mầm A',
          extraction: extraction,
          transcript: 'Hôm nay các bé ăn cơm ngoan.',
          voiceRecord: const VoiceRecord(id: 'voice-1', status: 'completed'),
          repository: MockDashboardRepository(),
          teacherRepository: MockTeacherRepo(),
          onBack: () {},
          onCompleted: () {},
        ),
      ),
    );

    await tester.pumpAndSettle();

    // Check Chỉnh sửa button is rendered
    expect(find.text('Chỉnh sửa'), findsOneWidget);
    await tester.tap(find.text('Chỉnh sửa'));
    await tester.pumpAndSettle();

    expect(find.text('Chỉnh sửa báo cáo'), findsOneWidget);
    expect(find.byType(BottomSheet), findsNothing);
    expect(find.text('Thời lượng (phút)'), findsOneWidget);
    expect(
      tester
          .widget<TextField>(
              find.byKey(const ValueKey('sleep-duration-minutes')))
          .controller
          ?.text,
      '105',
    );
    expect(
      tester
          .widget<TextField>(
              find.byKey(const ValueKey('sleep-duration-minutes')))
          .controller
          ?.text,
      '105',
    );
    expect(find.text('Lưu thay đổi'), findsOneWidget);
    expect(find.textContaining('/500 ký tự'), findsOneWidget);

    // Tap Lưu thay đổi
    await tester.tap(find.text('Lưu thay đổi'));
    await tester.pumpAndSettle();

    // Verify modal is closed
    expect(find.text('Lưu thay đổi'), findsNothing);
    expect(find.textContaining('105 phút'), findsOneWidget);
  });

  testWidgets('assigning an unmatched segment leaves it pending for review',
      (tester) async {
    final extraction = const ExtractionData(
      transcript: 'Hôm nay Minh An ăn cơm. Chiều bé vẽ tranh mùa thu.',
      childExtractions: {
        'child-1': {'meals': 'Ăn cơm ngoan'},
      },
      rawJson: {
        'unmatched_segments': [
          {
            'text': 'Chiều bé vẽ tranh mùa thu.',
            'extraction': {'activities': 'Vẽ tranh mùa thu'},
          },
        ],
      },
    );
    await tester.pumpWidget(MaterialApp(
      home: ReviewScreen(
        classId: 'class-1',
        className: 'Lớp Mầm A',
        extraction: extraction,
        repository: MockDashboardRepository(),
        teacherRepository: MockTeacherRepo(),
        onBack: () {},
        onCompleted: () {},
      ),
    ));
    await tester.pumpAndSettle();
    expect(find.text('Chưa xác định bé'), findsOneWidget);

    await tester.ensureVisible(find.text('Gán đoạn này'));
    await tester.tap(find.text('Gán đoạn này'));
    await tester.pumpAndSettle();
    expect(find.text('Gán đoạn ghi'), findsOneWidget);
    expect(find.text('Cả lớp Mầm A'), findsOneWidget);
    await tester.tap(find.text('Bé Nguyễn Văn A').last);
    await tester.pumpAndSettle();

    expect(find.text('Đã duyệt'), findsNothing);
    expect(find.text('Duyệt'), findsNWidgets(2));
    expect(find.text('Chưa duyệt mục nào để gửi'), findsOneWidget);
  });

  testWidgets('review remains scrollable at 320dp and 200% text scale',
      (tester) async {
    tester.view.physicalSize = const Size(320, 844);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(MediaQuery(
      data: const MediaQueryData(textScaler: TextScaler.linear(2)),
      child: MaterialApp(
        home: ReviewScreen(
          classId: 'class-1',
          className: 'Lớp Mầm A',
          extraction: const ExtractionData(
            transcript: 'Hôm nay Minh An ăn hết suất cơm và ngủ trưa ngon.',
            childExtractions: {
              'child-1': {
                'meals': 'Ăn hết suất cơm với thịt kho và canh bí.',
                'sleeping': 'Ngủ từ 12:00 đến 13:45, ngủ ngon.',
                'activities': 'Vẽ tranh mùa thu và vui chơi với các bạn.',
              },
            },
          ),
          repository: MockDashboardRepository(),
          teacherRepository: MockTeacherRepo(),
          onBack: () {},
          onCompleted: () {},
        ),
      ),
    ));
    await tester.pumpAndSettle();

    expect(find.text('Xem lại báo cáo'), findsOneWidget);
    expect(find.text('Duyệt'), findsOneWidget);
    expect(
        MediaQuery.textScalerOf(
                tester.element(find.text('Văn bản đã phân tích')))
            .scale(1),
        2);
    expect(tester.takeException(), isNull);
  });

  testWidgets(
      'ReviewScreen does not display missing fields and leaves note empty',
      (WidgetTester tester) async {
    final extraction = const ExtractionData(
      transcript: 'Hôm nay bé ăn rất ngoan hết suất.',
      childExtractions: {
        'child-1': {
          'meals': 'Ăn rất ngoan hết suất',
          // sleeping, activities, mood, health not provided
          // notes not provided
        },
      },
    );

    await tester.pumpWidget(
      MaterialApp(
        home: ReviewScreen(
          classId: 'class-1',
          className: 'Lớp Mầm A',
          extraction: extraction,
          repository: MockDashboardRepository(),
          onBack: () {},
          onCompleted: () {},
        ),
      ),
    );

    await tester.pumpAndSettle();

    // Verify meals is extracted
    expect(find.textContaining('Ăn rất ngoan hết suất'), findsOneWidget);

    // Verify missing fields are NOT rendered
    expect(find.textContaining('Giấc ngủ:'), findsNothing);
    expect(find.textContaining('Hoạt động:'), findsNothing);
    expect(find.textContaining('Tâm trạng:'), findsNothing);
    expect(find.textContaining('Sức khỏe:'), findsNothing);

    // Verify Ghi chú is NOT rendered because it was left empty
    expect(find.textContaining('Ghi chú:'), findsNothing);
  });

  testWidgets(
      'ReviewScreen displays audio player card above analyzed text card when recordedBytes is provided',
      (WidgetTester tester) async {
    final extraction = const ExtractionData(
      transcript: 'Hôm nay các bé ăn cơm ngoan.',
      childExtractions: {
        'child-1': {'meals': 'Ăn hết suất'},
      },
    );

    tester.view.physicalSize = const Size(1080, 1920);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(() {
      tester.view.resetPhysicalSize();
      tester.view.resetDevicePixelRatio();
    });

    final mockTeacher = MockTeacherRepo();
    final dummyBytes = Uint8List.fromList([0, 1, 2, 3, 4]);

    await tester.pumpWidget(
      MaterialApp(
        home: ReviewScreen(
          classId: 'class-1',
          className: 'Lớp Mầm A',
          extraction: extraction,
          recordedBytes: dummyBytes,
          repository: MockDashboardRepository(),
          teacherRepository: mockTeacher,
          onBack: () {},
          onCompleted: () {},
        ),
      ),
    );

    await tester.pump();
    await tester.pump(const Duration(milliseconds: 200));

    // Verify audio player card is rendered
    expect(find.text('Bản ghi gốc'), findsOneWidget);

    // Verify Analyzed Text card is also rendered below it
    expect(find.text('Văn bản đã phân tích'), findsOneWidget);
  });

  testWidgets(
      'ReviewScreen requires all items to be approved or discarded before enabling send button',
      (WidgetTester tester) async {
    final extraction = const ExtractionData(
      transcript: 'Hôm nay các bé ăn cơm ngoan. Bé Lan vẽ hoa rất đẹp.',
      classWideExtraction: {
        'meals': 'Ăn hết cơm',
      },
      childExtractions: {
        'child-1': {
          'activities': 'Vẽ hoa đẹp',
        },
      },
    );

    tester.view.physicalSize = const Size(1080, 1920);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(() {
      tester.view.resetPhysicalSize();
      tester.view.resetDevicePixelRatio();
    });

    final mockTeacher = MockTeacherRepo();

    await tester.pumpWidget(
      MaterialApp(
        home: ReviewScreen(
          classId: 'class-1',
          className: 'Lớp Mầm A',
          extraction: extraction,
          transcript: 'Hôm nay các bé ăn cơm ngoan. Bé Lan vẽ hoa rất đẹp.',
          voiceRecord: const VoiceRecord(id: 'voice-1', status: 'completed'),
          repository: MockDashboardRepository(),
          teacherRepository: mockTeacher,
          onBack: () {},
          onCompleted: () {},
        ),
      ),
    );

    await tester.pumpAndSettle();

    // 1. Initial state: 2 items, none approved -> Send button disabled
    expect(find.text('Chưa duyệt mục nào để gửi'), findsOneWidget);
    var sendButton =
        tester.widget<FilledButton>(find.byType(FilledButton).last);
    expect(sendButton.onPressed, isNull);

    // 2. Approve ONLY the first item ("Chung cả lớp")
    final approveButtons = find.text('Duyệt');
    expect(approveButtons, findsNWidgets(2));
    await tester.ensureVisible(approveButtons.first);
    await tester.tap(approveButtons.first);
    await tester.pumpAndSettle();

    // Now 1 item is approved, but 1 item is STILL pending!
    // Send button must still be disabled, with text showing remaining pending items
    expect(find.text('Còn 1 mục chưa duyệt hoặc loại bỏ'), findsOneWidget);
    expect(
        find.text(
            'Còn 1 mục chưa xử lý. Vui lòng duyệt hoặc loại bỏ tất cả các mục để có thể gửi.'),
        findsOneWidget);
    sendButton = tester.widget<FilledButton>(find.byType(FilledButton).last);
    expect(sendButton.onPressed, isNull);

    // 3. Discard the second item ("Loại bỏ")
    final discardButtons = find.text('Loại bỏ');
    expect(discardButtons, findsWidgets);
    await tester.ensureVisible(discardButtons.last);
    await tester.tap(discardButtons.last);
    await tester.pumpAndSettle();

    // Now all items are processed (1 approved, 1 discarded) -> Send button MUST be enabled!
    expect(find.text('Gửi báo cáo'), findsOneWidget);
    expect(find.byIcon(Icons.send_rounded), findsOneWidget);
    sendButton = tester.widget<FilledButton>(find.byType(FilledButton).last);
    expect(sendButton.onPressed, isNotNull);

    // 4. Restore the discarded item ("Hoàn tác")
    await tester.ensureVisible(find.text('Hoàn tác'));
    await tester.tap(find.text('Hoàn tác'));
    await tester.pumpAndSettle();

    // Returns to pending -> Send button disabled again
    expect(find.text('Còn 1 mục chưa duyệt hoặc loại bỏ'), findsOneWidget);
    sendButton = tester.widget<FilledButton>(find.byType(FilledButton).last);
    expect(sendButton.onPressed, isNull);

    // 5. Approve the second item
    final secondApprove = find.text('Duyệt');
    await tester.ensureVisible(secondApprove.first);
    await tester.tap(secondApprove.first);
    await tester.pumpAndSettle();

    // Both items are approved -> stays on Xem lại báo cáo with Gửi báo cáo enabled
    expect(find.text('Duyệt báo cáo cả lớp'), findsNothing);
    expect(find.text('Gửi báo cáo'), findsOneWidget);
    expect(find.byIcon(Icons.send_rounded), findsOneWidget);
    sendButton = tester.widget<FilledButton>(find.byType(FilledButton).last);
    expect(sendButton.onPressed, isNotNull);
  });

  testWidgets(
      'ReviewScreen unified flow with 3+ targets (2 children + classwide) via Duyệt tất cả and confirmation dialog',
      (WidgetTester tester) async {
    tester.view.physicalSize = const Size(1080, 1920);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(() {
      tester.view.resetPhysicalSize();
      tester.view.resetDevicePixelRatio();
    });

    final mockTeacher = MockTeacherRepo(uniqueDraftIdsPerItem: true);
    final extraction = const ExtractionData(
      transcript: 'Bé Bi ăn ngon. Bé Bông chơi ngoan. Cả lớp ngủ ngon.',
      classWideExtraction: {
        'sleeping': 'Ngủ ngon',
      },
      childExtractions: {
        'child-1': {'meals': 'Ăn ngon'},
        'child-2': {'activities': 'Chơi ngoan'},
      },
    );

    await tester.pumpWidget(
      MaterialApp(
        home: ReviewScreen(
          classId: 'class-1',
          className: 'Lớp Mầm A',
          extraction: extraction,
          transcript: extraction.transcript,
          voiceRecord: const VoiceRecord(id: 'voice-1', status: 'completed'),
          repository: MockDashboardRepository(),
          teacherRepository: mockTeacher,
          onBack: () {},
          onCompleted: () {},
        ),
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.text('Duyệt tất cả'));
    await tester.pumpAndSettle();

    expect(find.text('Duyệt báo cáo cả lớp'), findsNothing);
    expect(find.text('Xem lại báo cáo'), findsOneWidget);
    expect(find.text('Gửi báo cáo'), findsOneWidget);
    expect(find.byIcon(Icons.send_rounded), findsOneWidget);
    expect(tester.takeException(), isNull);

    await tester.ensureVisible(find.text('Gửi báo cáo'));
    await tester.tap(find.text('Gửi báo cáo'));
    await tester.pumpAndSettle();

    expect(find.text('Xác nhận muốn gửi thông báo'), findsOneWidget);
    expect(find.text('Hủy'), findsOneWidget);
    expect(find.text('Xác nhận'), findsOneWidget);

    await tester.tap(find.text('Hủy'));
    await tester.pumpAndSettle();

    expect(find.text('Xác nhận muốn gửi thông báo'), findsNothing);
    expect(mockTeacher.sentReportIds, isEmpty);
    expect(find.text('Xem lại báo cáo'), findsOneWidget);

    await tester.ensureVisible(find.text('Gửi báo cáo'));
    await tester.tap(find.text('Gửi báo cáo'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Xác nhận'));
    await tester.pumpAndSettle();

    expect(find.text('Đã gửi thành công.'), findsOneWidget);
    expect(find.text('Về tổng quan lớp'), findsOneWidget);
    expect(
      mockTeacher.sentReportIds,
      unorderedEquals(['draft-classwide', 'draft-child-1', 'draft-child-2']),
    );
    expect(tester.takeException(), isNull);
  });

  testWidgets(
      'ReviewScreen stays on Xem lại báo cáo when 2 children are approved before classwide',
      (WidgetTester tester) async {
    tester.view.physicalSize = const Size(1080, 1920);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(() {
      tester.view.resetPhysicalSize();
      tester.view.resetDevicePixelRatio();
    });

    final mockTeacher = MockTeacherRepo(uniqueDraftIdsPerItem: true);
    final extraction = const ExtractionData(
      transcript: 'Bé Bi ăn ngon. Bé Bông chơi ngoan. Cả lớp ngủ ngon.',
      classWideExtraction: {'sleeping': 'Ngủ ngon'},
      childExtractions: {
        'child-1': {'meals': 'Ăn ngon'},
        'child-2': {'activities': 'Chơi ngoan'},
      },
    );

    await tester.pumpWidget(
      MaterialApp(
        home: ReviewScreen(
          classId: 'class-1',
          className: 'Lớp Mầm A',
          extraction: extraction,
          transcript: extraction.transcript,
          voiceRecord: const VoiceRecord(id: 'voice-1', status: 'completed'),
          repository: MockDashboardRepository(),
          teacherRepository: mockTeacher,
          onBack: () {},
          onCompleted: () {},
        ),
      ),
    );
    await tester.pumpAndSettle();

    // Approve the 2 child cards first (index 1 and index 2), then classwide (index 0).
    // After each tap, the tapped button disappears from the pending list.
    final approveButtons = find.text('Duyệt');
    expect(approveButtons, findsNWidgets(3));

    await tester.ensureVisible(approveButtons.at(1));
    await tester.tap(approveButtons.at(1));
    await tester.pumpAndSettle();

    await tester.ensureVisible(find.text('Duyệt').at(1));
    await tester.tap(find.text('Duyệt').at(1));
    await tester.pumpAndSettle();

    await tester.ensureVisible(find.text('Duyệt').first);
    await tester.tap(find.text('Duyệt').first);
    await tester.pumpAndSettle();

    expect(find.text('Duyệt báo cáo cả lớp'), findsNothing);
    expect(find.text('Xem lại báo cáo'), findsOneWidget);
    expect(find.text('Gửi báo cáo'), findsOneWidget);
    expect(find.byIcon(Icons.send_rounded), findsOneWidget);
    final sendButton =
        tester.widget<FilledButton>(find.byType(FilledButton).last);
    expect(sendButton.onPressed, isNotNull);
    expect(tester.takeException(), isNull);
  });

  testWidgets(
      'ReviewScreen uses unified confirmation dialog and DoneScreenView for single classwide-only item',
      (WidgetTester tester) async {
    tester.view.physicalSize = const Size(1080, 1920);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(() {
      tester.view.resetPhysicalSize();
      tester.view.resetDevicePixelRatio();
    });

    final mockTeacher = MockTeacherRepo(uniqueDraftIdsPerItem: true);
    final extraction = const ExtractionData(
      transcript: 'Hôm nay cả lớp ăn ngon, ngủ ngon.',
      classWideExtraction: {
        'meals': 'Ăn ngon',
        'sleeping': 'Ngủ ngon',
      },
    );

    await tester.pumpWidget(
      MaterialApp(
        home: ReviewScreen(
          classId: 'class-1',
          className: 'Lớp Mầm A',
          extraction: extraction,
          transcript: extraction.transcript,
          voiceRecord: const VoiceRecord(id: 'voice-1', status: 'completed'),
          repository: MockDashboardRepository(),
          teacherRepository: mockTeacher,
          onBack: () {},
          onCompleted: () {},
        ),
      ),
    );
    await tester.pumpAndSettle();

    await tester.ensureVisible(find.text('Duyệt'));
    await tester.tap(find.text('Duyệt'));
    await tester.pumpAndSettle();

    expect(find.text('Duyệt báo cáo cả lớp'), findsNothing);
    expect(find.text('Gửi báo cáo'), findsOneWidget);
    expect(find.byIcon(Icons.send_rounded), findsOneWidget);

    await tester.ensureVisible(find.text('Gửi báo cáo'));
    await tester.tap(find.text('Gửi báo cáo'));
    await tester.pumpAndSettle();

    expect(find.text('Xác nhận muốn gửi thông báo'), findsOneWidget);
    await tester.tap(find.text('Xác nhận'));
    await tester.pumpAndSettle();

    expect(find.text('Đã gửi thành công.'), findsOneWidget);
    expect(mockTeacher.sentReportIds, ['draft-classwide']);
    expect(tester.takeException(), isNull);
  });

  testWidgets(
      'ReviewScreen displays skipped review summary with 2 children after skipping unmatched segment',
      (WidgetTester tester) async {
    tester.view.physicalSize = const Size(1080, 1920);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(() {
      tester.view.resetPhysicalSize();
      tester.view.resetDevicePixelRatio();
    });

    final mockTeacher = MockTeacherRepo(uniqueDraftIdsPerItem: true);
    final extraction = const ExtractionData(
      transcript: 'Bé Bi ăn ngon. Bé Bông ngủ ngon. Vẽ tranh mùa thu.',
      childExtractions: {
        'child-1': {'meals': 'Ăn ngon'},
        'child-2': {'sleeping': 'Ngủ ngon'},
      },
      rawJson: {
        'unmatched_segments': [
          {
            'text': 'vẽ tranh mùa thu',
            'extraction': {'activities': 'Vẽ tranh mùa thu.'},
          },
        ],
      },
    );

    await tester.pumpWidget(
      MaterialApp(
        home: ReviewScreen(
          classId: 'class-1',
          className: 'Lớp Mầm A',
          extraction: extraction,
          transcript: extraction.transcript,
          voiceRecord: const VoiceRecord(id: 'voice-1', status: 'completed'),
          repository: MockDashboardRepository(),
          teacherRepository: mockTeacher,
          onBack: () {},
          onCompleted: () {},
        ),
      ),
    );
    await tester.pumpAndSettle();

    await tester.ensureVisible(find.text('Bỏ qua đoạn này'));
    await tester.tap(find.text('Bỏ qua đoạn này'));
    await tester.pumpAndSettle();

    expect(find.text('Đoạn chưa rõ “vẽ tranh mùa thu” đã được bỏ qua.'),
        findsOneWidget);
    expect(find.text('Bé Nguyễn Văn A (Bi)'), findsOneWidget);
    expect(find.text('Bé Trần Thị B (Bông)'), findsOneWidget);
    expect(find.text('Xử lý lại đoạn ghi'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets(
      'ReviewScreen shows duplicate first-name warning banner and highlights duplicate child cards',
      (WidgetTester tester) async {
    const extraction = ExtractionData(
      transcript: 'Hôm nay Minh An ăn hết cơm, Gia An ngủ ngon, Hoàng Minh chơi vui.',
      childExtractions: {
        'child-1': {'meals': 'Ăn hết cơm'},
        'child-2': {'sleeping': 'Ngủ ngon'},
        'child-3': {'activities': 'Chơi vui'},
      },
    );

    await tester.pumpWidget(
      MaterialApp(
        home: ReviewScreen(
          classId: 'class-1',
          className: 'Lớp Mầm A',
          extraction: extraction,
          transcript: extraction.transcript,
          voiceRecord: const VoiceRecord(id: 'voice-1', status: 'completed'),
          repository: _DuplicateNameDashboardRepository(),
          teacherRepository: MockTeacherRepo(uniqueDraftIdsPerItem: true),
          onBack: () {},
          onCompleted: () {},
        ),
      ),
    );
    await tester.pumpAndSettle();

    final warningBanner = find.byKey(const ValueKey('review-duplicate-name-warning'));
    expect(warningBanner, findsOneWidget);
    expect(
      find.descendant(
        of: warningBanner,
        matching: find.textContaining('An'),
      ),
      findsOneWidget,
    );

    final tiles = tester.widgetList<ObservationTile>(find.byType(ObservationTile)).toList();
    expect(tiles.length, 3);
    expect(tiles[0].hasDuplicateNameWarning, isTrue);
    expect(tiles[1].hasDuplicateNameWarning, isTrue);
    expect(tiles[2].hasDuplicateNameWarning, isFalse);

    final firstTileContext = tester.element(find.byType(ObservationTile).first);
    final warnTint = firstTileContext.k.warnTint;
    final firstSurface = tester.widget<SurfaceBox>(
      find.descendant(
        of: find.byType(ObservationTile).at(0),
        matching: find.byType(SurfaceBox),
      ),
    );
    final secondSurface = tester.widget<SurfaceBox>(
      find.descendant(
        of: find.byType(ObservationTile).at(1),
        matching: find.byType(SurfaceBox),
      ),
    );
    final thirdSurface = tester.widget<SurfaceBox>(
      find.descendant(
        of: find.byType(ObservationTile).at(2),
        matching: find.byType(SurfaceBox),
      ),
    );
    expect(firstSurface.color, warnTint);
    expect(secondSurface.color, warnTint);
    expect(thirdSurface.color, isNot(warnTint));

    // Discard one of the duplicate-name cards -> warning disappears.
    final firstDiscard = find.descendant(
      of: find.byType(ObservationTile).first,
      matching: find.text('Loại bỏ'),
    );
    await tester.ensureVisible(firstDiscard);
    await tester.tap(firstDiscard);
    await tester.pumpAndSettle();

    expect(warningBanner, findsNothing);
    final updatedTiles =
        tester.widgetList<ObservationTile>(find.byType(ObservationTile)).toList();
    expect(updatedTiles.every((tile) => !tile.hasDuplicateNameWarning), isTrue);
    expect(tester.takeException(), isNull);
  });

  testWidgets(
      'ReviewScreen does not show duplicate warning when children have distinct first names',
      (WidgetTester tester) async {
    const extraction = ExtractionData(
      transcript: 'Bé A ăn ngoan, bé B ngủ tốt.',
      childExtractions: {
        'child-1': {'meals': 'Ăn ngoan'},
        'child-2': {'sleeping': 'Ngủ tốt'},
      },
    );

    await tester.pumpWidget(
      MaterialApp(
        home: ReviewScreen(
          classId: 'class-1',
          className: 'Lớp Mầm A',
          extraction: extraction,
          transcript: extraction.transcript,
          voiceRecord: const VoiceRecord(id: 'voice-1', status: 'completed'),
          repository: MockDashboardRepository(),
          teacherRepository: MockTeacherRepo(uniqueDraftIdsPerItem: true),
          onBack: () {},
          onCompleted: () {},
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('review-duplicate-name-warning')), findsNothing);
    final tiles = tester.widgetList<ObservationTile>(find.byType(ObservationTile)).toList();
    expect(tiles.length, 2);
    expect(tiles.every((tile) => !tile.hasDuplicateNameWarning), isTrue);
    expect(tester.takeException(), isNull);
  });
}

class _DuplicateNameDashboardRepository extends MockDashboardRepository {
  @override
  Future<List<domain_child.Child>> getClassChildren(String classId) async {
    return [
      domain_child.Child(
        childId: 'child-1',
        classId: 'class-1',
        fullName: 'Nguyễn Minh An',
        nickname: 'Bi',
        dateOfBirth: DateTime(2020, 1, 1),
        gender: 'male',
      ),
      domain_child.Child(
        childId: 'child-2',
        classId: 'class-1',
        fullName: 'Trần Gia An',
        nickname: 'Bông',
        dateOfBirth: DateTime(2020, 2, 2),
        gender: 'female',
      ),
      domain_child.Child(
        childId: 'child-3',
        classId: 'class-1',
        fullName: 'Lê Hoàng Minh',
        nickname: 'Sóc',
        dateOfBirth: DateTime(2020, 3, 3),
        gender: 'male',
      ),
    ];
  }
}

class MockTeacherRepo extends TeacherRepository {
  MockTeacherRepo({this.uniqueDraftIdsPerItem = false});

  final bool uniqueDraftIdsPerItem;
  final List<String> deletedReportIds = [];
  final List<String> sentReportIds = [];
  Map<String, Map<String, String?>>? lastChildOverrides;
  Map<String, String?>? lastClassWideExtraction;

  @override
  Future<Map<String, dynamic>> approveItem({
    required String voiceRecordId,
    required String teacherId,
    required String kind,
    String? childId,
    String? classId,
    Map<String, String?>? extraction,
    Map<String, Map<String, String?>>? childOverrides,
    Map<String, String?>? classWideExtraction,
  }) async {
    lastChildOverrides = childOverrides;
    lastClassWideExtraction = classWideExtraction;
    if (uniqueDraftIdsPerItem) {
      final id = kind == 'classwide'
          ? 'draft-classwide'
          : 'draft-${childId ?? classId ?? kind}';
      return {
        'draft_report_ids': [id],
      };
    }
    return {
      'draft_report_ids': ['draft-123'],
    };
  }

  @override
  Future<Map<String, dynamic>> sendBatch({
    required String teacherId,
    List<String>? reportIds,
    String? classId,
    String? reportDate,
  }) async {
    if (reportIds != null) {
      sentReportIds.addAll(reportIds);
    }
    return {
      'sent': reportIds?.length ?? 0,
      'skipped': 0,
      'failed': 0,
    };
  }

  @override
  Future<void> deleteDraftReports(List<String> reportIds) async {
    deletedReportIds.addAll(reportIds);
  }
}

void _singleChildFlowRegressionTests() {
  const child = Child(
    id: 'child-1',
    name: 'Bé Nguyễn Văn A',
    nickname: 'Bi',
    status: ReportStatus.none,
    present: true,
    time: '',
    severity: Severity.none,
  );

  testWidgets(
      'single-child flow reads child_extractions when top-level fields are null',
      (tester) async {
    final mockTeacher = MockTeacherRepo(uniqueDraftIdsPerItem: true);
    final extraction = const ExtractionData(
      transcript: 'Bé Bi ăn hết hai bát và ngủ ngoan.',
      meals: null,
      sleeping: null,
      childExtractions: {
        'child-1': {
          'meals': 'Ăn hết hai bát cơm',
          'sleeping': 'Ngủ ngoan',
        },
      },
    );

    await tester.pumpWidget(
      MaterialApp(
        home: ReviewScreen(
          mode: RecordMode.child,
          child: child,
          classId: 'class-1',
          className: 'Lớp Mầm A',
          extraction: extraction,
          voiceRecord: const VoiceRecord(id: 'voice-1', status: 'completed'),
          repository: MockDashboardRepository(),
          teacherRepository: mockTeacher,
          onBack: () {},
          onCompleted: () {},
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Ăn hết hai bát cơm'), findsOneWidget);
    expect(find.text('Ngủ ngoan'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets(
      'single-child approval forwards classWideExtraction to the backend call',
      (tester) async {
    final mockTeacher = MockTeacherRepo(uniqueDraftIdsPerItem: true);
    const extraction = ExtractionData(
      transcript: 'Bé Bi ăn hết hai bát.',
      childExtractions: {
        'child-1': {'meals': 'Ăn hết hai bát cơm'},
      },
      classWideExtraction: {'activities': 'Vẽ tranh'},
    );

    await tester.pumpWidget(
      MaterialApp(
        home: ReviewScreen(
          mode: RecordMode.child,
          child: child,
          classId: 'class-1',
          className: 'Lớp Mầm A',
          extraction: extraction,
          voiceRecord: const VoiceRecord(id: 'voice-1', status: 'completed'),
          repository: MockDashboardRepository(),
          teacherRepository: mockTeacher,
          onBack: () {},
          onCompleted: () {},
        ),
      ),
    );
    await tester.pumpAndSettle();

    await tester.ensureVisible(find.text('Duyệt'));
    await tester.tap(find.text('Duyệt'));
    await tester.pumpAndSettle();

    expect(mockTeacher.lastClassWideExtraction?['activities'], 'Vẽ tranh');
  });

  testWidgets(
      'ReviewScreen displays multiple audio player cards when recordedClips has 2 clips',
      (WidgetTester tester) async {
    const extraction = ExtractionData(
      transcript: 'Đoạn 1 và đoạn 2.',
      childExtractions: {
        'child-1': {'meals': 'Ăn hết cơm'},
      },
    );

    final clip1 = Uint8List.fromList([1, 2, 3, 4]);
    final clip2 = Uint8List.fromList([5, 6, 7, 8]);

    await tester.pumpWidget(
      MaterialApp(
        home: ReviewScreen(
          classId: 'class-1',
          className: 'Lớp Mầm A',
          extraction: extraction,
          recordedClips: [clip1, clip2],
          repository: MockDashboardRepository(),
          teacherRepository: MockTeacherRepo(),
          onBack: () {},
          onCompleted: () {},
        ),
      ),
    );
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 200));

    expect(find.byKey(const ValueKey('review-audio-clip-0')), findsOneWidget);
    expect(find.byKey(const ValueKey('review-audio-clip-1')), findsNothing);
    expect(find.text('Đoạn 1'), findsOneWidget);
    expect(find.text('Đoạn 2'), findsNothing);
    final toggleButton = find.byKey(const ValueKey('review-audio-clips-toggle'));
    expect(toggleButton, findsOneWidget);
    expect(find.text('Xem thêm (1 đoạn khác)'), findsOneWidget);

    await tester.tap(toggleButton);
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 200));

    expect(find.byKey(const ValueKey('review-audio-clip-1')), findsOneWidget);
    expect(find.text('Đoạn 2'), findsOneWidget);
    expect(find.text('Thu gọn'), findsOneWidget);

    await tester.tap(toggleButton);
    await tester.pump();

    expect(find.byKey(const ValueKey('review-audio-clip-1')), findsNothing);
    expect(find.text('Xem thêm (1 đoạn khác)'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
