import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:adark_frontend/data/repositories/http_report_response_repository.dart';
import 'package:adark_frontend/domain/entities/report/report_response.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/widgets/report_discussion_section.dart';

class _FakeReportResponseRepository extends HttpReportResponseRepository {
  _FakeReportResponseRepository(this.responses) : super(baseUrl: 'http://mock');

  List<ReportResponse> responses;
  final List<String> unsentCalledIds = [];

  @override
  Future<List<ReportResponse>> getResponses(
    String reportId, {
    bool markRead = true,
  }) async {
    return List.from(responses);
  }

  @override
  Future<ReportResponse> unsendResponse(
    String responseId, {
    String? audioUrl,
  }) async {
    unsentCalledIds.add(responseId);
    final idx = responses.indexWhere((r) => r.responseId == responseId);
    final existing = responses[idx];
    final updated = ReportResponse(
      responseId: existing.responseId,
      dailyReportId: existing.dailyReportId,
      childId: existing.childId,
      authorUserId: existing.authorUserId,
      authorRole: existing.authorRole,
      authorName: existing.authorName,
      authorAvatarUrl: existing.authorAvatarUrl,
      content: '',
      imageUrl: null,
      hasImage: false,
      audioUrl: null,
      audioDuration: null,
      hasAudio: false,
      isRead: true,
      isResolved: existing.isResolved,
      resolvedAt: existing.resolvedAt,
      isUnsent: true,
      unsentAt: DateTime.utc(2026, 12, 4, 10, 55),
      createdAt: existing.createdAt,
      updatedAt: existing.updatedAt,
    );
    responses[idx] = updated;
    return updated;
  }
}

void main() {
  group('ReportResponse Entity Unsent Support', () {
    test('fromJson and toJson round-trip preserves is_unsent and unsent_at', () {
      final json = {
        'response_id': 'resp-1',
        'daily_report_id': 'rep-1',
        'author_role': 'parent',
        'author_name': 'Mẹ An',
        'content': '',
        'is_read': true,
        'is_resolved': false,
        'is_unsent': true,
        'unsent_at': '2026-12-04T10:55:00.000Z',
        'created_at': '2026-12-04T10:50:00.000Z',
      };

      final entity = ReportResponse.fromJson(json);
      expect(entity.isUnsent, isTrue);
      expect(entity.unsentAt, DateTime.utc(2026, 12, 4, 10, 55));

      final encoded = entity.toJson();
      expect(encoded['is_unsent'], isTrue);
      expect(encoded['unsent_at'], '2026-12-04T10:55:00.000Z');
    });
  });

  group('ReportDiscussionSection Unsend Message', () {
    testWidgets(
      'long press on own message opens action sheet, confirms, and shows unsent bubble',
      (tester) async {
        final initialMsg = ReportResponse(
          responseId: 'resp-own-1',
          dailyReportId: 'rep-1',
          authorRole: 'parent',
          authorName: 'Mẹ An',
          content: 'Tin nhắn gửi nhầm',
          isRead: false,
          isResolved: false,
          createdAt: DateTime(2026, 12, 4, 10, 0),
        );
        final repo = _FakeReportResponseRepository([initialMsg]);

        await tester.pumpWidget(
          MaterialApp(
            home: Scaffold(
              body: SingleChildScrollView(
                child: ReportDiscussionSection(
                  reportId: 'rep-1',
                  childName: 'Bé An',
                  teacherName: 'Cô Mai',
                  isTeacher: false,
                  repository: repo,
                  initialResponses: [initialMsg],
                ),
              ),
            ),
          ),
        );

        expect(find.text('Tin nhắn gửi nhầm'), findsOneWidget);

        // Long press vào bong bóng tin nhắn của mình
        await tester.longPress(find.text('Tin nhắn gửi nhầm'));
        await tester.pumpAndSettle();

        // Chạm tùy chọn "Gỡ tin nhắn" trên bottom sheet
        final actionTile =
            find.byKey(const ValueKey('unsend-action-tile-resp-own-1'));
        expect(actionTile, findsOneWidget);
        await tester.tap(actionTile);
        await tester.pumpAndSettle();

        // Xác nhận trong dialog
        final confirmBtn =
            find.byKey(const ValueKey('confirm-unsend-btn-resp-own-1'));
        expect(confirmBtn, findsOneWidget);
        await tester.tap(confirmBtn);
        await tester.pumpAndSettle();

        expect(repo.unsentCalledIds, ['resp-own-1']);
        expect(find.text('Tin nhắn gửi nhầm'), findsNothing);
        expect(find.text('Bạn đã gỡ một tin nhắn'), findsOneWidget);

        // Dispose timer sạch sẽ
        await tester.pumpWidget(const SizedBox.shrink());
      },
    );

    testWidgets(
      'received unsent message shows neutral text and hides resolve button for teacher',
      (tester) async {
        final unsentParentMsg = ReportResponse(
          responseId: 'resp-parent-unsent',
          dailyReportId: 'rep-1',
          authorRole: 'parent',
          authorName: 'Mẹ An',
          content: '',
          isRead: true,
          isResolved: false,
          isUnsent: true,
          unsentAt: DateTime(2026, 12, 4, 10, 5),
          createdAt: DateTime(2026, 12, 4, 10, 0),
        );
        final repo = _FakeReportResponseRepository([unsentParentMsg]);

        await tester.pumpWidget(
          MaterialApp(
            home: Scaffold(
              body: SingleChildScrollView(
                child: ReportDiscussionSection(
                  reportId: 'rep-1',
                  childName: 'Bé An',
                  teacherName: 'Cô Mai',
                  isTeacher: true,
                  repository: repo,
                  initialResponses: [unsentParentMsg],
                ),
              ),
            ),
          ),
        );

        expect(find.text('Tin nhắn đã bị gỡ'), findsOneWidget);
        expect(find.text('Đánh dấu đã xử lý'), findsNothing);

        await tester.pumpWidget(const SizedBox.shrink());
      },
    );
  });
}
