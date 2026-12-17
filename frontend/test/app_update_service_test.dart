import 'package:adark_frontend/core/services/app_update_service.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('isNewerVersion so sánh đúng phiên bản semver và build number', () {
    expect(AppUpdateService.isNewerVersion('1.0.10', '1.0.2'), isTrue);
    expect(AppUpdateService.isNewerVersion('v1.1.0', '1.0.99'), isTrue);
    expect(AppUpdateService.isNewerVersion('1.0.5+10', '1.0.5+1'), isFalse);
    expect(AppUpdateService.isNewerVersion('1.0.5', '1.0.5'), isFalse);
    expect(AppUpdateService.isNewerVersion('1.0.4', '1.0.5'), isFalse);
  });
}
