package com.example.adark_frontend

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Intent
import android.os.Build
import android.os.Bundle
import androidx.core.content.FileProvider
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel
import java.io.File

class MainActivity : FlutterActivity() {
    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        MethodChannel(
            flutterEngine.dartExecutor.binaryMessenger,
            "com.kinderlog/app_updater"
        ).setMethodCallHandler { call, result ->
            if (call.method == "installApk") {
                val path = call.argument<String>("path")
                if (path.isNullOrBlank()) {
                    result.error("INVALID_PATH", "Missing APK path", null)
                    return@setMethodCallHandler
                }
                try {
                    val file = File(path)
                    val uri = FileProvider.getUriForFile(
                        this,
                        "${packageName}.fileprovider",
                        file
                    )
                    val intent = Intent(Intent.ACTION_VIEW).apply {
                        setDataAndType(uri, "application/vnd.android.package-archive")
                        addFlags(
                            Intent.FLAG_GRANT_READ_URI_PERMISSION or
                                Intent.FLAG_ACTIVITY_NEW_TASK
                        )
                    }
                    startActivity(intent)
                    result.success(true)
                } catch (e: Exception) {
                    result.error("INSTALL_ERROR", e.message, null)
                }
            } else {
                result.notImplemented()
            }
        }
    }
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        createNotificationChannels()
    }

    private fun createNotificationChannels() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return
        val manager = getSystemService(NotificationManager::class.java) ?: return

        val reportsChannel = NotificationChannel(
            "kinderlog_reports",
            "Báo cáo & Đơn xin phép",
            NotificationManager.IMPORTANCE_HIGH
        ).apply {
            description = "Thông báo báo cáo hàng ngày, phản hồi và duyệt đơn xin phép"
            enableVibration(true)
            lockscreenVisibility = Notification.VISIBILITY_PUBLIC
        }

        val attendanceChannel = NotificationChannel(
            "kinderlog_attendance",
            "Điểm danh",
            NotificationManager.IMPORTANCE_HIGH
        ).apply {
            description = "Thông báo bé vắng mặt và nhắc nhở điểm danh"
            enableVibration(true)
            lockscreenVisibility = Notification.VISIBILITY_PUBLIC
        }

        val chatChannel = NotificationChannel(
            "kinderlog_report_responses",
            "Tin nhắn trao đổi",
            NotificationManager.IMPORTANCE_HIGH
        ).apply {
            description = "Thông báo tin nhắn trao đổi giữa giáo viên và phụ huynh"
            enableVibration(true)
            lockscreenVisibility = Notification.VISIBILITY_PUBLIC
        }

        val emergencyChannel = NotificationChannel(
            "kinderlog_emergency",
            "Cảnh báo khẩn cấp",
            NotificationManager.IMPORTANCE_HIGH
        ).apply {
            description = "Cảnh báo sự cố sức khỏe khẩn cấp tại lớp"
            enableVibration(true)
            setBypassDnd(true)
            lockscreenVisibility = Notification.VISIBILITY_PUBLIC
        }

        manager.createNotificationChannels(
            listOf(reportsChannel, attendanceChannel, chatChannel, emergencyChannel)
        )
    }
}
