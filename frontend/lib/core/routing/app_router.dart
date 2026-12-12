import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import 'package:adark_frontend/core/notifications/push_notification_service.dart';
import 'package:adark_frontend/core/services/session_management_service.dart';
import 'package:adark_frontend/data/repositories/auth_repository.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/screens/auth/auth_screens.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/screens/auth/change_password_screen.dart';
import 'package:adark_frontend/domain/entities/health/emergency_alert_data.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/screens/teacher/overview/emergency_alert_summary_screen.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/screens/parent/overview/parent_screens.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/screens/teacher/overview/teacher_shell.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/screens/teacher/timetable/timetable_screens.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/theme.dart';
import 'package:adark_frontend/features/kindergarten_dashboard/ui_types.dart';

final GlobalKey<NavigatorState> rootNavigatorKey =
    GlobalKey<NavigatorState>(debugLabel: 'root');

/// Màn hình mở đầu khi app khởi động (AC1): máy còn phiên thì vào thẳng đúng
/// màn theo vai trò, không thì về đăng nhập.
String initialRouteFor(AppSession? session) {
  if (session == null) return '/login';
  if (session.role == 'teacher') return '/teacher';
  if (session.role == 'parent') return '/parent';
  return '/login';
}

/// Kiểm tra quyền truy cập route theo trạng thái đăng nhập và vai trò.
String? guardRedirectFor(String path, AppSession? session) {
  final isPublicRoute = path == '/login' || path == '/forgot-password';
  if (!isPublicRoute && session == null) {
    return '/login';
  }
  if (session == null) return null;

  final role = session.role.toLowerCase();
  if ((path == '/teacher' || path.startsWith('/teacher/')) &&
      role != 'teacher') {
    return initialRouteFor(session);
  }
  if ((path == '/parent' || path.startsWith('/parent/')) && role != 'parent') {
    return initialRouteFor(session);
  }
  if ((path == '/admin' || path.startsWith('/admin/')) && role != 'admin') {
    return initialRouteFor(session);
  }
  return null;
}

final GoRouter appRouter = GoRouter(
  navigatorKey: rootNavigatorKey,
  redirect: (context, state) => guardRedirectFor(
    state.uri.path,
    SessionManagementService.instance.currentSession,
  ),
  // Đọc phiên đã nạp từ main() — top-level final nên chỉ chạy lần đầu appRouter
  // được đọc, tức sau khi loadPersistedSession() xong.
  initialLocation: initialRouteFor(
    SessionManagementService.instance.currentSession,
  ),
  routes: [
    GoRoute(path: '/', redirect: (context, state) => '/login'),
    GoRoute(path: '/login', builder: (context, state) => const _LoginRoute()),
    GoRoute(
      path: '/forgot-password',
      builder: (context, state) => ForgotPasswordScreen(
        onBackToLogin: () => appRouter.go('/login'),
      ),
    ),
    GoRoute(
        path: '/teacher',
        pageBuilder: (context, state) => NoTransitionPage(
              key: ValueKey(state.uri.toString()),
              child: TeacherShell(
                onLogout: _goLogin,
                classId: state.uri.queryParameters['classId'] ?? '',
                initialAttendanceDate:
                    state.uri.queryParameters['attendanceDate'],
                initialReportId: state.uri.queryParameters['reportId'],
                initialChildId: state.uri.queryParameters['childId'],
                initialOpenChat: state.uri.queryParameters['openChat'] == 'true',
                notificationId: state.uri.queryParameters['notification'],
              ),
            )),
    GoRoute(
      path: '/timetable',
      builder: (context, state) => GardenVoiceScope(
        child: TimetableScreen(
          classId: state.uri.queryParameters['classId'] ?? '',
          className: state.uri.queryParameters['className'] ?? 'Lớp học',
          isReadOnly: state.uri.queryParameters['isReadOnly'] == 'true',
        ),
      ),
    ),
    GoRoute(
      path: '/parent',
      pageBuilder: (context, state) => NoTransitionPage(
        key: ValueKey(state.uri.toString()),
        child: ParentFlow(
          onLogout: _goLogin,
          initialOpenReport: state.uri.queryParameters['report'] == 'today',
          initialOpenRequests: state.uri.queryParameters['requests'] == 'true',
          initialOpenChat: state.uri.queryParameters['openChat'] == 'true',
          initialReportId: state.uri.queryParameters['reportId'],
          childId: state.uri.queryParameters['childId'],
          initialAttendanceDate: state.uri.queryParameters['attendanceDate'],
          notificationId: state.uri.queryParameters['notification'],
        ),
      ),
    ),
    GoRoute(
      path: '/parent/emergency-alert',
      pageBuilder: (context, state) {
        final alert = EmergencyAlertData.fromMap(state.uri.queryParameters);
        return MaterialPage(
          key: ValueKey(state.uri.toString()),
          fullscreenDialog: true,
          child: GardenVoiceScope(
            child: EmergencyAlertSummaryScreen(
              alert: alert,
              onDismiss: () {
                if (context.canPop()) {
                  context.pop();
                } else {
                  context.go('/parent');
                }
              },
            ),
          ),
        );
      },
    ),
    GoRoute(
        path: '/change-password',
        builder: (context, state) =>
            ChangePasswordScreen(onBack: () => appRouter.pop())),

    // ══════════════════════════════════════════════════════════
    // Bug Report feature (TASK: F-05)
    // TODO bạn của tôi: thay _PendingScreen(...) bằng screen thật
    // khi đã tạo file trong features/bug_report/screens/.
    //
    // User (teacher/parent) chỉ CẦN gửi bug — không xem lại.
    // Admin xem + xử lý tất cả bug.
    // ══════════════════════════════════════════════════════════
    // 1. Form báo cáo mới (user: teacher/parent)
    GoRoute(
      path: '/bug-report/new',
      builder: (context, state) => const _PendingScreen(
        label: 'Tính năng báo cáo sự cố đang được hoàn thiện.',
      ),
    ),
    GoRoute(
      path: '/admin/bug-reports',
      builder: (context, state) => const _PendingScreen(
        label: 'Tính năng quản lý báo cáo sự cố chỉ hỗ trợ trên cổng Web quản trị.',
      ),
    ),
    GoRoute(
      path: '/admin/bug-reports/:id',
      builder: (context, state) => const _PendingScreen(
        label: 'Tính năng chi tiết báo cáo sự cố chỉ hỗ trợ trên cổng Web quản trị.',
      ),
    ),
  ],
);

Future<void> _goLogin() async {
  // Xoá device token TRƯỚC khi logout để request còn JWT hợp lệ.
  await PushNotificationService.instance.deleteCurrentDevice();
  // Logout trước khi xoá phiên local: request logout cần token để server revoke.
  await AuthRepository().logout();
  await SessionManagementService.instance.clearSession();
  appRouter.go('/login');
}

class _LoginRoute extends StatelessWidget {
  const _LoginRoute();

  @override
  Widget build(BuildContext context) => LoginScreen(
        onLogin: (role) {
          final target =
              PushNotificationService.instance.pendingLocationFor(role.name);
          if (target != null) {
            appRouter.go(target);
            return;
          }
          switch (role) {
            case UserRole.admin:
              _goLogin();
              break;
            case UserRole.parent:
              appRouter.go('/parent');
              break;
            case UserRole.teacher:
              appRouter.go('/teacher');
              break;
          }
        },
        onForgotPassword: () => appRouter.push('/forgot-password'),
      );
}

/// Placeholder widget cho 3 route bug report mới.
/// Bạn của tôi: tìm và replace `_PendingScreen(...)` bằng screen thật.
class _PendingScreen extends StatelessWidget {
  const _PendingScreen({required this.label});
  final String label;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Coming soon')),
      body: Center(
        child: Padding(
          padding: const EdgeInsets.all(24),
          child: Text(
            label,
            textAlign: TextAlign.center,
            style: const TextStyle(fontSize: 16),
          ),
        ),
      ),
    );
  }
}
