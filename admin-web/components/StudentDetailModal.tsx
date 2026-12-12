/**
 * components/StudentDetailModal.tsx
 * =================================
 * Pop-up xem chi tiết toàn bộ thông tin hồ sơ, phụ huynh liên kết,
 * tình trạng dị ứng / lưu ý chăm sóc và kết quả khám sức khỏe định kỳ mới nhất
 * của một học sinh, kèm nút shortcut đi qua chỉnh sửa hồ sơ & sổ sức khỏe.
 */

import useSWR from "swr";
import { Modal, Pill } from "@/components/ui-school";
import { Child, HealthExamRecord, getHealthExamRecords } from "@/lib/admin-api";
import { useLanguage } from "@/lib/language-context";
import { formatClassName, localizeGender } from "@/lib/locale-helper";

interface StudentDetailModalProps {
  child: Child | null;
  onClose: () => void;
  onEdit: (child: Child) => void;
  onGoToHealthExam: (child: Child) => void;
  onViewParent?: (parentId: string) => void;
}

function formatDateDisplay(iso?: string | null): string {
  if (!iso) return "—";
  const cleaned = iso.split("T")[0].trim();
  if (/^\d{1,2}\/\d{1,2}\/\d{4}$/.test(cleaned)) return cleaned;
  const parts = cleaned.split("-");
  if (parts.length === 3) {
    const [y, m, d] = parts;
    return `${d.padStart(2, "0")}/${m.padStart(2, "0")}/${y}`;
  }
  return cleaned;
}

function formatAgeText(dob: string | null | undefined, lang: string): string {
  if (!dob) return "";
  const cleaned = dob.split("T")[0].trim();
  let y = 0;
  let m = 0;
  let d = 0;
  if (/^\d{4}-\d{1,2}-\d{1,2}$/.test(cleaned)) {
    const parts = cleaned.split("-").map(Number);
    [y, m, d] = parts;
  } else if (/^\d{1,2}\/\d{1,2}\/\d{4}$/.test(cleaned)) {
    const parts = cleaned.split("/").map(Number);
    [d, m, y] = parts;
  }
  if (!y || isNaN(y)) return "";

  const birthDate = new Date(y, m - 1, d);
  const now = new Date();
  let years = now.getFullYear() - birthDate.getFullYear();
  let months = now.getMonth() - birthDate.getMonth();
  if (now.getDate() < birthDate.getDate()) months--;
  if (months < 0) {
    years--;
    months += 12;
  }
  years = Math.max(0, years);
  months = Math.max(0, months);

  if (lang === "en") {
    if (years === 0) return `${months} mos`;
    return months > 0 ? `${years} yrs ${months} mos` : `${years} yrs`;
  }
  if (years === 0) return `${months} tháng`;
  return months > 0 ? `${years} tuổi ${months} tháng` : `${years} tuổi`;
}

function formatCompactNumber(val: number | null | undefined): string {
  if (val == null || isNaN(val)) return "—";
  return parseFloat(val.toFixed(2)).toString();
}

function getStatusInfo(status: string, lang: string): { label: string; tone: "ok" | "info" | "neutral" | "bad" } {
  switch (status) {
    case "enrolled":
      return { label: lang === "en" ? "Enrolled" : "Đang học", tone: "ok" };
    case "graduated":
      return { label: lang === "en" ? "Graduated" : "Đã tốt nghiệp", tone: "info" };
    case "withdrawn":
      return { label: lang === "en" ? "Withdrawn" : "Thôi học", tone: "bad" };
    default:
      return { label: status || "—", tone: "neutral" };
  }
}

function getAllergyInfo(allergyStatus: string, lang: string): { label: string; tone: "bad" | "ok" | "neutral" } {
  switch (allergyStatus) {
    case "present":
      return { label: lang === "en" ? "Has allergies" : "Có dị ứng", tone: "bad" };
    case "none":
      return { label: lang === "en" ? "No known allergies" : "Không có dị ứng", tone: "ok" };
    default:
      return { label: lang === "en" ? "Unspecified" : "Chưa khai báo", tone: "neutral" };
  }
}

function getHealthCategoryBadge(
  category: string | null | undefined,
  label: string | null | undefined,
  lang: string,
): { label: string; tone: "ok" | "warn" | "bad" | "neutral" } {
  const cat = (category || "").toUpperCase();
  if (cat === "NORMAL") {
    return { label: lang === "en" ? "Normal" : label || "Bình thường", tone: "ok" };
  }
  if (cat === "UNDERWEIGHT") {
    return { label: lang === "en" ? "Underweight" : label || "Thiếu cân", tone: "warn" };
  }
  if (cat === "OVERWEIGHT") {
    return { label: lang === "en" ? "Overweight" : label || "Thừa cân", tone: "bad" };
  }
  return { label: label || (lang === "en" ? "Not classified" : "Chưa phân loại"), tone: "neutral" };
}

export default function StudentDetailModal({
  child,
  onClose,
  onEdit,
  onGoToHealthExam,
  onViewParent,
}: StudentDetailModalProps) {
  const { lang } = useLanguage();

  // Lấy bản ghi khám sức khỏe định kỳ mới nhất theo lớp của học sinh (cache bởi SWR)
  const swrKey = child ? ["student-detail-health", child.class_id || "all"] : null;
  const {
    data: healthData,
    error: healthError,
    isLoading: healthLoading,
  } = useSWR(
    swrKey,
    () => getHealthExamRecords(child?.class_id ? { class_id: child.class_id } : undefined),
    { revalidateOnFocus: false },
  );

  if (!child) return null;

  const latestHealth: HealthExamRecord | undefined = healthData?.records?.find(
    (r) => r.child_id === child.id,
  );
  const hasHealthRecord = Boolean(
    latestHealth &&
      (latestHealth.has_record ||
        latestHealth.height != null ||
        latestHealth.weight != null ||
        latestHealth.general_conclusion),
  );

  const statusInfo = getStatusInfo(child.status, lang);
  const allergyInfo = getAllergyInfo(child.allergy_status, lang);
  const ageText = formatAgeText(child.date_of_birth, lang);
  const categoryBadge = getHealthCategoryBadge(
    latestHealth?.health_category,
    latestHealth?.health_category_label,
    lang,
  );

  return (
    <Modal
      open={!!child}
      onClose={onClose}
      title={lang === "en" ? "Student Profile Details" : "Chi tiết hồ sơ học sinh"}
      size="lg"
      footer={
        <div className="flex flex-wrap items-center justify-between w-full gap-2">
          <button
            type="button"
            onClick={onClose}
            className="kbtn kbtn-secondary text-xs"
          >
            {lang === "en" ? "Close" : "Đóng"}
          </button>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => onGoToHealthExam(child)}
              className="kbtn kbtn-secondary text-xs flex items-center gap-1.5 font-semibold"
              style={{ color: "#16665a", borderColor: "#B7DFD8", background: "#F2FAF8" }}
            >
              <span>🩺</span>
              <span>{lang === "en" ? "Health Record" : "Sổ sức khỏe"}</span>
            </button>
            <button
              type="button"
              onClick={() => onEdit(child)}
              className="kbtn kbtn-primary text-xs flex items-center gap-1.5 font-semibold"
            >
              <span>✏️</span>
              <span>{lang === "en" ? "Edit Profile" : "Chỉnh sửa hồ sơ"}</span>
            </button>
          </div>
        </div>
      }
    >
      <div className="space-y-5 text-sm">
        {/* 1. Header hồ sơ học sinh */}
        <div className="flex flex-wrap items-center gap-4 p-4 rounded-card bg-[#FAF9F6] border border-[#EAE6DD]">
          <div
            className="w-14 h-14 flex items-center justify-center rounded-full text-white text-xl font-bold shrink-0 shadow-sm"
            style={{ background: "#8A5E12" }}
          >
            {(child.full_name || "B").charAt(0).toUpperCase()}
          </div>
          <div className="flex-1 min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h4 className="text-lg font-bold text-ink truncate">{child.full_name}</h4>
              <Pill tone={statusInfo.tone}>{statusInfo.label}</Pill>
            </div>
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 mt-1 text-xs text-ink-soft">
              <span>
                {lang === "en" ? "Nickname:" : "Biệt danh:"}{" "}
                <strong className="text-ink font-semibold">
                  {child.nickname || (lang === "en" ? "None" : "Chưa có")}
                </strong>
              </span>
              <span className="text-slate-300">•</span>
              <span className="inline-flex items-center px-2 py-0.5 rounded bg-amber-50 text-amber-800 border border-amber-200 font-medium">
                {child.class_name
                  ? formatClassName(child.class_name, lang)
                  : lang === "en"
                  ? "Unassigned"
                  : "Chưa xếp lớp"}
              </span>
            </div>
          </div>
        </div>

        {/* 2. Thông tin cơ bản */}
        <section className="space-y-2.5">
          <h5 className="text-xs font-bold uppercase tracking-wider text-ink-soft flex items-center gap-1.5">
            <span>📋</span>
            <span>{lang === "en" ? "Basic Information" : "Thông tin cơ bản"}</span>
          </h5>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div className="p-3 rounded-control border border-line bg-white">
              <div className="text-[11px] text-ink-soft">
                {lang === "en" ? "Date of Birth" : "Ngày sinh"}
              </div>
              <div className="font-semibold text-ink mt-0.5">
                {formatDateDisplay(child.date_of_birth)}
              </div>
              {ageText && (
                <div className="text-[11px] text-ink-faint mt-0.5">{ageText}</div>
              )}
            </div>
            <div className="p-3 rounded-control border border-line bg-white">
              <div className="text-[11px] text-ink-soft">
                {lang === "en" ? "Gender" : "Giới tính"}
              </div>
              <div className="mt-1">
                {child.gender === "female" ? (
                  <span className="text-xs px-2 py-0.5 rounded bg-pink-50 text-pink-700 border border-pink-200 font-semibold">
                    {localizeGender("female", lang)}
                  </span>
                ) : child.gender === "male" ? (
                  <span className="text-xs px-2 py-0.5 rounded bg-blue-50 text-blue-700 border border-blue-200 font-semibold">
                    {localizeGender("male", lang)}
                  </span>
                ) : (
                  <span className="text-xs px-2 py-0.5 rounded bg-slate-100 text-slate-700 border border-slate-200 font-semibold">
                    {lang === "en" ? "Other" : "Khác"}
                  </span>
                )}
              </div>
            </div>
            <div className="p-3 rounded-control border border-line bg-white">
              <div className="text-[11px] text-ink-soft">
                {lang === "en" ? "Class" : "Lớp học"}
              </div>
              <div className="font-semibold text-ink mt-0.5 truncate">
                {child.class_name
                  ? formatClassName(child.class_name, lang)
                  : lang === "en"
                  ? "Unassigned"
                  : "Chưa xếp lớp"}
              </div>
            </div>
          </div>
        </section>

        {/* 3. Phụ huynh liên kết */}
        <section className="space-y-2.5">
          <div className="flex items-center justify-between gap-2">
            <h5 className="text-xs font-bold uppercase tracking-wider text-ink-soft flex items-center gap-1.5">
              <span>👨‍👩‍👧</span>
              <span>
                {lang === "en"
                  ? `Linked Parents (${child.parents?.length ?? 0})`
                  : `Phụ huynh liên kết (${child.parents?.length ?? 0})`}
              </span>
            </h5>
            {child.parents && child.parents.length > 0 && onViewParent && (
              <span className="text-[11px] text-ink-faint">
                {lang === "en"
                  ? "Click a parent to view details"
                  : "Nhấn vào phụ huynh để xem chi tiết"}
              </span>
            )}
          </div>
          {child.parents && child.parents.length > 0 ? (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              {child.parents.map((p) => (
                <div
                  key={p.id}
                  onClick={() => onViewParent?.(p.id)}
                  className={`p-3 rounded-control border text-xs space-y-1 transition-all ${
                    p.is_primary
                      ? "border-[#16665a]/30 bg-[#F4FBF9]"
                      : "border-line bg-white"
                  } ${
                    onViewParent
                      ? "cursor-pointer hover:border-[#16665a]/60 hover:shadow-xs"
                      : ""
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="font-semibold text-ink truncate">
                      {p.name}
                      {p.relationship && (
                        <span className="text-ink-soft font-normal ml-1">
                          ({p.relationship})
                        </span>
                      )}
                    </div>
                    {p.is_primary && (
                      <Pill tone="brand">
                        {lang === "en" ? "★ Primary" : "★ Chính"}
                      </Pill>
                    )}
                  </div>
                  <div className="text-ink-soft flex flex-wrap items-center gap-x-3 gap-y-0.5">
                    <span>📞 {p.phone || (lang === "en" ? "No phone" : "Chưa có SĐT")}</span>
                    {p.email && <span className="truncate">✉️ {p.email}</span>}
                  </div>
                  {onViewParent && (
                    <div className="pt-1 text-[11px] font-semibold text-[#16665a]">
                      {lang === "en" ? "View parent details →" : "Xem chi tiết phụ huynh →"}
                    </div>
                  )}
                </div>
              ))}
            </div>
          ) : child.parent_name || child.parents_summary ? (
            <div
              onClick={() => child.parent_id && onViewParent?.(child.parent_id)}
              className={`p-3 rounded-control border border-line bg-white text-xs text-ink ${
                child.parent_id && onViewParent
                  ? "cursor-pointer hover:border-[#16665a]/60 hover:shadow-xs transition-all"
                  : ""
              }`}
            >
              <div className="font-semibold">{child.parent_name || child.parents_summary}</div>
              {child.parent_phone && (
                <div className="text-ink-soft mt-0.5">📞 {child.parent_phone}</div>
              )}
              {child.parent_id && onViewParent && (
                <div className="pt-1 text-[11px] font-semibold text-[#16665a]">
                  {lang === "en" ? "View parent details →" : "Xem chi tiết phụ huynh →"}
                </div>
              )}
            </div>
          ) : (
            <div className="p-3 rounded-control border border-dashed border-line text-xs text-ink-faint italic">
              {lang === "en"
                ? "No linked parents yet."
                : "Chưa liên kết phụ huynh nào."}
            </div>
          )}
        </section>

        {/* 4. Thông tin sức khỏe & Chăm sóc */}
        <section className="space-y-3">
          <h5 className="text-xs font-bold uppercase tracking-wider text-ink-soft flex items-center gap-1.5">
            <span>🩺</span>
            <span>{lang === "en" ? "Health & Care Information" : "Thông tin sức khỏe & Chăm sóc"}</span>
          </h5>

          {/* 4a. Dị ứng & Lưu ý chăm sóc */}
          <div className="p-3.5 rounded-card border border-line bg-white space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs font-semibold text-ink">
                {lang === "en" ? "Allergy Profile" : "Tình trạng dị ứng"}
              </span>
              <Pill tone={allergyInfo.tone}>{allergyInfo.label}</Pill>
            </div>

            {child.allergy_status === "present" || child.note ? (
              <div className="p-2.5 rounded-control bg-[#FDF8F6] border border-[#F2D5CE] text-xs text-[#8C2D19]">
                <span className="font-semibold">
                  {lang === "en" ? "Allergy details: " : "Chi tiết dị ứng: "}
                </span>
                <span>
                  {child.note || (lang === "en" ? "Not specified" : "Chưa ghi chi tiết")}
                </span>
              </div>
            ) : null}

            <div className="pt-2 border-t border-slate-100">
              <div className="text-xs font-semibold text-ink mb-1">
                {lang === "en" ? "Care Notes" : "Lưu ý chăm sóc"}
              </div>
              <div className="text-xs text-ink-soft whitespace-pre-line leading-relaxed">
                {child.care_notes ? (
                  child.care_notes
                ) : (
                  <span className="italic text-ink-faint">
                    {lang === "en" ? "No special care notes." : "Không có lưu ý chăm sóc đặc biệt."}
                  </span>
                )}
              </div>
            </div>
          </div>

          {/* 4b. Kết quả khám sức khỏe định kỳ mới nhất */}
          <div className="p-3.5 rounded-card border border-line bg-[#FAFBFB] space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs font-semibold text-ink">
                {lang === "en"
                  ? "Latest Periodic Health Check"
                  : "Kết quả khám sức khỏe định kỳ mới nhất"}
              </span>
              {hasHealthRecord && latestHealth?.examination_date && (
                <span className="text-[11px] text-ink-soft">
                  {lang === "en" ? "Date:" : "Ngày khám:"}{" "}
                  <strong className="text-ink">{formatDateDisplay(latestHealth.examination_date)}</strong>
                </span>
              )}
            </div>

            {healthLoading ? (
              <div className="py-4 text-center text-xs text-ink-soft">
                {lang === "en" ? "Loading health record..." : "Đang tải số liệu sức khỏe..."}
              </div>
            ) : healthError ? (
              <div className="p-2.5 rounded-control bg-amber-50 border border-amber-200 text-xs text-amber-800">
                {lang === "en"
                  ? "Unable to load periodic health check data right now. Please try again later."
                  : "Hiện chưa thể tải số liệu khám sức khỏe định kỳ. Vui lòng thử lại sau."}
              </div>
            ) : hasHealthRecord && latestHealth ? (
              <>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
                  <div className="p-2.5 rounded-control bg-white border border-line">
                    <div className="text-[11px] text-ink-soft">
                      {lang === "en" ? "Height" : "Chiều cao"}
                    </div>
                    <div className="text-sm font-bold text-ink mt-0.5">
                      {latestHealth.height != null
                        ? `${formatCompactNumber(latestHealth.height)} cm`
                        : "—"}
                    </div>
                  </div>
                  <div className="p-2.5 rounded-control bg-white border border-line">
                    <div className="text-[11px] text-ink-soft">
                      {lang === "en" ? "Weight" : "Cân nặng"}
                    </div>
                    <div className="text-sm font-bold text-ink mt-0.5">
                      {latestHealth.weight != null
                        ? `${formatCompactNumber(latestHealth.weight)} kg`
                        : "—"}
                    </div>
                  </div>
                  <div className="p-2.5 rounded-control bg-white border border-line">
                    <div className="text-[11px] text-ink-soft">BMI</div>
                    <div className="text-sm font-bold text-ink mt-0.5">
                      {formatCompactNumber(latestHealth.bmi)}
                    </div>
                  </div>
                  <div className="p-2.5 rounded-control bg-white border border-line">
                    <div className="text-[11px] text-ink-soft">
                      {lang === "en" ? "Classification" : "Thể trạng"}
                    </div>
                    <div className="mt-1">
                      <Pill tone={categoryBadge.tone}>{categoryBadge.label}</Pill>
                    </div>
                  </div>
                </div>

                {latestHealth.general_conclusion && (
                  <div className="p-2.5 rounded-control bg-white border border-line text-xs">
                    <span className="font-semibold text-ink">
                      {lang === "en" ? "General Conclusion: " : "Kết luận chung: "}
                    </span>
                    <span className="text-ink-soft whitespace-pre-line">
                      {latestHealth.general_conclusion}
                    </span>
                  </div>
                )}
              </>
            ) : (
              <div className="p-3 rounded-control border border-dashed border-line bg-white text-xs text-ink-faint text-center">
                {lang === "en"
                  ? "No periodic health examination data recorded yet. Click \"Health Record\" below to add measurements."
                  : "Chưa có số liệu khám sức khỏe định kỳ. Nhấn nút \"Sổ sức khỏe\" bên dưới để cập nhật chỉ số cho bé."}
              </div>
            )}
          </div>
        </section>
      </div>
    </Modal>
  );
}
