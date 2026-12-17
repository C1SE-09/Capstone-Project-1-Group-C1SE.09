import 'package:adark_frontend/core/network/api_client.dart';
import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:package_info_plus/package_info_plus.dart';
import 'package:path_provider/path_provider.dart';

class AppUpdateInfo {
  const AppUpdateInfo({
    required this.version,
    required this.tagName,
    required this.releaseNotes,
    required this.assetId,
    required this.fileName,
    required this.fileSize,
    required this.downloadUrl,
  });

  final String version;
  final String tagName;
  final String releaseNotes;
  final int assetId;
  final String fileName;
  final int fileSize;
  final String downloadUrl;

  factory AppUpdateInfo.fromJson(Map<String, dynamic> json) {
    return AppUpdateInfo(
      version: (json['version'] ?? '').toString().trim(),
      tagName: (json['tag_name'] ?? '').toString().trim(),
      releaseNotes: (json['release_notes'] ?? '').toString().trim(),
      assetId: (json['asset_id'] as num?)?.toInt() ?? 0,
      fileName: (json['file_name'] ?? 'KinderLog.apk').toString(),
      fileSize: (json['file_size'] as num?)?.toInt() ?? 0,
      downloadUrl: (json['download_url'] ?? '').toString().trim(),
    );
  }
}

class AppUpdateService {
  AppUpdateService._();

  static final AppUpdateService instance = AppUpdateService._();

  static const MethodChannel _updaterChannel =
      MethodChannel('com.kinderlog/app_updater');

  bool _checkedOnStartup = false;
  bool _isChecking = false;

  /// So sánh phiên bản dạng semver (vd: "1.0.42" > "1.0.5", bỏ tiền tố "v" và "+build").
  static bool isNewerVersion(String latest, String current) {
    List<int> parseParts(String raw) {
      final clean =
          raw.trim().replaceFirst(RegExp(r'^[vV]'), '').split('+').first;
      if (clean.isEmpty) return const [0];
      return clean
          .split('.')
          .map((part) => int.tryParse(part.replaceAll(RegExp(r'[^0-9]'), '')) ?? 0)
          .toList();
    }

    final a = parseParts(latest);
    final b = parseParts(current);
    final len = a.length > b.length ? a.length : b.length;
    for (var i = 0; i < len; i++) {
      final av = i < a.length ? a[i] : 0;
      final bv = i < b.length ? b[i] : 0;
      if (av != bv) return av > bv;
    }
    return false;
  }

  void checkOnStartupOnce(BuildContext context) {
    if (_checkedOnStartup) return;
    if (kIsWeb || defaultTargetPlatform != TargetPlatform.android) return;
    if (WidgetsBinding.instance is! WidgetsFlutterBinding) return;
    _checkedOnStartup = true;
    checkAndPrompt(context, silent: true);
  }

  Future<void> checkAndPrompt(
    BuildContext context, {
    bool silent = false,
  }) async {
    if (_isChecking) return;
    if (kIsWeb || defaultTargetPlatform != TargetPlatform.android) {
      if (!silent && context.mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text(
              'Tính năng cập nhật tự động chỉ hỗ trợ trên thiết bị Android.',
            ),
          ),
        );
      }
      return;
    }

    _isChecking = true;
    final messenger = ScaffoldMessenger.of(context);
    try {
      final pkg = await PackageInfo.fromPlatform();
      final currentVersion = pkg.version;
      final dio = ApiClient.resolveDio();
      final res = await dio.get<Map<String, dynamic>>('/api/app-updates/latest');
      final data = res.data;
      if (data == null) return;

      final info = AppUpdateInfo.fromJson(data);
      if (info.version.isEmpty || info.downloadUrl.isEmpty) return;

      if (!isNewerVersion(info.version, currentVersion)) {
        if (!silent && context.mounted) {
          messenger.showSnackBar(
            SnackBar(
              content: Text(
                'Bạn đang dùng phiên bản mới nhất ($currentVersion).',
              ),
            ),
          );
        }
        return;
      }

      if (!context.mounted) return;
      await showDialog<void>(
        context: context,
        barrierDismissible: false,
        builder: (_) => _AppUpdateDialog(
          info: info,
          currentVersion: currentVersion,
          dio: dio,
        ),
      );
    } catch (_) {
      if (!silent && context.mounted) {
        messenger.showSnackBar(
          const SnackBar(
            content: Text(
              'Không thể kiểm tra cập nhật lúc này. Vui lòng thử lại sau.',
            ),
          ),
        );
      }
    } finally {
      _isChecking = false;
    }
  }

  static Future<void> installApk(String filePath) async {
    await _updaterChannel.invokeMethod<void>(
      'installApk',
      {'path': filePath},
    );
  }
}

class _AppUpdateDialog extends StatefulWidget {
  const _AppUpdateDialog({
    required this.info,
    required this.currentVersion,
    required this.dio,
  });

  final AppUpdateInfo info;
  final String currentVersion;
  final Dio dio;

  @override
  State<_AppUpdateDialog> createState() => _AppUpdateDialogState();
}

class _AppUpdateDialogState extends State<_AppUpdateDialog> {
  bool _downloading = false;
  double? _progress;
  String? _error;

  String get _sizeLabel {
    if (widget.info.fileSize <= 0) return '';
    final mb = widget.info.fileSize / (1024 * 1024);
    return '${mb.toStringAsFixed(1)} MB';
  }

  Future<void> _startDownloadAndInstall() async {
    if (_downloading) return;
    setState(() {
      _downloading = true;
      _progress = 0;
      _error = null;
    });

    try {
      final cacheDir = await getTemporaryDirectory();
      final savePath = '${cacheDir.path}/kinderlog_update.apk';
      await widget.dio.download(
        widget.info.downloadUrl,
        savePath,
        onReceiveProgress: (received, total) {
          if (!mounted) return;
          final expectedTotal =
              total > 0 ? total : widget.info.fileSize;
          if (expectedTotal > 0) {
            setState(() {
              _progress = (received / expectedTotal).clamp(0.0, 1.0);
            });
          } else {
            setState(() => _progress = null);
          }
        },
      );

      if (!mounted) return;
      await AppUpdateService.installApk(savePath);
      if (mounted) Navigator.of(context).pop();
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _downloading = false;
        _error = 'Không thể tải hoặc mở bản cập nhật. Vui lòng thử lại sau.';
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final pct = _progress != null ? '${(_progress! * 100).round()}%' : '...';
    return AlertDialog(
      title: Text('Có phiên bản mới (${widget.info.version})'),
      content: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            'Phiên bản hiện tại: ${widget.currentVersion}'
            '${_sizeLabel.isNotEmpty ? ' · Dung lượng: $_sizeLabel' : ''}',
            style: const TextStyle(fontSize: 13),
          ),
          if (widget.info.releaseNotes.isNotEmpty) ...[
            const SizedBox(height: 10),
            const Text(
              'Có gì mới:',
              style: TextStyle(fontSize: 13, fontWeight: FontWeight.w700),
            ),
            const SizedBox(height: 4),
            ConstrainedBox(
              constraints: const BoxConstraints(maxHeight: 120),
              child: SingleChildScrollView(
                child: Text(
                  widget.info.releaseNotes,
                  style: const TextStyle(fontSize: 13.5, height: 1.45),
                ),
              ),
            ),
          ],
          if (_downloading) ...[
            const SizedBox(height: 16),
            LinearProgressIndicator(value: _progress),
            const SizedBox(height: 6),
            Text(
              'Đang tải bản cập nhật... $pct',
              style: const TextStyle(fontSize: 12.5),
            ),
          ],
          if (_error != null) ...[
            const SizedBox(height: 12),
            Text(
              _error!,
              style: TextStyle(
                color: Theme.of(context).colorScheme.error,
                fontSize: 13,
              ),
            ),
          ],
        ],
      ),
      actions: [
        if (!_downloading)
          TextButton(
            onPressed: () => Navigator.of(context).pop(),
            child: const Text('Để sau'),
          ),
        FilledButton(
          onPressed: _downloading ? null : _startDownloadAndInstall,
          child: Text(_error != null ? 'Thử lại' : 'Cập nhật ngay'),
        ),
      ],
    );
  }
}
