// frontend/lib/domain/entities/child/child.dart
// =========================================================
// Entity Child — MIRROR backend app/models/child.py (Child)

import 'package:adark_frontend/domain/entities/base_entity.dart';

class ChildParentInfo {
  const ChildParentInfo({
    required this.fullName,
    required this.phone,
    this.parentId,
    this.relationship,
    this.isPrimary = false,
  });

  final String? parentId;
  final String fullName;
  final String phone;
  final String? relationship;
  final bool isPrimary;

  factory ChildParentInfo.fromJson(Map<String, dynamic> json) {
    return ChildParentInfo(
      parentId: json['parent_id']?.toString(),
      fullName: (json['full_name'] ?? '').toString().trim(),
      phone: (json['phone'] ?? '').toString().trim(),
      relationship: json['relationship']?.toString().trim(),
      isPrimary: json['is_primary'] == true,
    );
  }
}

class Child extends BaseEntity {
  const Child({
    required this.childId,
    required this.fullName,
    this.parentId,
    this.classId,
    this.nickname,
    this.dateOfBirth,
    this.gender,
    this.avatarUrl,
    this.medicalAllergies,
    this.allergyStatus = 'unknown',
    this.careNotes,
    this.healthUpdatedAt,
    this.healthUpdatedByUserId,
    this.healthUpdateSource,
    this.healthVersion = 1,
    this.parents = const [],
  });

  final String childId;
  final String? parentId;
  final String? classId;
  final String fullName;
  final String? nickname; // tên gọi thân mật trong báo cáo
  final DateTime? dateOfBirth;
  final String? gender;
  final String? avatarUrl;
  final String? medicalAllergies;
  final String allergyStatus; // unknown | none | present
  final String? careNotes;
  final DateTime? healthUpdatedAt;
  final String? healthUpdatedByUserId;
  final String? healthUpdateSource; // parent | admin | legacy
  final int healthVersion;
  final List<ChildParentInfo> parents;

  /// Tên hiển thị: ưu tiên tên đầy đủ kèm biệt danh nếu có (vd "Lê Ngọc Ánh (Bống)")
  String get displayName => fullNameWithNickname;

  /// Tên đầy đủ kèm biệt danh (nếu có): vd "Lê Ngọc Ánh (Bống)", không có nickname thì "Lê Ngọc Ánh"
  String get fullNameWithNickname {
    final nick = nickname?.trim();
    if (nick != null && nick.isNotEmpty) {
      return '$fullName ($nick)';
    }
    return fullName;
  }

  /// Chuỗi seed/kế thừa ghi "Không có" thay vì để trống khi bé không bị dị ứng.
  static const _noAllergy = {'', 'không', 'không có', 'none'};

  /// Dị ứng cần lưu ý (null nếu chưa ghi nhận) — trả null cho "Không có" để
  /// UI không hiện banner/sheet vô nghĩa. Bỏ tiền tố "Dị ứng" trùng label.
  static const _allergyPrefixes = ['dị ứng:', 'dị ứng'];

  String? get allergy {
    final raw = medicalAllergies?.trim();
    if (raw == null || _noAllergy.contains(raw.toLowerCase())) return null;
    final lower = raw.toLowerCase();
    for (final prefix in _allergyPrefixes) {
      if (lower.startsWith(prefix)) return raw.substring(prefix.length).trim();
    }
    return raw;
  }

  factory Child.fromJson(Map<String, dynamic> json) {
    return Child(
      childId: json['child_id'] as String,
      parentId: json['parent_id'] as String?,
      classId: json['class_id'] as String?,
      fullName: json['full_name'] as String,
      nickname: json['nickname'] as String?,
      dateOfBirth: json['date_of_birth'] != null
          ? DateTime.tryParse(json['date_of_birth'] as String)
          : null,
      gender: json['gender'] as String?,
      avatarUrl: json['avatar_url'] as String?,
      medicalAllergies: json['medical_allergies'] as String?,
      allergyStatus: json['allergy_status'] as String? ?? 'unknown',
      careNotes: json['care_notes'] as String?,
      healthUpdatedAt: json['health_updated_at'] != null
          ? DateTime.tryParse(json['health_updated_at'] as String)
          : null,
      healthUpdatedByUserId: json['health_updated_by_user_id'] as String?,
      healthUpdateSource: json['health_update_source'] as String?,
      healthVersion: json['health_version'] as int? ?? 1,
      parents: (json['parents'] as List<dynamic>?)
              ?.whereType<Map>()
              .map((e) => ChildParentInfo.fromJson(Map<String, dynamic>.from(e)))
              .toList(growable: false) ??
          const [],
    );
  }

  Child copyWith({
    String? childId,
    String? parentId,
    String? classId,
    String? fullName,
    String? nickname,
    DateTime? dateOfBirth,
    String? gender,
    String? avatarUrl,
    String? medicalAllergies,
    List<ChildParentInfo>? parents,
  }) {
    return Child(
      childId: childId ?? this.childId,
      parentId: parentId ?? this.parentId,
      classId: classId ?? this.classId,
      fullName: fullName ?? this.fullName,
      nickname: nickname ?? this.nickname,
      dateOfBirth: dateOfBirth ?? this.dateOfBirth,
      gender: gender ?? this.gender,
      avatarUrl: avatarUrl ?? this.avatarUrl,
      medicalAllergies: medicalAllergies ?? this.medicalAllergies,
      parents: parents ?? this.parents,
    );
  }
}
