import 'package:adark_frontend/data/repositories/http_dashboard_repository.dart';
import 'package:adark_frontend/domain/entities/child/child.dart';
import 'package:adark_frontend/domain/entities/child/child_overview.dart';
import 'package:adark_frontend/domain/entities/health/child_health_examination.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/screens/parent/profile/parent_child_sheets.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/theme.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

class _FakeHealthExamRepo extends HttpDashboardRepository {
  _FakeHealthExamRepo({
    this.records = const [],
    this.shouldThrow = false,
  });

  List<ChildHealthExamination> records;
  bool shouldThrow;
  int calls = 0;

  @override
  Future<List<ChildHealthExamination>> getChildHealthExaminations(
    String childId,
  ) async {
    calls++;
    if (shouldThrow) {
      throw Exception('network error');
    }
    return records;
  }
}

ChildOverview _sampleOverview() {
  return ChildOverview(
    child: Child(
      childId: 'child-1',
      classId: 'class-1',
      fullName: 'Nguyễn Minh Anh',
      nickname: 'Bông',
      dateOfBirth: DateTime(2021, 3, 15),
      allergyStatus: 'present',
      medicalAllergies: 'Đậu phộng',
    ),
    className: 'Mầm 1',
    teacherName: 'Cô Nguyễn Thị Lan',
    teacherPhone: '0987654321',
  );
}

Future<void> _pumpSheet(
  WidgetTester tester,
  _FakeHealthExamRepo repo,
) async {
  tester.view.physicalSize = const Size(480, 1200);
  tester.view.devicePixelRatio = 1.0;
  addTearDown(tester.view.reset);

  await tester.pumpWidget(
    MaterialApp(
      theme: kinderTheme(),
      home: Scaffold(
        body: GardenVoiceScope(
          child: ParentChildInfoSheet(
            overview: _sampleOverview(),
            parentId: 'parent-1',
            repository: repo,
            onChildUpdated: (_) {},
            onHealthUpdated: (_) {},
          ),
        ),
      ),
    ),
  );
  await tester.pumpAndSettle();
}

void main() {
  testWidgets(
    'Hiển thị sổ sức khỏe dưới giáo viên chủ nhiệm, không có Người ghi nhận và mở được lịch sử đo',
    (tester) async {
      final repo = _FakeHealthExamRepo(
        records: [
          ChildHealthExamination(
            id: 'exam-2',
            examinationDate: DateTime(2026, 11, 15),
            height: 108.5,
            weight: 18.2,
            bmi: 15.5,
            healthCategory: 'NORMAL',
            healthCategoryLabel: 'Bình thường',
            generalConclusion: 'Bé phát triển thể chất tốt.',
          ),
          ChildHealthExamination(
            id: 'exam-1',
            examinationDate: DateTime(2026, 8, 15),
            height: 107.0,
            weight: 17.8,
            bmi: 15.5,
            healthCategory: 'NORMAL',
            healthCategoryLabel: 'Bình thường',
          ),
        ],
      );

      await _pumpSheet(tester, repo);

      expect(find.text('Ngày sinh'), findsOneWidget);
      expect(find.text('Giáo viên chủ nhiệm'), findsOneWidget);
      expect(find.text('Sổ sức khỏe của bé'), findsOneWidget);
      expect(find.text('Đợt đo: 15/11/2026'), findsOneWidget);
      expect(find.text('Bình thường'), findsOneWidget);
      expect(find.text('+1.5 cm'), findsOneWidget);
      expect(find.text('+0.4 kg'), findsOneWidget);
      expect(find.text('Bé phát triển thể chất tốt.'), findsOneWidget);
      expect(find.textContaining('Người ghi nhận'), findsNothing);

      // Vị trí nằm dưới Giáo viên chủ nhiệm và phía trên Hồ sơ sức khỏe.
      final teacherY = tester.getTopLeft(find.text('Giáo viên chủ nhiệm')).dy;
      final healthBookY =
          tester.getTopLeft(find.byKey(const ValueKey('child-health-book-section'))).dy;
      final allergyCardY = tester.getTopLeft(find.text('Hồ sơ sức khỏe')).dy;
      expect(healthBookY, greaterThan(teacherY));
      expect(allergyCardY, greaterThan(healthBookY));

      // Mở danh sách các đợt đo trước.
      expect(find.text('15/08/2026'), findsNothing);
      await tester.tap(find.text('Xem các đợt đo trước (1 đợt)'));
      await tester.pumpAndSettle();
      expect(find.text('15/08/2026'), findsOneWidget);
      expect(find.text('107 cm · 17.8 kg · BMI 15.5'), findsOneWidget);
    },
  );

  testWidgets('Hiển thị trạng thái trống khi bé chưa có số liệu khám',
      (tester) async {
    final repo = _FakeHealthExamRepo(records: const []);
    await _pumpSheet(tester, repo);

    expect(find.text('Chưa có đợt đo'), findsOneWidget);
    expect(find.text('Chưa cập nhật'), findsOneWidget);
    expect(find.text('Chưa có số liệu khám định kỳ'), findsOneWidget);
  });

  testWidgets('Hiển thị lỗi và cho phép thử lại khi tải sổ sức khỏe thất bại',
      (tester) async {
    final repo = _FakeHealthExamRepo(shouldThrow: true);
    await _pumpSheet(tester, repo);

    expect(find.text('Không tải được sổ sức khỏe'), findsOneWidget);
    expect(find.text('Thử lại'), findsOneWidget);

    repo.shouldThrow = false;
    repo.records = [
      ChildHealthExamination(
        id: 'exam-1',
        examinationDate: DateTime(2026, 11, 15),
        height: 105.0,
        weight: 14.1,
        bmi: 12.8,
        healthCategory: 'UNDERWEIGHT',
        healthCategoryLabel: 'Suy dinh dưỡng',
      ),
    ];

    await tester.tap(find.text('Thử lại'));
    await tester.pumpAndSettle();

    expect(repo.calls, 2);
    expect(find.text('Suy dinh dưỡng'), findsOneWidget);
    expect(find.text('Đợt đo: 15/11/2026'), findsOneWidget);
  });
}

