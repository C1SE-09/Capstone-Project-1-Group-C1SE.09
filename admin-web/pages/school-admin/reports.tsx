/**
 * pages/school-admin/reports.tsx
 * ==============================
 * Xem báo cáo hằng ngày của toàn trường (School Admin).
 */

import { useEffect, useMemo, useState } from "react";
import useSWR from "swr";
import SchoolAdminLayout from "@/components/SchoolAdminLayout";
import { Spinner } from "@/components/ui-school";
import { getClasses, SchoolClass } from "@/lib/admin-api";
import { ApiError, apiFetch, getStoredSchoolAdmin, getToken } from "@/lib/api";
import { useLanguage } from "@/lib/language-context";
import { formatClassName, formatTeacherName, formatTeacherNames } from "@/lib/locale-helper";

interface DailyReportActivity {
  category: string;
  title: string;
  description: string | null;
}

interface AdminDailyReportItem {
  child_id: string;
  child_name: string;
  nickname: string | null;
  class_id: string | null;
  class_name: string;
  teacher_name: string | null;
  class_teacher_names?: string[];
  report_id: string | null;
  report_date: string;
  status: "sent" | "read" | "draft" | "missing";
  summary_text: string | null;
  sent_at: string | null;
  read_at: string | null;
  activities: DailyReportActivity[];
}

interface DailyReportListResponse {
  report_date: string;
  latest_report_date?: string | null;
  total_children: number;
  sent_count: number;
  draft_count: number;
  missing_count: number;
  items: AdminDailyReportItem[];
}

function getTodayIso(): string {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, "0");
  const d = String(now.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

function formatTime(iso: string | null): string {
  if (!iso) return "—";
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return "—";
  return dt.toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" });
}

function categoryMeta(category: string, lang: string) {
  const map: Record<string, { vi: string; en: string; cls: string }> = {
    meal: { vi: "Ăn uống", en: "Meal", cls: "bg-[#E6F3EB] text-[#087F70]" },
    nap: { vi: "Ngủ trưa", en: "Nap", cls: "bg-[#EEF3F8] text-[#4B6F8C]" },
    learning: { vi: "Học tập", en: "Learning", cls: "bg-[#FEF6E6] text-[#B0791B]" },
    play: { vi: "Vui chơi", en: "Play", cls: "bg-[#F3EEFB] text-[#6B46C1]" },
    health: { vi: "Sức khỏe", en: "Health", cls: "bg-[#FDEAE5] text-[#A93832]" },
    behavior: { vi: "Hành vi", en: "Behavior", cls: "bg-[#E6F3EB] text-[#06695E]" },
    other: { vi: "Khác", en: "Other", cls: "bg-[#F4F6F8] text-[#65727D]" },
  };
  const found = map[category.toLowerCase()] ?? map.other;
  return { label: lang === "en" ? found.en : found.vi, cls: found.cls };
}

function statusMeta(status: AdminDailyReportItem["status"], lang: string) {
  switch (status) {
    case "read":
      return {
        label: lang === "en" ? "Parent Read" : "PH đã đọc",
        cls: "bg-[#E6F3EB] text-[#087F70]",
      };
    case "sent":
      return {
        label: lang === "en" ? "Sent" : "Đã gửi",
        cls: "bg-[#E6F3EB] text-[#087F70]",
      };
    case "draft":
      return {
        label: lang === "en" ? "Draft" : "Bản nháp",
        cls: "bg-[#FEF6E6] text-[#B0791B]",
      };
    default:
      return {
        label: lang === "en" ? "Missing" : "Chưa có",
        cls: "bg-[#F4F6F8] text-[#65727D]",
      };
  }
}

function csvEscape(val: string | null | undefined): string {
  const s = (val ?? "").replace(/"/g, '""');
  return `"${s}"`;
}

export default function SchoolAdminDailyReportsPage() {
  const { lang } = useLanguage();
  const [ready, setReady] = useState(false);
  const [reportDate, setReportDate] = useState<string>(getTodayIso);
  const [classId, setClassId] = useState<string>("");
  const [statusFilter, setStatusFilter] = useState<string>("");
  const [search, setSearch] = useState<string>("");
  const [debouncedSearch, setDebouncedSearch] = useState<string>("");
  const [selected, setSelected] = useState<AdminDailyReportItem | null>(null);

  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedSearch(search);
    }, 300);
    return () => clearTimeout(timer);
  }, [search]);

  useEffect(() => {
    const stored = getStoredSchoolAdmin();
    if (!getToken("schoolAdmin") || !stored) {
      window.location.href = "/login";
      return;
    }
    setReady(true);
  }, []);

  const { data: classes } = useSWR<SchoolClass[]>(
    ready ? "/api/admin/classes" : null,
    () => getClasses(),
  );

  const queryParams = useMemo(() => {
    const q: Record<string, string> = { report_date: reportDate };
    if (classId) q.class_id = classId;
    if (statusFilter) q.status = statusFilter;
    if (debouncedSearch.trim()) q.search = debouncedSearch.trim();
    return q;
  }, [reportDate, classId, statusFilter, debouncedSearch]);

  const { data, error, isLoading } = useSWR<DailyReportListResponse>(
    ready ? ["/api/admin/dashboard/daily-reports", queryParams] : null,
    ([url, q]) =>
      apiFetch<DailyReportListResponse>(url, {
        query: q as Record<string, string>,
        account: "schoolAdmin",
      }),
    { refreshInterval: 30000 },
  );

  const handleExportCsv = () => {
    if (!data || data.items.length === 0) return;
    const headers = [
      "Ngày",
      "Lớp",
      "Học sinh",
      "Biệt danh",
      "Giáo viên",
      "Trạng thái",
      "Giờ gửi",
      "Ghi chú",
      "Hoạt động chi tiết",
    ];
    const rows = data.items.map((item) => {
      const actText = item.activities
        .map((a) => `${a.title}${a.description ? `: ${a.description}` : ""}`)
        .join(" | ");
      const displayTeachers = formatTeacherNames(
        item.class_teacher_names?.length
          ? item.class_teacher_names
          : item.teacher_name
          ? [item.teacher_name]
          : [],
        lang,
      );
      return [
        csvEscape(item.report_date),
        csvEscape(item.class_name),
        csvEscape(item.child_name),
        csvEscape(item.nickname),
        csvEscape(displayTeachers === "—" ? "" : displayTeachers),
        csvEscape(statusMeta(item.status, lang).label),
        csvEscape(formatTime(item.sent_at)),
        csvEscape(item.summary_text),
        csvEscape(actText),
      ].join(",");
    });
    const csv = "\uFEFF" + [headers.map(csvEscape).join(","), ...rows].join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `bao-cao-ngay-${reportDate}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  if (!ready) return null;

  return (
    <SchoolAdminLayout
      active="reports"
      pageTitle={lang === "en" ? "Daily Reports" : "Báo cáo hằng ngày"}
      pageAction={
        <button
          type="button"
          onClick={handleExportCsv}
          disabled={!data || data.items.length === 0}
          className="px-3.5 py-2 rounded-[12px] bg-[#087F70] text-white text-xs font-bold hover:bg-[#06695E] disabled:opacity-40 transition cursor-pointer"
        >
          ⬇ {lang === "en" ? "Export Excel (CSV)" : "Xuất Excel (CSV)"}
        </button>
      }
    >
      <div className="space-y-6">
        <div>
          <h1 className="text-2xl font-extrabold text-[#102737] tracking-tight">
            {lang === "en" ? "Daily Student Reports" : "Báo cáo hằng ngày"}
          </h1>
          <p className="text-sm text-[#65727D] mt-1">
            {lang === "en"
              ? "Monitor daily reports sent by teachers to parents across all classes."
              : "Theo dõi nội dung và tiến độ gửi sổ liên lạc hằng ngày của từng học sinh theo lớp."}
          </p>
        </div>

        {/* 4 thẻ KPI đếm nhanh */}
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
          {[
            {
              key: "",
              label: lang === "en" ? "Total Students" : "Tổng học sinh",
              value: data?.total_children ?? 0,
              color: "text-[#102737]",
            },
            {
              key: "sent",
              label: lang === "en" ? "Sent" : "Đã gửi",
              value: data?.sent_count ?? 0,
              color: "text-[#087F70]",
            },
            {
              key: "draft",
              label: lang === "en" ? "Drafts" : "Bản nháp",
              value: data?.draft_count ?? 0,
              color: "text-[#B0791B]",
            },
            {
              key: "missing",
              label: lang === "en" ? "Missing" : "Chưa có",
              value: data?.missing_count ?? 0,
              color: "text-[#65727D]",
            },
          ].map((card) => {
            const active = statusFilter === card.key;
            return (
              <button
                key={card.key || "all"}
                type="button"
                onClick={() => setStatusFilter(card.key)}
                className={`text-left bg-white rounded-[20px] border p-4 shadow-soft transition cursor-pointer ${
                  active ? "border-[#087F70] ring-1 ring-[#087F70]" : "border-[#E5E8EB] hover:border-[#087F70]/50"
                }`}
              >
                <div className="text-[11px] font-bold uppercase tracking-wider text-[#65727D]">
                  {card.label}
                </div>
                <div className={`text-2xl font-extrabold mt-1 ${card.color}`}>
                  {card.value}
                </div>
              </button>
            );
          })}
        </div>

        {/* Bộ lọc */}
        <div className="bg-white rounded-[20px] border border-[#E5E8EB] p-4 shadow-soft grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          <div>
            <label className="block text-[11px] font-bold text-[#65727D] mb-1">
              {lang === "en" ? "Date" : "Ngày báo cáo"}
            </label>
            <input
              type="date"
              value={reportDate}
              onChange={(e) => setReportDate(e.target.value || getTodayIso())}
              className="w-full px-3 py-2 rounded-[10px] border border-[#E5E8EB] text-sm text-[#102737] focus:outline-none focus:border-[#087F70]"
            />
          </div>

          <div>
            <label className="block text-[11px] font-bold text-[#65727D] mb-1">
              {lang === "en" ? "Class" : "Lớp học"}
            </label>
            <select
              value={classId}
              onChange={(e) => setClassId(e.target.value)}
              className="w-full px-3 py-2 rounded-[10px] border border-[#E5E8EB] text-sm text-[#102737] bg-white focus:outline-none focus:border-[#087F70]"
            >
              <option value="">{lang === "en" ? "All classes" : "Tất cả các lớp"}</option>
              {(classes ?? []).map((c) => (
                <option key={c.id} value={c.id}>
                  {formatClassName(c.name, lang)}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-[11px] font-bold text-[#65727D] mb-1">
              {lang === "en" ? "Status" : "Trạng thái"}
            </label>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="w-full px-3 py-2 rounded-[10px] border border-[#E5E8EB] text-sm text-[#102737] bg-white focus:outline-none focus:border-[#087F70]"
            >
              <option value="">{lang === "en" ? "All statuses" : "Tất cả trạng thái"}</option>
              <option value="sent">{lang === "en" ? "Sent" : "Đã gửi"}</option>
              <option value="draft">{lang === "en" ? "Draft" : "Bản nháp"}</option>
              <option value="missing">{lang === "en" ? "Missing" : "Chưa có"}</option>
            </select>
          </div>

          <div>
            <label className="block text-[11px] font-bold text-[#65727D] mb-1">
              {lang === "en" ? "Search student" : "Tìm theo tên bé"}
            </label>
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={lang === "en" ? "Student name..." : "Nhập tên hoặc biệt danh..."}
              className="w-full px-3 py-2 rounded-[10px] border border-[#E5E8EB] text-sm text-[#102737] focus:outline-none focus:border-[#087F70]"
            />
          </div>
        </div>

        {error && (
          <div className="p-4 bg-[#FDEAE5] border border-[#A93832]/30 text-[#A93832] rounded-[16px] text-sm">
            {error instanceof ApiError &&
            error.detail &&
            !/^HTTP\s+\d{3}$/i.test(error.detail.trim())
              ? error.detail
              : lang === "en"
              ? "Unable to load daily reports. Please try again later."
              : "Không thể tải danh sách báo cáo hằng ngày. Vui lòng thử lại sau."}
          </div>
        )}

        {data &&
          !search.trim() &&
          !debouncedSearch.trim() &&
          data.sent_count === 0 &&
          data.draft_count === 0 &&
          data.latest_report_date &&
          data.latest_report_date !== reportDate && (
            <div className="p-3.5 bg-[#FEF6E6] border border-[#B0791B]/30 text-[#B0791B] rounded-[16px] text-xs flex flex-wrap items-center justify-between gap-3">
              <span>
                {lang === "en"
                  ? `No reports on ${reportDate}. Latest available date: ${data.latest_report_date}.`
                  : `Ngày ${reportDate} chưa có báo cáo nào. Ngày gần nhất có dữ liệu là ${data.latest_report_date}.`}
              </span>
              <button
                type="button"
                onClick={() => setReportDate(data.latest_report_date!)}
                className="px-3 py-1.5 rounded-[10px] bg-[#B0791B] text-white font-bold hover:opacity-90 transition cursor-pointer"
              >
                {lang === "en" ? `View ${data.latest_report_date}` : `Xem ngày ${data.latest_report_date}`}
              </button>
            </div>
          )}

        {/* Bảng danh sách */}
        <div className="bg-white rounded-[24px] border border-[#E5E8EB] shadow-soft overflow-hidden">
          {isLoading ? (
            <div className="py-12">
              <Spinner />
            </div>
          ) : !data || data.items.length === 0 ? (
            <div className="py-12 text-center text-sm text-[#8C9BA5]">
              {lang === "en" ? "No matching records found." : "Không có dữ liệu phù hợp với bộ lọc."}
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-[#E5E8EB] bg-[#F8FAFB] text-[11px] font-bold uppercase tracking-wider text-[#65727D]">
                    <th className="py-3 px-4">{lang === "en" ? "Student" : "Học sinh"}</th>
                    <th className="py-3 px-4">{lang === "en" ? "Class" : "Lớp"}</th>
                    <th className="py-3 px-4">{lang === "en" ? "Teacher" : "Giáo viên"}</th>
                    <th className="py-3 px-4">{lang === "en" ? "Status" : "Trạng thái"}</th>
                    <th className="py-3 px-4">{lang === "en" ? "Notes" : "Ghi chú"}</th>
                    <th className="py-3 px-4 text-right">{lang === "en" ? "Action" : "Chi tiết"}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#E5E8EB] text-sm">
                  {data.items.map((item) => {
                    const st = statusMeta(item.status, lang);
                    return (
                      <tr key={item.child_id} className="hover:bg-[#F8FAFB]/70 transition">
                        <td className="py-3 px-4">
                          <div className="font-semibold text-slate-800 text-sm">{item.child_name}</div>
                          {item.nickname && (
                            <div className="text-xs text-[#8C9BA5]">({item.nickname})</div>
                          )}
                        </td>
                        <td className="py-3 px-4 text-[#65727D] font-medium">
                          {item.class_name ? formatClassName(item.class_name, lang) : "—"}
                        </td>
                        <td className="py-3 px-4 text-[#65727D]">
                          {formatTeacherNames(
                            item.class_teacher_names?.length
                              ? item.class_teacher_names
                              : item.teacher_name
                              ? [item.teacher_name]
                              : [],
                            lang,
                          )}
                        </td>
                        <td className="py-3 px-4">
                          <span className={`inline-flex px-2.5 py-1 rounded-full text-xs font-bold ${st.cls}`}>
                            {st.label}
                          </span>
                          {item.sent_at && (
                            <div className="text-[11px] text-[#8C9BA5] mt-0.5">
                              {formatTime(item.sent_at)}
                            </div>
                          )}
                        </td>
                        <td className="py-3 px-4 max-w-[320px]">
                          <p className="text-xs text-[#65727D] line-clamp-2">
                            {item.summary_text ||
                              (item.activities.length > 0
                                ? item.activities
                                    .map((a) => (a.description ? `${a.title}: ${a.description}` : a.title))
                                    .join(" · ")
                                : "—")}
                          </p>
                        </td>
                        <td className="py-3 px-4 text-right">
                          {item.report_id ? (
                            <button
                              type="button"
                              onClick={() => setSelected(item)}
                              className="px-3 py-1.5 rounded-[10px] bg-[#E6F3EB] text-[#087F70] text-xs font-bold hover:bg-[#087F70] hover:text-white transition cursor-pointer"
                            >
                              {lang === "en" ? "View" : "Xem chi tiết"}
                            </button>
                          ) : (
                            <span className="text-xs text-[#8C9BA5]">—</span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      {/* Modal chi tiết báo cáo */}
      {selected && (
        <div
          className="fixed inset-0 z-50 bg-[#102737]/40 backdrop-blur-[1px] flex items-center justify-center p-4"
          onClick={() => setSelected(null)}
        >
          <div
            className="bg-white rounded-[24px] border border-[#E5E8EB] shadow-pop w-full max-w-2xl max-h-[85vh] flex flex-col overflow-hidden"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="px-6 py-4 border-b border-[#E5E8EB] flex items-start justify-between gap-4">
              <div>
                <h2 className="text-lg font-extrabold text-[#102737]">
                  {selected.child_name}
                  {selected.nickname ? ` (${selected.nickname})` : ""}
                </h2>
                <p className="text-xs text-[#65727D] mt-0.5">
                  {selected.class_name ? formatClassName(selected.class_name, lang) : ""} ·{" "}
                  {selected.report_date} ·{" "}
                  {formatTeacherNames(
                    selected.class_teacher_names?.length
                      ? selected.class_teacher_names
                      : selected.teacher_name
                      ? [selected.teacher_name]
                      : [],
                    lang,
                  )}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setSelected(null)}
                className="w-8 h-8 rounded-full bg-[#F4F6F8] text-[#65727D] hover:text-[#102737] font-bold flex items-center justify-center cursor-pointer"
              >
                ✕
              </button>
            </div>

            <div className="p-6 space-y-5 overflow-y-auto">
              <div className="flex flex-wrap items-center gap-3 text-xs">
                <span className={`px-3 py-1 rounded-full font-bold ${statusMeta(selected.status, lang).cls}`}>
                  {statusMeta(selected.status, lang).label}
                </span>
                {selected.teacher_name &&
                  selected.class_teacher_names &&
                  selected.class_teacher_names.length > 0 &&
                  formatTeacherName(selected.teacher_name, lang) !==
                    formatTeacherNames(selected.class_teacher_names, lang) && (
                    <span className="text-[#65727D]">
                      {lang === "en" ? "Sent by:" : "Người gửi:"}{" "}
                      <b>{formatTeacherName(selected.teacher_name, lang)}</b>
                    </span>
                  )}
                {selected.sent_at && (
                  <span className="text-[#65727D]">
                    {lang === "en" ? "Sent at:" : "Gửi lúc:"} <b>{formatTime(selected.sent_at)}</b>
                  </span>
                )}
                {selected.read_at && (
                  <span className="text-[#087F70]">
                    {lang === "en" ? "Read at:" : "PH đọc lúc:"} <b>{formatTime(selected.read_at)}</b>
                  </span>
                )}
              </div>

              {selected.summary_text && (
                <div className="p-4 rounded-[16px] bg-[#E6F3EB]/60 border border-[#087F70]/15">
                  <div className="text-xs font-bold uppercase tracking-wider text-[#087F70] mb-1">
                    {lang === "en" ? "Daily Notes" : "Ghi chú trong ngày"}
                  </div>
                  <p className="text-sm text-[#102737] leading-relaxed whitespace-pre-line">
                    {selected.summary_text}
                  </p>
                </div>
              )}

              <div>
                <div className="text-xs font-bold uppercase tracking-wider text-[#65727D] mb-2.5">
                  {lang === "en" ? "Activity Details" : "Chi tiết hoạt động"} ({selected.activities.length})
                </div>
                {selected.activities.length === 0 ? (
                  <p className="text-xs text-[#8C9BA5]">
                    {lang === "en" ? "No detailed activities recorded." : "Chưa có mục hoạt động chi tiết."}
                  </p>
                ) : (
                  <div className="space-y-2.5">
                    {selected.activities.map((act, idx) => {
                      const cat = categoryMeta(act.category, lang);
                      return (
                        <div
                          key={idx}
                          className="p-3.5 rounded-[16px] border border-[#E5E8EB] bg-[#FFFFFF]"
                        >
                          <div className="flex items-center gap-2 mb-1">
                            <span className={`px-2 py-0.5 rounded-full text-[11px] font-bold ${cat.cls}`}>
                              {cat.label}
                            </span>
                            <span className="font-bold text-sm text-[#102737]">{act.title}</span>
                          </div>
                          {act.description && (
                            <p className="text-xs text-[#65727D] leading-relaxed">
                              {act.description}
                            </p>
                          )}
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>
      )}
    </SchoolAdminLayout>
  );
}
