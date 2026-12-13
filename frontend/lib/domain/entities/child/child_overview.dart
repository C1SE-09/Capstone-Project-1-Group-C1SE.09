// frontend/lib/domain/entities/child/child_overview.dart

import 'package:adark_frontend/core/localization/locale_controller.dart';
import 'package:adark_frontend/domain/entities/base_entity.dart';
import 'package:adark_frontend/domain/entities/child/child.dart';

class ClassTeacherContact {
  const ClassTeacherContact({
    this.teacherId,
    required this.fullName,
    this.phone,
    this.email,
    this.avatarUrl,
  });

  final String? teacherId;
  final String fullName;
  final String? phone;
  final String? email;
  final String? avatarUrl;

  factory ClassTeacherContact.fromJson(Map<String, dynamic> json) {
    return ClassTeacherContact(
      teacherId: json['teacher_id'] as String? ?? json['id'] as String?,
      fullName: (json['full_name'] as String? ?? '').trim(),
      phone: json['phone'] as String?,
      email: json['email'] as String?,
      avatarUrl: json['avatar_url'] as String?,
    );
  }
}

class ChildOverview extends BaseEntity {
  const ChildOverview({
    required this.child,
    required this.className,
    required this.teacherName,
    this.teacherNames = const [],
    this.teachers = const [],
    this.teacherId,
    this.teacherPhone,
    this.roomNumber,
    this.allChildren = const [],
  });

  final Child child;
  final String className;
  final String teacherName;
  final List<String> teacherNames;
  final List<ClassTeacherContact> teachers;

  /// Liên hệ giáo viên chủ nhiệm — sheet chi tiết bé hiện SĐT để bấm copy.
  final String? teacherId;
  final String? teacherPhone;

  /// Phòng học của lớp — sheet chi tiết bé.
  final String? roomNumber;

  /// Danh sách toàn bộ các bé của phụ huynh (khi gia đình có nhiều con).
  final List<ChildOverview> allChildren;

  List<String> get resolvedTeacherNames {
    final fromTeachers = teachers
        .map((t) => t.fullName.trim())
        .where((name) => name.isNotEmpty)
        .toList();
    if (fromTeachers.isNotEmpty) return fromTeachers;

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

  List<ClassTeacherContact> get resolvedTeachers {
    if (teachers.isNotEmpty) {
      return teachers
          .where((t) => t.fullName.trim().isNotEmpty)
          .toList(growable: false);
    }
    final names = resolvedTeacherNames;
    if (names.isEmpty) return const [];
    return [
      for (var i = 0; i < names.length; i++)
        ClassTeacherContact(
          teacherId: i == 0 ? teacherId : null,
          fullName: names[i],
          phone: i == 0 ? teacherPhone : null,
        ),
    ];
  }

  List<String> formattedTeacherNameList({bool? isEn}) =>
      LocaleController.formatTeacherNameList(resolvedTeacherNames, isEn: isEn);

  String formattedTeacherNames({bool? isEn}) =>
      LocaleController.formatTeacherNames(resolvedTeacherNames, isEn: isEn);

  ChildOverview copyWith({
    Child? child,
    String? className,
    String? teacherName,
    List<String>? teacherNames,
    List<ClassTeacherContact>? teachers,
    String? teacherId,
    String? teacherPhone,
    String? roomNumber,
    List<ChildOverview>? allChildren,
  }) {
    return ChildOverview(
      child: child ?? this.child,
      className: className ?? this.className,
      teacherName: teacherName ?? this.teacherName,
      teacherNames: teacherNames ?? this.teacherNames,
      teachers: teachers ?? this.teachers,
      teacherId: teacherId ?? this.teacherId,
      teacherPhone: teacherPhone ?? this.teacherPhone,
      roomNumber: roomNumber ?? this.roomNumber,
      allChildren: allChildren ?? this.allChildren,
    );
  }
}
