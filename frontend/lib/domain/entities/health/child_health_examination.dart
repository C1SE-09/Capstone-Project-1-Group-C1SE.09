// frontend/lib/domain/entities/health/child_health_examination.dart

import 'package:adark_frontend/domain/entities/base_entity.dart';

class ChildHealthExamination extends BaseEntity {
  const ChildHealthExamination({
    required this.id,
    required this.examinationDate,
    this.height,
    this.weight,
    this.bmi,
    this.healthCategory,
    this.healthCategoryLabel,
    this.generalConclusion,
  });

  final String id;
  final DateTime examinationDate;
  final double? height;
  final double? weight;
  final double? bmi;
  final String? healthCategory;
  final String? healthCategoryLabel;
  final String? generalConclusion;

  factory ChildHealthExamination.fromJson(Map<String, dynamic> json) {
    return ChildHealthExamination(
      id: (json['id'] ?? '').toString(),
      examinationDate: _parseExamDate(json['examination_date']),
      height: (json['height'] as num?)?.toDouble(),
      weight: (json['weight'] as num?)?.toDouble(),
      bmi: (json['bmi'] as num?)?.toDouble(),
      healthCategory: json['health_category'] as String?,
      healthCategoryLabel: json['health_category_label'] as String?,
      generalConclusion: json['general_conclusion'] as String?,
    );
  }

  static DateTime _parseExamDate(dynamic raw) {
    if (raw is DateTime) return raw;
    final text = (raw ?? '').toString().trim();
    if (text.isEmpty) return DateTime.now();
    final iso = DateTime.tryParse(text);
    if (iso != null) return iso;
    // Fallback DD/MM/YYYY
    final parts = text.split('/');
    if (parts.length == 3) {
      final d = int.tryParse(parts[0]);
      final m = int.tryParse(parts[1]);
      final y = int.tryParse(parts[2]);
      if (d != null && m != null && y != null) {
        return DateTime(y, m, d);
      }
    }
    return DateTime.now();
  }
}

