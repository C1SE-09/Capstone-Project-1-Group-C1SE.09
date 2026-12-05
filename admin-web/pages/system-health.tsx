/**
 * pages/system-health.tsx
 * =======================
 * Trang giám sát sức khỏe hạ tầng dành cho Quản trị hệ thống (Admin tổng):
 *   - Nhóm 1: VPS Core (FastAPI, PostgreSQL, Redis, MinIO)
 *   - Nhóm 2: AI & Workers (RunPod GPU PhoWhisper, VPS Celery Worker, Local PyTorch LSTM)
 *   - Nhóm 3: Dịch vụ ngoài (Firebase FCM, Gmail SMTP)
 * Tự động làm mới mỗi 30 giây + nút làm mới thủ công.
 */

import { useCallback, useEffect, useState } from "react";
import AdminLayout from "@/components/AdminLayout";
import {
  fetchSystemHealthOverview,
  getErrorMessage,
  type ServiceHealthItem,
  type SystemHealthResponse,
} from "@/lib/api";

const STATUS_STYLE: Record<
  string,
  { label: string; badge: string; dot: string; border: string }
> = {
  healthy: {
    label: "Hoạt động tốt",
    badge: "bg-[#E6F3EB] text-[#06695E]",
    dot: "bg-[#087F70]",
    border: "border-[#E5E8EB]",
  },
  degraded: {
    label: "Chế độ chờ / Cảnh báo",
    badge: "bg-[#FEF3C7] text-[#92400E]",
    dot: "bg-[#D97706]",
    border: "border-[#FDE68A]",
  },
  error: {
    label: "Sự cố / Mất kết nối",
    badge: "bg-[#FEE2E2] text-[#991B1B]",
    dot: "bg-[#DC2626]",
    border: "border-[#FECACA]",
  },
};

const GROUPS: { key: string; title: string; subtitle: string }[] = [
  {
    key: "vps",
    title: "Hạ tầng VPS (Ubuntu 24.04)",
    subtitle: "Các dịch vụ lõi đang chạy trực tiếp trên máy chủ VPS",
  },
  {
    key: "ai_workers",
    title: "AI & Background Workers (RunPod / Celery)",
    subtitle: "Pipeline nhận dạng giọng nói PhoWhisper GPU và trích xuất báo cáo PyTorch LSTM + Rule-based",
  },
  {
    key: "external",
    title: "Dịch vụ bên thứ ba",
    subtitle: "Thông báo đẩy di động và dịch vụ gửi email xác thực OTP",
  },
];

function formatServerTime(iso?: string): string {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleString("vi-VN", {
      hour12: false,
      timeZone: "Asia/Ho_Chi_Minh",
    });
  } catch {
    return iso;
  }
}

function ServiceCard({ item }: { item: ServiceHealthItem }) {
  const st = STATUS_STYLE[item.status] || STATUS_STYLE.degraded;
  const meta = item.meta || {};

  return (
    <div
      className={`bg-white rounded-[16px] border ${st.border} p-5 shadow-sm hover:shadow-md transition flex flex-col justify-between gap-3`}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="text-[15px] font-bold text-[#102737] truncate">
            {item.name}
          </h3>
          <p className="text-xs text-[#65727D] mt-1 leading-relaxed">
            {item.detail}
          </p>
        </div>
        <span
          className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold shrink-0 ${st.badge}`}
        >
          <span className={`w-2 h-2 rounded-full ${st.dot}`} />
          {st.label}
        </span>
      </div>

      <div className="flex flex-wrap items-center gap-3 pt-2 border-t border-[#F1F3F5] text-xs text-[#65727D]">
        {item.latency_ms !== null && item.latency_ms !== undefined && (
          <span>
            Độ trễ:{" "}
            <strong className="text-[#102737]">{item.latency_ms} ms</strong>
          </span>
        )}
        {typeof meta.workers === "number" && (
          <span>
            Worker online:{" "}
            <strong className="text-[#102737]">{meta.workers}</strong>
          </span>
        )}
        {typeof meta.queue_depth === "number" && (
          <span>
            Hàng đợi:{" "}
            <strong className="text-[#102737]">{meta.queue_depth}</strong>
          </span>
        )}
        {typeof meta.pending_records === "number" && meta.pending_records > 0 && (
          <span className="text-[#B45309] font-semibold">
            Đang chờ STT: {meta.pending_records}
          </span>
        )}
        {typeof meta.bucket === "string" && (
          <span>
            Bucket: <strong className="text-[#102737]">{meta.bucket}</strong>
          </span>
        )}
      </div>
    </div>
  );
}

export default function SystemHealthPage() {
  const [data, setData] = useState<SystemHealthResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [autoRefresh, setAutoRefresh] = useState(true);

  const loadHealth = useCallback(async (isManual = false) => {
    if (isManual) setRefreshing(true);
    setError(null);
    try {
      const res = await fetchSystemHealthOverview();
      setData(res);
    } catch (err: unknown) {
      setError(
        getErrorMessage(
          err,
          "Không thể tải trạng thái sức khỏe hệ thống. Vui lòng thử lại sau."
        )
      );
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    loadHealth(false);
  }, [loadHealth]);

  useEffect(() => {
    if (!autoRefresh) return;
    const timer = setInterval(() => {
      loadHealth(false);
    }, 30000);
    return () => clearInterval(timer);
  }, [autoRefresh, loadHealth]);

  const overall = STATUS_STYLE[data?.overall_status || "healthy"] || STATUS_STYLE.degraded;
  const healthyCount = (data?.components || []).filter((c) => c.status === "healthy").length;
  const totalCount = (data?.components || []).length;

  return (
    <AdminLayout currentPage="system-health">
      <div className="max-w-[1200px] mx-auto px-6 py-7 space-y-6">
        {/* Header */}
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
          <div>
            <h1 className="text-2xl font-extrabold text-[#102737] tracking-tight">
              Sức khỏe hệ thống
            </h1>
            <p className="text-sm text-[#65727D] mt-1">
              Giám sát thời gian thực máy chủ VPS, RunPod GPU Worker và các dịch vụ tích hợp.
            </p>
          </div>

          <div className="flex items-center gap-3">
            <label className="inline-flex items-center gap-2 text-xs font-medium text-[#65727D] cursor-pointer select-none">
              <input
                type="checkbox"
                checked={autoRefresh}
                onChange={(e) => setAutoRefresh(e.target.checked)}
                className="rounded border-[#CBD5E1] text-[#087F70] focus:ring-[#087F70]"
              />
              Tự động làm mới (30s)
            </label>

            <button
              type="button"
              onClick={() => loadHealth(true)}
              disabled={refreshing}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-[10px] bg-[#087F70] hover:bg-[#06695E] text-white text-sm font-semibold transition disabled:opacity-60"
            >
              <svg
                className={`w-4 h-4 ${refreshing ? "animate-spin" : ""}`}
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2.2"
              >
                <path d="M21 12a9 9 0 1 1-2.64-6.36" />
                <polyline points="21 3 21 9 15 9" />
              </svg>
              {refreshing ? "Đang kiểm tra..." : "Làm mới"}
            </button>
          </div>
        </div>

        {/* Error banner */}
        {error && (
          <div className="rounded-[12px] bg-[#FEE2E2] border border-[#FECACA] px-4 py-3 text-sm text-[#991B1B] font-medium">
            {error}
          </div>
        )}

        {/* Overall summary banner */}
        {loading ? (
          <div className="bg-white rounded-[16px] border border-[#E5E8EB] p-8 flex items-center justify-center gap-3 text-sm text-[#65727D]">
            <div className="animate-spin rounded-full h-5 w-5 border-b-2 border-[#087F70]" />
            Đang kiểm tra kết nối tới VPS, RunPod và các dịch vụ...
          </div>
        ) : (
          data && (
            <>
              <div className="bg-white rounded-[16px] border border-[#E5E8EB] p-5 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 shadow-sm">
                <div className="flex items-center gap-3.5">
                  <div
                    className={`w-11 h-11 rounded-xl flex items-center justify-center ${overall.badge}`}
                  >
                    <span className={`w-3.5 h-3.5 rounded-full ${overall.dot}`} />
                  </div>
                  <div>
                    <div className="text-xs font-semibold uppercase tracking-wider text-[#65727D]">
                      Trạng thái tổng thể
                    </div>
                    <div className="text-lg font-extrabold text-[#102737] flex items-center gap-2">
                      <span>{overall.label}</span>
                      <span className="text-sm font-semibold text-[#65727D]">
                        ({healthyCount}/{totalCount} dịch vụ hoạt động tốt)
                      </span>
                    </div>
                  </div>
                </div>

                <div className="text-xs text-[#65727D] sm:text-right">
                  <div>Cập nhật gần nhất (giờ máy chủ)</div>
                  <div className="font-semibold text-[#102737] mt-0.5">
                    {formatServerTime(data.server_time)}
                  </div>
                </div>
              </div>

              {/* Grouped component cards */}
              <div className="space-y-6">
                {GROUPS.map((grp) => {
                  const items = (data.components || []).filter(
                    (c) => c.group === grp.key
                  );
                  if (items.length === 0) return null;
                  return (
                    <section key={grp.key} className="space-y-3">
                      <div>
                        <h2 className="text-base font-bold text-[#102737]">
                          {grp.title}
                        </h2>
                        <p className="text-xs text-[#65727D]">{grp.subtitle}</p>
                      </div>
                      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                        {items.map((item) => (
                          <ServiceCard key={item.key} item={item} />
                        ))}
                      </div>
                    </section>
                  );
                })}
              </div>
            </>
          )
        )}
      </div>
    </AdminLayout>
  );
}
