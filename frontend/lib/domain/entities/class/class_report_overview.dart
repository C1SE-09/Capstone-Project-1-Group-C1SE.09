// frontend/lib/domain/entities/class/class_report_overview.dart
// =========================================================
// Dữ liệu tóm tắt của một lớp trong màn "Báo cáo lớp".

import 'package:adark_frontend/domain/entities/base_entity.dart';
import 'package:adark_frontend/domain/entities/class/class_info.dart';

class ClassReportOverview extends BaseEntity {
  const ClassReportOverview({
    required this.classInfo,
    required this.teacherName,
    this.teacherNames = const [],
    required this.totalChildren,
    required this.completedCount,
    required this.draftCount,
    required this.missingCount,
  });

  final ClassInfo classInfo;
  final String teacherName;
  final List<String> teacherNames;
  final int totalChildren;
  final int completedCount;
  final int draftCount;
  final int missingCount;

  List<String> get resolvedTeacherNames {
    final fromNames = teacherNames
        .map((name) => name.trim())
        .where((name) => name.isNotEmpty)
        .toList();
    if (fromNames.isNotEmpty) return fromNames;
    return teacherName
        .split(',')
        .map((name) => name.trim())
        .where((name) => name.isNotEmpty)
        .toList();
  }

  double get progress =>
      totalChildren == 0 ? 0 : completedCount / totalChildren;
}
