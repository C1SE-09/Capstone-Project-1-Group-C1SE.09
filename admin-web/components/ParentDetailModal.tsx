/**
 * components/ParentDetailModal.tsx
 * ================================
 * Pop-up xem chi tiết thông tin phụ huynh và danh sách các con liên kết,
 * hỗ trợ nhấn vào từng bé để xem hồ sơ chi tiết & sức khỏe và nút shortcut chỉnh sửa phụ huynh.
 */

import { Modal, Pill } from "@/components/ui-school";
import { Child, Parent } from "@/lib/admin-api";
import { useLanguage } from "@/lib/language-context";
import { formatClassName, localizeGender, localizeRelationship } from "@/lib/locale-helper";

interface ParentDetailModalProps {
  parent: Parent | null;
  allChildren: Child[];
  onClose: () => void;
  onEdit: (parent: Parent) => void;
  onViewChild?: (child: Child) => void;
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

function getChildStatusInfo(status: string, lang: string): { label: string; tone: "ok" | "info" | "bad" | "neutral" } {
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

export default function ParentDetailModal({
  parent,
  allChildren,
  onClose,
  onEdit,
  onViewChild,
}: ParentDetailModalProps) {
  const { lang } = useLanguage();

  if (!parent) return null;

  // Tổng hợp danh sách các con liên kết từ cả dữ liệu chi tiết `allChildren` lẫn `parent.children`
  const matchedFullChildren = allChildren.filter(
    (c) =>
      c.parent_id === parent.id ||
      (c.parent_ids && c.parent_ids.includes(parent.id)) ||
      (parent.child_ids && parent.child_ids.includes(c.id)) ||
      (parent.child_id && parent.child_id === c.id) ||
      (parent.children && parent.children.some((pc) => pc.id === c.id)),
  );

  // Giữ thêm các bé chỉ có trong `parent.children` nếu chưa có trong `allChildren`
  const fullChildIdSet = new Set(matchedFullChildren.map((c) => c.id));
  const fallbackChildren = (parent.children || []).filter((pc) => !fullChildIdSet.has(pc.id));

  const totalChildren = matchedFullChildren.length + fallbackChildren.length;
  const isActive = parent.status === "active";

  return (
    <Modal
      open={!!parent}
      onClose={onClose}
      title={lang === "en" ? "Parent Profile & Linked Children" : "Chi tiết phụ huynh & Danh sách con"}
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
          <button
            type="button"
            onClick={() => onEdit(parent)}
            className="kbtn kbtn-primary text-xs flex items-center gap-1.5 font-semibold"
          >
            <span>✏️</span>
            <span>{lang === "en" ? "Edit Parent" : "Chỉnh sửa phụ huynh"}</span>
          </button>
        </div>
      }
    >
      <div className="space-y-5 text-sm">
        {/* 1. Header thông tin phụ huynh */}
        <div className="flex flex-wrap items-center gap-4 p-4 rounded-card bg-[#F6F8FA] border border-[#E2E8EE]">
          <div
            className="w-14 h-14 flex items-center justify-center rounded-full text-white text-xl font-bold shrink-0 shadow-sm"
            style={{ background: "#4B6F8C" }}
          >
            {(parent.full_name || "P").charAt(0).toUpperCase()}
          </div>
          <div className="flex-1 min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h4 className="text-lg font-bold text-ink truncate">{parent.full_name}</h4>
              <Pill tone={isActive ? "ok" : "neutral"}>
                {isActive
                  ? lang === "en"
                    ? "Active"
                    : "Đang hoạt động"
                  : lang === "en"
                  ? "Inactive"
                  : "Tạm khóa"}
              </Pill>
            </div>
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 mt-1 text-xs text-ink-soft">
              <span>
                {lang === "en" ? "Relationship:" : "Quan hệ:"}{" "}
                <strong className="text-ink font-semibold">
                  {localizeRelationship(parent.relationship, lang)}
                </strong>
              </span>
              {parent.username && (
                <>
                  <span className="text-slate-300">•</span>
                  <span>
                    {lang === "en" ? "Account:" : "Tài khoản:"}{" "}
                    <code className="text-ink font-semibold bg-white px-1.5 py-0.5 rounded border border-slate-200">
                      {parent.username}
                    </code>
                  </span>
                </>
              )}
            </div>
          </div>
        </div>

        {/* 2. Thông tin liên hệ */}
        <section className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div className="p-3 rounded-control border border-line bg-white">
            <div className="text-[11px] text-ink-soft">
              {lang === "en" ? "Phone Number" : "Số điện thoại"}
            </div>
            <div className="font-semibold text-ink mt-0.5">
              📞 {parent.phone || "—"}
            </div>
          </div>
          <div className="p-3 rounded-control border border-line bg-white">
            <div className="text-[11px] text-ink-soft">Email</div>
            <div className="font-semibold text-ink mt-0.5 truncate">
              ✉️ {parent.email || (lang === "en" ? "Not provided" : "Chưa cập nhật")}
            </div>
          </div>
        </section>

        {/* 3. Danh sách con liên kết */}
        <section className="space-y-2.5">
          <div className="flex items-center justify-between">
            <h5 className="text-xs font-bold uppercase tracking-wider text-ink-soft flex items-center gap-1.5">
              <span>🧒</span>
              <span>
                {lang === "en"
                  ? `Linked Children (${totalChildren})`
                  : `Con của phụ huynh (${totalChildren})`}
              </span>
            </h5>
            {matchedFullChildren.length > 0 && onViewChild && (
              <span className="text-[11px] text-ink-faint">
                {lang === "en"
                  ? "Click a student to view full profile & health"
                  : "Nhấn vào bé để xem hồ sơ & sức khỏe chi tiết"}
              </span>
            )}
          </div>

          {totalChildren === 0 ? (
            <div className="p-4 rounded-card border border-dashed border-line bg-[#FAFBFB] text-center text-xs text-ink-faint italic">
              {lang === "en"
                ? "This parent has not been linked to any student yet."
                : "Phụ huynh này chưa được liên kết với học sinh nào."}
            </div>
          ) : (
            <div className="space-y-2.5">
              {matchedFullChildren.map((child) => {
                const statusInfo = getChildStatusInfo(child.status, lang);
                const hasAllergy = child.allergy_status === "present";

                return (
                  <div
                    key={child.id}
                    onClick={() => onViewChild?.(child)}
                    className={`p-3.5 rounded-card border border-line bg-white flex flex-col sm:flex-row sm:items-center justify-between gap-3 transition-all ${
                      onViewChild
                        ? "cursor-pointer hover:border-[#16665a]/50 hover:bg-[#F7FCFB] hover:shadow-xs"
                        : ""
                    }`}
                  >
                    <div className="flex items-center gap-3 min-w-0">
                      <div
                        className="w-10 h-10 flex items-center justify-center rounded-full text-white text-sm font-bold shrink-0 shadow-2xs"
                        style={{ background: "#8A5E12" }}
                      >
                        {(child.full_name || "B").charAt(0).toUpperCase()}
                      </div>
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="font-bold text-ink text-sm truncate">
                            {child.full_name}
                          </span>
                          {child.nickname && (
                            <span className="text-xs text-ink-soft">({child.nickname})</span>
                          )}
                          <Pill tone={statusInfo.tone}>{statusInfo.label}</Pill>
                          {hasAllergy && (
                            <Pill tone="bad">
                              {lang === "en" ? "⚠️ Allergy" : "⚠️ Có dị ứng"}
                            </Pill>
                          )}
                        </div>
                        <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 mt-1 text-xs text-ink-soft">
                          <span className="inline-flex items-center px-2 py-0.5 rounded bg-amber-50 text-amber-800 border border-amber-200 font-medium text-[11px]">
                            {child.class_name
                              ? formatClassName(child.class_name, lang)
                              : lang === "en"
                              ? "Unassigned"
                              : "Chưa xếp lớp"}
                          </span>
                          <span>
                            🎂 {formatDateDisplay(child.date_of_birth)}
                          </span>
                          <span>
                            {child.gender === "female"
                              ? localizeGender("female", lang)
                              : child.gender === "male"
                              ? localizeGender("male", lang)
                              : lang === "en"
                              ? "Other"
                              : "Khác"}
                          </span>
                        </div>
                      </div>
                    </div>

                    {onViewChild && (
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          onViewChild(child);
                        }}
                        className="kbtn kbtn-secondary text-xs py-1.5 px-3 shrink-0 self-start sm:self-center"
                        style={{ color: "#16665a", borderColor: "#B7DFD8", background: "#F2FAF8" }}
                      >
                        {lang === "en" ? "View details →" : "Xem chi tiết →"}
                      </button>
                    )}
                  </div>
                );
              })}

              {fallbackChildren.map((fc) => (
                <div
                  key={fc.id}
                  className="p-3.5 rounded-card border border-line bg-white flex items-center gap-3"
                >
                  <div
                    className="w-10 h-10 flex items-center justify-center rounded-full text-white text-sm font-bold shrink-0"
                    style={{ background: "#8A5E12" }}
                  >
                    {(fc.name || "B").charAt(0).toUpperCase()}
                  </div>
                  <div className="min-w-0">
                    <div className="font-bold text-ink text-sm truncate">{fc.name}</div>
                    <div className="mt-1">
                      <span className="inline-flex items-center px-2 py-0.5 rounded bg-amber-50 text-amber-800 border border-amber-200 font-medium text-[11px]">
                        {fc.class_name
                          ? formatClassName(fc.class_name, lang)
                          : lang === "en"
                          ? "Unassigned"
                          : "Chưa xếp lớp"}
                      </span>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </Modal>
  );
}
