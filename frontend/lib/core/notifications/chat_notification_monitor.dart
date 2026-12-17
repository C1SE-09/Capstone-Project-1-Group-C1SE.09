import 'dart:async';

import 'package:adark_frontend/core/notifications/push_notification_service.dart';
import 'package:adark_frontend/core/services/session_management_service.dart';
import 'package:adark_frontend/data/repositories/http_report_response_repository.dart';
import 'package:flutter/widgets.dart';

/// Theo dõi tin nhắn chat mới khi app đang mở (fallback cho Web / thiết bị không có FCM).
class ChatNotificationMonitor {
  ChatNotificationMonitor._();

  static final ChatNotificationMonitor instance = ChatNotificationMonitor._();

  Timer? _timer;
  int _activeListeners = 0;
  bool _initializedBaseline = false;
  bool _isPolling = false;
  final Set<String> _seenResponseIds = <String>{};
  HttpReportResponseRepository? _repo;

  bool get isRunning => _timer != null;

  void start({HttpReportResponseRepository? repository}) {
    if (repository == null &&
        WidgetsBinding.instance is! WidgetsFlutterBinding) {
      return;
    }
    _repo = repository ?? _repo ?? HttpReportResponseRepository();
    _activeListeners += 1;
    if (_timer != null) return;
    _initializedBaseline = false;
    _poll();
    _timer = Timer.periodic(const Duration(seconds: 8), (_) => _poll());
  }

  void stop({bool force = false}) {
    if (!force) {
      if (_activeListeners > 0) {
        _activeListeners -= 1;
      }
      if (_activeListeners > 0) return;
    }
    _activeListeners = 0;
    _timer?.cancel();
    _timer = null;
    _initializedBaseline = false;
    _isPolling = false;
    _seenResponseIds.clear();
  }

  Future<void> _poll() async {
    if (_isPolling) return;
    final session = SessionManagementService.instance.currentSession;
    if (session == null) return;
    final role = session.role.toLowerCase();
    if (role != 'teacher' && role != 'parent') return;

    _isPolling = true;
    try {
      final summary =
          await (_repo ?? HttpReportResponseRepository()).getUnreadSummary();
      if (!_initializedBaseline) {
        _initializedBaseline = true;
        for (final item in summary.latest) {
          if (item.responseId.isNotEmpty) {
            _seenResponseIds.add(item.responseId);
          }
        }
        return;
      }

      for (final item in summary.latest.reversed) {
        if (item.responseId.isEmpty ||
            _seenResponseIds.contains(item.responseId)) {
          continue;
        }
        _seenResponseIds.add(item.responseId);
        if (_seenResponseIds.length > 200) {
          _seenResponseIds.remove(_seenResponseIds.first);
        }
        PushNotificationService.instance.showChatNotification(
          ChatIncomingEvent(
            responseId: item.responseId,
            reportId: item.reportId,
            childId: item.childId,
            classId: item.classId,
            senderName: item.senderName,
            childName: item.childName,
            preview: item.preview,
            messageType: item.messageType,
            isForTeacher: role == 'teacher',
          ),
        );
      }
    } catch (_) {
      // Bỏ qua lỗi mạng tạm thời trong background polling.
    } finally {
      _isPolling = false;
    }
  }
}

