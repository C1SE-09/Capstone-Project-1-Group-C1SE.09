import 'package:flutter/material.dart';

import 'package:adark_frontend/core/localization/locale_controller.dart';
import 'package:adark_frontend/core/utils/error_helper.dart';
import 'package:adark_frontend/data/repositories/http_dashboard_repository.dart';
import 'package:adark_frontend/domain/entities/child/child.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/theme.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/widgets.dart';

/// Mở trang sửa bé; chỉ thông báo thay đổi khi API đã trả hồ sơ mới.
Future<void> showParentChildEditScreen(
  BuildContext context, {
  required Child child,
  required String parentId,
  required ValueChanged<Child> onSaved,
  HttpDashboardRepository? repository,
}) async {
  final updated = await Navigator.of(context).push<Child>(MaterialPageRoute(
    builder: (_) => GardenVoiceScope(
      child: ParentChildEditScreen(
        child: child,
        parentId: parentId,
        repository: repository,
      ),
    ),
  ));
  if (updated == null || !context.mounted) return;
  final messenger = ScaffoldMessenger.maybeOf(context);
  onSaved(updated);
  if (messenger?.mounted ?? false) {
    messenger!.showSnackBar(
      SnackBar(content: Text(context.l10n?.childEditSuccess ?? 'Đã cập nhật thông tin của bé thành công')),
    );
  }
}

/// Form Garden Voice mở từ bút chì trong sheet thông tin bé.
class ParentChildEditScreen extends StatefulWidget {
  const ParentChildEditScreen({
    super.key,
    required this.child,
    required this.parentId,
    this.repository,
  });

  final Child child;
  final String parentId;
  final HttpDashboardRepository? repository;

  @override
  State<ParentChildEditScreen> createState() => _ParentChildEditScreenState();
}

class _ParentChildEditScreenState extends State<ParentChildEditScreen> {
  late final _repository = widget.repository ?? HttpDashboardRepository();
  late final _name = TextEditingController(text: widget.child.fullName);
  late final _nickname =
      TextEditingController(text: widget.child.nickname ?? '');
  late final _allergies =
      TextEditingController(text: widget.child.medicalAllergies ?? '');
  late DateTime? _dateOfBirth = widget.child.dateOfBirth;
  late String? _gender = _initialGender(widget.child.gender);
  bool _saving = false;
  String? _error;

  String? _initialGender(String? value) {
    final gender = value?.trim();
    return switch (gender?.toLowerCase()) {
      null || '' => null,
      'male' || 'nam' => 'male',
      'female' || 'nữ' || 'nu' => 'female',
      'other' || 'khác' => 'other',
      _ => gender,
    };
  }

  @override
  void dispose() {
    _name.dispose();
    _nickname.dispose();
    _allergies.dispose();
    super.dispose();
  }

  void _cancel() {
    if (!_saving) Navigator.of(context).pop();
  }

  DateTime _subtractYears(DateTime base, int years) {
    final targetYear = base.year - years;
    final maxDay = DateUtils.getDaysInMonth(targetYear, base.month);
    return DateTime(
      targetYear,
      base.month,
      base.day > maxDay ? maxDay : base.day,
    );
  }

  Future<void> _pickDate() async {
    if (_saving) return;
    FocusScope.of(context).unfocus();
    final today = DateUtils.dateOnly(DateTime.now());
    final minDob = _subtractYears(today, 6);
    final maxDob = _subtractYears(today, 2);
    final initialDate =
        _dateOfBirth ?? DateTime(today.year - 3, today.month, today.day);
    final picked = await showDatePicker(
      context: context,
      initialDate: initialDate.isBefore(minDob)
          ? minDob
          : initialDate.isAfter(maxDob)
              ? maxDob
              : initialDate,
      firstDate: minDob,
      lastDate: maxDob,
      helpText: context.l10n?.childEditDobLabel ?? 'Chọn ngày sinh của bé (2–6 tuổi)',
      cancelText: context.l10n?.commonCancel ?? 'Hủy',
      confirmText: context.l10n?.commonSelect ?? 'Chọn',
    );
    if (picked == null || !mounted) return;
    setState(() {
      _dateOfBirth = picked;
      _error = null;
    });
  }

  Future<void> _save() async {
    if (_saving) return;
    final l10n = LocaleController.instance.currentL10n;
    final isEn = LocaleController.instance.isEnglish;
    final name = _name.text.trim();
    if (name.isEmpty) {
      setState(() => _error = l10n.childEditFullNameRequired);
      return;
    }
    final today = DateUtils.dateOnly(DateTime.now());
    final minDob = _subtractYears(today, 6);
    final maxDob = _subtractYears(today, 2);
    if (_dateOfBirth == null) {
      setState(
        () => _error = isEn
            ? 'Please select date of birth (age 2–6 years).'
            : 'Vui lòng chọn ngày sinh của bé (độ tuổi bắt buộc từ 2 đến 6 tuổi).',
      );
      return;
    }
    final pickedDob = DateUtils.dateOnly(_dateOfBirth!);
    if (pickedDob.isAfter(today)) {
      setState(() => _error = l10n.childEditDobFutureError);
      return;
    }
    if (pickedDob.isBefore(minDob) || pickedDob.isAfter(maxDob)) {
      setState(
        () => _error = isEn
            ? 'Student age must be between 2 and 6 years old.'
            : 'Độ tuổi của học sinh bắt buộc từ 2 đến 6 tuổi.',
      );
      return;
    }
    FocusScope.of(context).unfocus();
    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      final updated = await _repository.updateChildInfo(
        parentId: widget.parentId,
        childId: widget.child.childId,
        fullName: name,
        // Chuỗi rỗng yêu cầu API xóa giá trị; null có nghĩa là không cập nhật.
        nickname: _nickname.text.trim(),
        dateOfBirth: _dateOfBirth,
        gender: _gender,
        medicalAllergies: _allergies.text.trim(),
      );
      if (!mounted) return;
      setState(() => _saving = false);
      Navigator.of(context).pop(updated);
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _saving = false;
        _error = getFriendlyErrorMessage(
          error,
          fallback: l10n.childEditSaveError,
        );
      });
    }
  }

  TextStyle get _bodyStyle => Theme.of(context).textTheme.bodyLarge!.copyWith(
        fontSize: 14,
        height: 1.4,
        color: context.k.ink,
      );

  Widget _label(String text) => Text(
        text,
        style: Theme.of(context).textTheme.labelLarge?.copyWith(
              fontSize: 14,
              height: 1.4,
              fontWeight: FontWeight.w700,
              color: context.k.ink,
            ),
      );

  InputDecoration _decoration({String? hint, Widget? suffix}) =>
      InputDecoration(
        hintText: hint,
        suffixIcon: suffix,
        counterText: '',
        filled: true,
        fillColor: context.k.surface,
        contentPadding:
            const EdgeInsets.symmetric(horizontal: 14, vertical: 14),
        border: OutlineInputBorder(borderRadius: BorderRadius.circular(14)),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: BorderSide(color: context.k.line),
        ),
        disabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: BorderSide(color: context.k.line),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(14),
          borderSide: BorderSide(color: context.k.brand),
        ),
      );

  Widget _field({
    required String keyName,
    required String label,
    required TextEditingController controller,
    required String hint,
    int? maxLength,
    int maxLines = 1,
    TextCapitalization capitalization = TextCapitalization.sentences,
  }) =>
      Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 6,
        children: [
          _label(label),
          Semantics(
            label: label,
            child: TextField(
              key: ValueKey(keyName),
              controller: controller,
              enabled: !_saving,
              maxLength: maxLength,
              maxLines: maxLines,
              textCapitalization: capitalization,
              style: _bodyStyle,
              decoration: _decoration(hint: hint),
              onChanged: (_) {
                if (_error != null) setState(() => _error = null);
              },
            ),
          ),
        ],
      );

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    return PopScope(
        canPop: !_saving,
        child: Scaffold(
          appBar: KAppBar(
            title: l10n?.childEditInfo ?? 'Chỉnh sửa thông tin bé',
            onBack: _cancel,
          ),
          body: SafeArea(
            top: false,
            child: Column(
              children: [
                Expanded(
                  child: SingleChildScrollView(
                    key: const ValueKey('child-edit-scroll'),
                    keyboardDismissBehavior:
                        ScrollViewKeyboardDismissBehavior.onDrag,
                    padding: const EdgeInsets.all(KSpace.x5),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      spacing: 14,
                      children: [
                        Text(
                          l10n?.childEditSubtitle ??
                              'Cập nhật thông tin để nhà trường chăm sóc bé tốt hơn.',
                          style:
                              Theme.of(context).textTheme.bodyMedium?.copyWith(
                                    fontSize: 15,
                                    height: 1.4,
                                    color: context.k.inkSoft,
                                  ),
                        ),
                        _field(
                          keyName: 'child-edit-name',
                          label: l10n?.childEditFullNameLabel ?? 'Họ và tên của bé *',
                          controller: _name,
                          hint: l10n?.childEditFullNameHint ?? 'Ví dụ: Nguyễn Minh An',
                          maxLength: 150,
                          capitalization: TextCapitalization.words,
                        ),
                        _field(
                          keyName: 'child-edit-nickname',
                          label: l10n?.childEditNicknameLabel ?? 'Tên gọi ở nhà (Biệt danh)',
                          controller: _nickname,
                          hint: l10n?.childEditNicknameHint ?? 'Ví dụ: Bơ, Sóc, Bon…',
                          maxLength: 50,
                        ),
                        Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          spacing: 6,
                          children: [
                            _label(l10n?.childEditDobLabel ?? 'Ngày sinh của bé'),
                            Semantics(
                              button: true,
                              enabled: !_saving,
                              label: l10n?.childEditDobLabel ?? 'Chọn ngày sinh của bé',
                              child: InkWell(
                                key: const ValueKey('child-edit-dob'),
                                onTap: _saving ? null : _pickDate,
                                borderRadius: BorderRadius.circular(14),
                                child: InputDecorator(
                                  decoration: _decoration(
                                    suffix: const Icon(
                                        Icons.calendar_today_outlined,
                                        size: 20),
                                  ),
                                  child: Text(
                                    _dateOfBirth == null
                                        ? (l10n?.childEditDobHint ?? 'Chọn ngày sinh')
                                        : kDateLabel(_dateOfBirth!),
                                    style: _bodyStyle,
                                  ),
                                ),
                              ),
                            ),
                          ],
                        ),
                        Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          spacing: 6,
                          children: [
                            _label(l10n?.genderLabel ?? 'Giới tính'),
                            Wrap(
                              spacing: KSpace.x2,
                              runSpacing: KSpace.x2,
                              children: [
                                for (final option in [
                                  ('male', l10n?.genderBoy ?? 'Bé trai (Nam)'),
                                  ('female', l10n?.genderGirl ?? 'Bé gái (Nữ)'),
                                  ('other', l10n?.genderOther ?? 'Khác'),
                                ])
                                  Semantics(
                                    enabled: !_saving,
                                    selected: _gender == option.$1,
                                    child: IgnorePointer(
                                      ignoring: _saving,
                                      child: FilterChipButton(
                                        label: option.$2,
                                        selected: _gender == option.$1,
                                        onTap: () =>
                                            setState(() => _gender = option.$1),
                                      ),
                                    ),
                                  ),
                              ],
                            ),
                            if (_gender == null)
                              Text(
                                l10n?.childNotUpdated ?? 'Chưa cập nhật',
                                style: _bodyStyle.copyWith(
                                    color: context.k.inkSoft),
                              ),
                          ],
                        ),
                        _field(
                          keyName: 'child-edit-allergies',
                          label: l10n?.parentHealthAllergyNotesTitle ?? 'Dị ứng & Lưu ý sức khỏe',
                          controller: _allergies,
                          hint: l10n?.parentHealthAllergySchoolNotice ?? 'Thông tin dị ứng cần nhà trường lưu ý',
                          maxLines: 3,
                        ),
                      ],
                    ),
                  ),
                ),
                Padding(
                  padding: const EdgeInsets.fromLTRB(
                      KSpace.x5, KSpace.x2, KSpace.x5, KSpace.x5),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    spacing: 14,
                    children: [
                      if (_error != null)
                        Semantics(
                          liveRegion: true,
                          child: Text(_error!,
                              style: _bodyStyle.copyWith(color: context.k.bad)),
                        ),
                      KButton(
                        label: _saving
                            ? (l10n?.childEditSaving ?? 'Đang lưu thông tin…')
                            : (l10n?.commonSaveChanges ?? 'Lưu thay đổi'),
                        onPressed: _saving ? null : _save,
                      ),
                      KButton(
                          label: l10n?.commonCancel ?? 'Hủy',
                          secondary: true,
                          onPressed: _saving ? null : _cancel),
                    ],
                  ),
                ),
              ],
            ),
          ),
        ),
      );
  }
}
