/**
 * pages/school-admin/classes.tsx
 * ===============================
 * CRUD lớp học:
 *   - Search bar + nút Thêm/Làm mới/Xuất Excel.
 *   - Bảng danh sách (desktop) / Cards (mobile).
 *   - Drawer chỉnh sửa: Tên lớp, Khối, Phòng, Sĩ số tối đa.
 *   - Quy tắc: chỉ xóa lớp khi đã hết học sinh (backend chặn 400 nếu còn bé).
 */

import { useEffect, useMemo, useState } from "react";
import useSWR from "swr";
import SchoolAdminLayout from "@/components/SchoolAdminLayout";
import {
  Drawer,
  FormField,
  Pill,
  SearchBar,
  Spinner,
  ConfirmDialog,
  Toast,
} from "@/components/ui-school";
import { clearToken, getErrorMessage, getErrorStatus, getStoredSchoolAdmin, getToken } from "@/lib/api";
import { useLanguage } from "@/lib/language-context";
import { formatClassName, formatTeacherName, formatTeacherNames, localizeGradeLabel } from "@/lib/locale-helper";
import { exportToExcel } from "@/lib/excel-helper";
import {
  SchoolClass,
  ClassPayload,
  createClass,
  deleteClass,
  deleteClassesBatch,
  getClasses,
  updateClass,
} from "@/lib/admin-api";

interface ClassFormState {
  name: string;
  grade_label: string;
  grade_custom: boolean;
  room_number: string;
  capacity: string;
}

const EMPTY_FORM: ClassFormState = {
  name: "",
  grade_label: "",
  grade_custom: false,
  room_number: "",
  capacity: "",
};

const GRADE_OPTIONS = ["Nhà trẻ", "Mầm", "Chồi", "Lá", "Mẫu giáo"];
const GRADE_OTHER = "Khác";
const GRADE_CAPACITY_RULES: Record<string, { min: number; max: number }> = {
  "Mầm": { min: 25, max: 28 },
  "Chồi": { min: 30, max: 33 },
  "Lá": { min: 35, max: 38 },
};
const MAX_TEACHERS_PER_CLASS = 2;

export default function SchoolAdminClassesPage() {
  const { t, lang } = useLanguage();
  const [ready, setReady] = useState(false);
  const [query, setQuery] = useState("");
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [editing, setEditing] = useState<SchoolClass | null>(null);
  const [form, setForm] = useState<ClassFormState>(EMPTY_FORM);
  const [saving, setSaving] = useState(false);
  const [confirmDel, setConfirmDel] = useState<SchoolClass | null>(null);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [confirmBulkDel, setConfirmBulkDel] = useState(false);
  const [bulkDeleting, setBulkDeleting] = useState(false);
  const [toast, setToast] = useState<{ msg: string; tone: "ok" | "bad" | "brand" | "warn" } | null>(null);

  useEffect(() => {
    if (!getToken() || !getStoredSchoolAdmin()) {
      window.location.href = "/login";
      return;
    }
    setReady(true);
  }, []);

  const { data: classes, error: classesError, mutate } = useSWR<SchoolClass[]>(
    ready ? "classes" : null,
    () => getClasses(),
    { refreshInterval: 30000 },
  );

  useEffect(() => {
    if (classesError && getErrorStatus(classesError) === 401) {
      clearToken("schoolAdmin");
      window.location.href = "/login";
    }
  }, [classesError]);

  const filtered = useMemo(() => {
    const list = classes ?? [];
    const q = query.toLowerCase().trim();
    if (!q) return list;
    return list.filter(
      (c) =>
        c.name.toLowerCase().includes(q) ||
        (c.grade_label || "").toLowerCase().includes(q) ||
        (c.room_number || "").toLowerCase().includes(q) ||
        (c.teacher_names || []).some((tn) => tn.toLowerCase().includes(q)) ||
        (c.teachers || []).some((t) => t.full_name.toLowerCase().includes(q)),
    );
  }, [classes, query]);

  /** Danh sách phòng đã có ở lớp khác (trừ lớp đang sửa) — để user tránh nhập trùng. */
  const usedRooms = useMemo(() => {
    const list = classes ?? [];
    return Array.from(
      new Set(
        list
          .filter((c) => c.id !== editing?.id && (c.room_number || "").trim())
          .map((c) => (c.room_number || "").trim())
      )
    ).sort();
  }, [classes, editing]);

  function handleExportExcel() {
    if (!filtered || filtered.length === 0) {
      setToast({ msg: "Không có dữ liệu lớp để xuất", tone: "warn" });
      return;
    }
    const headers = ["Tên lớp", "Khối", "Phòng", "Sĩ số tối đa", "Số học sinh", "Giáo viên"];
    const rows = filtered.map((c) => {
      const names = c.teacher_names?.length
        ? c.teacher_names
        : (c.teachers || []).map((t) => t.full_name);
      const teacherText = names.length > 0
        ? `${formatTeacherNames(names, lang)} (${c.teacher_count ?? names.length}/${c.max_teachers ?? MAX_TEACHERS_PER_CLASS})`
        : `${c.teacher_count ?? 0}/${c.max_teachers ?? MAX_TEACHERS_PER_CLASS}`;
      return [
        c.name,
        c.grade_label || "",
        c.room_number || "",
        c.capacity != null ? String(c.capacity) : "",
        c.student_count != null ? String(c.student_count) : "",
        teacherText,
      ];
    });
    exportToExcel("danh_sach_lop.xlsx", "Lop", headers, rows);
    setToast({ msg: `Đã xuất ${rows.length} lớp ra file Excel`, tone: "ok" });
  }

  function openCreate() {
    setEditing(null);
    setForm(EMPTY_FORM);
    setDrawerOpen(true);
  }

  function openEdit(c: SchoolClass) {
    setEditing(c);
    const gl = c.grade_label || "";
    setForm({
      name: c.name,
      grade_label: gl,
      grade_custom: !!gl && !GRADE_OPTIONS.includes(gl),
      room_number: c.room_number || "",
      capacity: c.capacity != null ? String(c.capacity) : "",
    });
    setDrawerOpen(true);
  }

  function toPayload(): ClassPayload | null {
    const name = form.name.trim();
    if (!name) {
      setToast({ msg: "Vui lòng nhập tên lớp", tone: "bad" });
      return null;
    }
    const room = form.room_number.trim();
    if (room) {
      const dupRoom = (classes || []).find(
        (c) =>
          c.room_number &&
          c.room_number.trim().toLowerCase() === room.toLowerCase() &&
          (!editing || c.id !== editing.id)
      );
      if (dupRoom) {
        setToast({
          msg: `Phòng "${room}" đã được sử dụng cho "${dupRoom.name}". Vui lòng chọn phòng khác!`,
          tone: "bad",
        });
        return null;
      }
    }
    const gradeRule = GRADE_CAPACITY_RULES[form.grade_label.trim()];
    let capacity: number | null = null;
    if (form.capacity.trim()) {
      capacity = Number(form.capacity.trim());
      if (!Number.isInteger(capacity) || capacity <= 0) {
        setToast({ msg: "Sĩ số tối đa phải là số nguyên dương", tone: "bad" });
        return null;
      }
      if (gradeRule && (capacity < gradeRule.min || capacity > gradeRule.max)) {
        setToast({
          msg: `Sĩ số tối đa khối ${form.grade_label.trim()} phải từ ${gradeRule.min} đến ${gradeRule.max} học sinh (tối thiểu ${gradeRule.min}, chênh lệch 0–3 bé)`,
          tone: "bad",
        });
        return null;
      }
    } else if (gradeRule) {
      capacity = gradeRule.max;
    }
    return {
      name,
      grade_label: form.grade_label.trim() || null,
      room_number: room || null,
      capacity,
    };
  }

  async function handleSave() {
    const payload = toPayload();
    if (!payload) return;
    setSaving(true);
    try {
      if (editing) {
        await updateClass(editing.id, payload);
        setToast({ msg: "Đã cập nhật lớp", tone: "ok" });
      } else {
        await createClass(payload);
        setToast({ msg: "Đã tạo lớp mới", tone: "ok" });
      }
      setDrawerOpen(false);
      mutate();
    } catch (err: unknown) {
      setToast({ msg: getErrorMessage(err, "Không thể lưu lớp"), tone: "bad" });
    } finally {
      setSaving(false);
    }
  }

  async function handleDelete(c: SchoolClass) {
    try {
      await deleteClass(c.id);
      setToast({ msg: `Đã xóa lớp ${c.name}`, tone: "ok" });
      setSelectedIds((prev) => prev.filter((id) => id !== c.id));
      mutate();
    } catch (err: unknown) {
      setToast({ msg: getErrorMessage(err, "Không thể xóa lớp"), tone: "bad" });
    }
    setConfirmDel(null);
  }

  const allSelected =
    filtered.length > 0 && filtered.every((c) => selectedIds.includes(c.id));
  const someSelected = selectedIds.length > 0 && !allSelected;

  function toggleSelectAll() {
    if (allSelected) {
      setSelectedIds([]);
    } else {
      setSelectedIds(filtered.map((c) => c.id));
    }
  }

  function toggleSelect(id: string) {
    setSelectedIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  }

  async function handleBulkDelete() {
    if (selectedIds.length === 0) return;
    setBulkDeleting(true);
    try {
      const res = await deleteClassesBatch(selectedIds);
      setToast({ msg: res.message || `Đã xóa ${selectedIds.length} lớp`, tone: res.blocked && res.blocked.length > 0 ? "warn" : "ok" });
      setSelectedIds([]);
      mutate();
    } catch (err: unknown) {
      setToast({ msg: getErrorMessage(err, "Không thể xóa hàng loạt lớp"), tone: "bad" });
    } finally {
      setBulkDeleting(false);
      setConfirmBulkDel(false);
    }
  }

  if (!ready) return null;

  return (
    <SchoolAdminLayout
      active="classes"
      pageTitle={t("classes.title", "Quản lý lớp học")}
      pageAction={
        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={() => {
              mutate();
              setToast({ msg: lang === "en" ? "Synchronized latest data" : "Đã đồng bộ dữ liệu mới nhất", tone: "brand" });
            }}
            className="px-3 py-2 rounded-full border border-[#E5E8EB] bg-white text-[#102737] hover:bg-[#F6F7F8] font-bold text-xs transition"
            title={lang === "en" ? "Refresh" : "Làm mới"}
          >
            ↻
          </button>
          <button
            onClick={handleExportExcel}
            className="px-4 py-2 rounded-full border border-[#E5E8EB] bg-white text-[#102737] hover:bg-[#F6F7F8] font-bold text-xs flex items-center gap-1.5 transition"
            title={lang === "en" ? "Export list to Excel" : "Xuất danh sách ra file Excel"}
          >
            {lang === "en" ? "📥 Export Excel" : "📥 Xuất Excel"}
          </button>
          <button
            onClick={openCreate}
            className="px-4 py-2 rounded-full bg-[#087F70] hover:bg-[#06695E] text-white font-bold text-xs shadow-sm flex items-center gap-1.5 transition"
          >
            {lang === "en" ? "+ Add Class" : "+ Thêm lớp"}
          </button>
        </div>
      }
    >
      <div className="card p-3 mb-3 flex flex-col sm:flex-row gap-2.5 items-stretch sm:items-center">
        <div className="flex-1">
          <SearchBar
            value={query}
            onChange={setQuery}
            placeholder={lang === "en" ? "Search class, grade, room, teacher..." : "Tìm lớp, khối, phòng, giáo viên..."}
          />
        </div>
      </div>

      <div className="card overflow-hidden">
        {!classes && !classesError ? (
          <Spinner />
        ) : classesError ? (
          <div className="text-center py-12">
            <div className="text-bad font-semibold mb-2">
              {getErrorStatus(classesError) === 401
                ? (lang === "en" ? "Session expired. Redirecting to login..." : "Phiên đăng nhập đã hết hạn. Đang chuyển về trang đăng nhập...")
                : (lang === "en"
                    ? `Unable to load classes. ${getErrorMessage(classesError, "Please check your connection and try again.")}`
                    : `Không thể tải danh sách lớp. ${getErrorMessage(classesError, "Vui lòng kiểm tra lại kết nối và thử lại.")}`)}
            </div>
            <button onClick={() => mutate()} className="kbtn kbtn-secondary mt-2">
              {lang === "en" ? "Retry" : "Thử lại"}
            </button>
          </div>
        ) : filtered.length === 0 ? (
          <div className="text-center py-12">
            <div className="text-5xl mb-2">🏫</div>
            <div className="text-ink font-semibold">{lang === "en" ? "No classes yet" : "Chưa có lớp nào"}</div>
            <div className="text-sm text-ink-soft mt-1">
              {query
                ? (lang === "en" ? "No matching results." : "Không có kết quả phù hợp.")
                : (lang === "en" ? 'Click "+ Add Class" to create one.' : 'Bấm "+ Thêm lớp" để tạo mới.')}
            </div>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead
                className="text-xs uppercase tracking-wider transition-colors duration-200"
                style={{
                  background: selectedIds.length > 0 ? "#FDF8F6" : "#EFECE5",
                  color: selectedIds.length > 0 ? "#BB4A34" : "#605D57",
                }}
              >
                {selectedIds.length > 0 ? (
                  <tr className="border-b border-[#F2D5CE]">
                    <th className="px-3 py-2.5 text-center w-10">
                      <input
                        type="checkbox"
                        className="rounded cursor-pointer"
                        checked={allSelected}
                        ref={(el) => {
                          if (el) el.indeterminate = someSelected;
                        }}
                        onChange={toggleSelectAll}
                        title={lang === "en" ? "Deselect all" : "Bỏ chọn tất cả"}
                      />
                    </th>
                    <th colSpan={4} className="px-4 py-2.5 text-left font-semibold normal-case text-xs">
                      <div className="flex items-center gap-2">
                        <span className="w-5 h-5 rounded-full flex items-center justify-center text-[10px] text-white font-bold bg-[#BB4A34]">
                          {selectedIds.length}
                        </span>
                        <span className="text-[#BB4A34] font-bold">
                          {lang === "en" ? `Selected ${selectedIds.length} classes` : `Đã chọn ${selectedIds.length} lớp`}
                        </span>
                      </div>
                    </th>
                    <th colSpan={2} className="px-4 py-2.5 text-right font-semibold normal-case">
                      <div className="flex items-center justify-end gap-2">
                        <button
                          onClick={() => setSelectedIds([])}
                          className="kbtn kbtn-secondary text-[11px] py-1 px-2.5 h-auto leading-none"
                          disabled={bulkDeleting}
                        >
                          {lang === "en" ? "Deselect" : "Bỏ chọn"}
                        </button>
                        <button
                          onClick={() => setConfirmBulkDel(true)}
                          className="kbtn text-[11px] py-1 px-2.5 h-auto leading-none text-white font-medium flex items-center gap-1.5"
                          style={{ background: "#BB4A34" }}
                          disabled={bulkDeleting}
                        >
                          <span>🗑️</span>
                          <span>{lang === "en" ? `Delete selected (${selectedIds.length})` : `Xóa đã chọn (${selectedIds.length})`}</span>
                        </button>
                      </div>
                    </th>
                  </tr>
                ) : (
                  <tr>
                    <th className="px-3 py-3 text-center w-10">
                      <input
                        type="checkbox"
                        className="rounded cursor-pointer"
                        checked={allSelected}
                        ref={(el) => {
                          if (el) el.indeterminate = someSelected;
                        }}
                        onChange={toggleSelectAll}
                        title={lang === "en" ? "Select all visible classes" : "Chọn tất cả lớp hiển thị"}
                      />
                    </th>
                    <th className="px-4 py-3 text-left font-semibold">{lang === "en" ? "Class Name" : "Tên lớp"}</th>
                    <th className="px-4 py-3 text-left font-semibold">{lang === "en" ? "Grade" : "Khối"}</th>
                    <th className="px-4 py-3 text-left font-semibold">{lang === "en" ? "Room" : "Phòng"}</th>
                    <th className="px-4 py-3 text-left font-semibold">{lang === "en" ? "Capacity" : "Sĩ số"}</th>
                    <th className="px-4 py-3 text-left font-semibold">{lang === "en" ? "Teachers" : "Giáo viên"}</th>
                    <th className="px-4 py-3 text-right font-semibold">{lang === "en" ? "Actions" : "Thao tác"}</th>
                  </tr>
                )}
              </thead>
              <tbody>
                {filtered.map((c, idx) => {
                  const isSelected = selectedIds.includes(c.id);
                  const count = c.student_count ?? 0;
                  const gradeRule = GRADE_CAPACITY_RULES[(c.grade_label || "").trim()];
                  const underMin = gradeRule ? count < gradeRule.min : false;
                  const full = c.capacity != null && count >= c.capacity;
                  const teacherCount = c.teacher_count ?? 0;
                  const maxTeachers = c.max_teachers ?? MAX_TEACHERS_PER_CLASS;
                  return (
                    <tr
                      key={c.id}
                      className={`${idx > 0 ? "border-t border-line" : ""} ${
                        isSelected ? "bg-[#FDF8F6]" : ""
                      }`}
                    >
                      <td className="px-3 py-3 text-center">
                        <input
                          type="checkbox"
                          className="rounded cursor-pointer"
                          checked={isSelected}
                          onChange={() => toggleSelect(c.id)}
                        />
                      </td>
                      <td className="px-4 py-3">
                        <a
                          href={`/school-admin/students?class=${c.id}`}
                          className="flex items-center gap-2.5 group"
                          title={lang === "en" ? `View students of ${formatClassName(c.name, lang)}` : `Xem học sinh lớp ${c.name}`}
                        >
                          <div
                            className="w-9 h-9 flex items-center justify-center rounded-full font-bold text-white"
                            style={{ background: "#16665a" }}
                          >
                            {c.name.charAt(0).toUpperCase()}
                          </div>
                          <div className="font-semibold text-slate-800 text-sm group-hover:underline">{formatClassName(c.name, lang)}</div>
                        </a>
                      </td>
                      <td className="px-4 py-3">
                        {c.grade_label ? (
                          <Pill tone="brand">{localizeGradeLabel(c.grade_label, lang)}</Pill>
                        ) : (
                          <span className="text-xs text-ink-faint">—</span>
                        )}
                      </td>
                      <td className="px-4 py-3">
                        <div className="text-ink">{c.room_number || "—"}</div>
                      </td>
                      <td className="px-4 py-3">
                        <Pill tone={full || underMin ? "warn" : "ok"}>
                          {count}{c.capacity != null ? `/${c.capacity}` : (lang === "en" ? " children" : " bé")}
                        </Pill>
                      </td>
                      <td className="px-4 py-3">
                        <div className="flex flex-col items-start gap-1">
                          {(() => {
                            const names = c.teacher_names?.length
                              ? c.teacher_names
                              : (c.teachers || []).map((t) => t.full_name);
                            if (names.length === 0) {
                              return (
                                <span className="text-xs italic text-ink-faint">
                                  {lang === "en" ? "Unassigned" : "Chưa phân công"}
                                </span>
                              );
                            }
                            return (
                              <div className="flex flex-col gap-0.5">
                                {names.map((tName, tIdx) => (
                                  <span key={`${c.id}-t-${tIdx}`} className="text-xs font-medium text-ink">
                                    • {formatTeacherName(tName, lang)}
                                  </span>
                                ))}
                              </div>
                            );
                          })()}
                          <Pill tone={teacherCount >= maxTeachers ? "ok" : "warn"}>
                            {teacherCount}/{maxTeachers}
                          </Pill>
                        </div>
                      </td>
                      <td className="px-4 py-3 text-right whitespace-nowrap">
                        <div className="inline-flex items-center justify-end gap-2">
                          <button
                            type="button"
                            onClick={() => openEdit(c)}
                            className="px-2.5 py-1 rounded-lg text-xs font-semibold text-ink hover:bg-slate-100 transition-colors"
                          >
                            {lang === "en" ? "Edit" : "Sửa"}
                          </button>
                          <button
                            type="button"
                            onClick={() => setConfirmDel(c)}
                            className="px-2.5 py-1 rounded-lg text-xs font-semibold text-bad hover:bg-bad-tint transition-colors"
                            title={count > 0
                              ? (lang === "en" ? `Class still has ${count} students — transfer them first` : `Lớp còn ${count} bé — phải chuyển hết mới xóa được`)
                              : (lang === "en" ? "Delete class" : "Xóa lớp")}
                          >
                            {lang === "en" ? "Delete" : "Xóa"}
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="text-xs text-ink-faint mt-2">
        {lang === "en" ? (
          <>Total: <span className="font-bold text-ink">{filtered.length}</span> classes</>
        ) : (
          <>Tổng: <span className="font-bold text-ink">{filtered.length}</span> lớp</>
        )}
      </div>

      {/* Drawer chỉnh sửa */}
      <Drawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        title={editing ? (lang === "en" ? "Edit Class" : "Chỉnh sửa lớp") : (lang === "en" ? "Add New Class" : "Thêm lớp mới")}
        footer={
          <>
            <button
              onClick={() => setDrawerOpen(false)}
              className="kbtn kbtn-secondary"
              disabled={saving}
            >
              {lang === "en" ? "Cancel" : "Hủy"}
            </button>
            <button onClick={handleSave} className="kbtn kbtn-primary" disabled={saving}>
              {saving
                ? (lang === "en" ? "Saving..." : "Đang lưu...")
                : editing
                ? (lang === "en" ? "Save changes" : "Lưu thay đổi")
                : (lang === "en" ? "Create Class" : "Tạo lớp")}
            </button>
          </>
        }
      >
        <FormField label={lang === "en" ? "Class Name" : "Tên lớp"} required>
          <input
            className="kinput"
            value={form.name}
            onChange={(e) => setForm({ ...form, name: e.target.value })}
            placeholder={lang === "en" ? "e.g. Mam A" : "Lớp Mầm 1"}
          />
        </FormField>
        <FormField label={lang === "en" ? "Grade Level" : "Khối"}>
          <select
            className="kinput"
            value={
              form.grade_custom
                ? GRADE_OTHER
                : GRADE_OPTIONS.includes(form.grade_label)
                ? form.grade_label
                : ""
            }
            onChange={(e) => {
              const v = e.target.value;
              if (v === GRADE_OTHER) {
                setForm({ ...form, grade_custom: true, grade_label: "" });
              } else {
                const rule = GRADE_CAPACITY_RULES[v];
                let nextCap = form.capacity;
                if (rule) {
                  const cur = Number(form.capacity.trim());
                  if (!form.capacity.trim() || !Number.isInteger(cur) || cur < rule.min || cur > rule.max) {
                    nextCap = String(rule.max);
                  }
                }
                setForm({ ...form, grade_custom: false, grade_label: v, capacity: nextCap });
              }
            }}
          >
            <option value="">{lang === "en" ? "— Select grade —" : "— Chọn khối —"}</option>
            {GRADE_OPTIONS.map((g) => (
              <option key={g} value={g}>{localizeGradeLabel(g, lang)}</option>
            ))}
            <option value={GRADE_OTHER}>{localizeGradeLabel(GRADE_OTHER, lang)}</option>
          </select>
          {form.grade_custom && (
            <input
              className="kinput mt-2"
              value={form.grade_label}
              onChange={(e) => setForm({ ...form, grade_label: e.target.value })}
              placeholder={lang === "en" ? "Enter grade name..." : "Nhập tên khối..."}
            />
          )}
        </FormField>
        <FormField
          label={lang === "en" ? "Room" : "Phòng"}
          hint={
            usedRooms.length > 0
              ? (lang === "en" ? `Rooms in use: ${usedRooms.join(", ")}` : `Phòng đã dùng: ${usedRooms.join(", ")}`)
              : undefined
          }
        >
          <input
            className="kinput"
            value={form.room_number}
            onChange={(e) => setForm({ ...form, room_number: e.target.value })}
            placeholder="P.101"
          />
        </FormField>
        {(() => {
          const rule = !form.grade_custom ? GRADE_CAPACITY_RULES[form.grade_label.trim()] : undefined;
          return (
            <FormField
              label={lang === "en" ? "Max Capacity" : "Sĩ số tối đa"}
              hint={
                rule
                  ? (lang === "en"
                      ? `Grade rule: ${rule.min}–${rule.max} students (min ${rule.min}, +0..3)`
                      : `Định mức khối ${form.grade_label.trim()}: ${rule.min}–${rule.max} bé (tối thiểu ${rule.min}, chênh lệch 0–3)`)
                  : (lang === "en" ? "Leave blank for unlimited" : "Bỏ trống nếu không giới hạn")
              }
            >
              <input
                className="kinput"
                type="number"
                min={rule ? rule.min : 1}
                max={rule ? rule.max : undefined}
                value={form.capacity}
                onChange={(e) => setForm({ ...form, capacity: e.target.value })}
                placeholder={rule ? String(rule.max) : "30"}
              />
            </FormField>
          );
        })()}
        {editing && (
          <div className="rounded-control border border-line bg-[#FAFBFB] px-3 py-2.5 text-xs space-y-1.5">
            <div className="font-semibold text-ink">
              {lang === "en"
                ? `Assigned Teachers (${editing.teacher_count ?? (editing.teachers?.length || 0)}/${editing.max_teachers ?? MAX_TEACHERS_PER_CLASS})`
                : `Giáo viên phụ trách (${editing.teacher_count ?? (editing.teachers?.length || 0)}/${editing.max_teachers ?? MAX_TEACHERS_PER_CLASS})`}
            </div>
            {editing.teachers && editing.teachers.length > 0 ? (
              <div className="space-y-1">
                {editing.teachers.map((t) => (
                  <div key={t.id} className="flex items-center justify-between gap-2 text-ink-soft">
                    <span className="font-medium text-ink">• {formatTeacherName(t.full_name, lang)}</span>
                    {t.phone && <span className="text-[11px]">{t.phone}</span>}
                  </div>
                ))}
              </div>
            ) : editing.teacher_names && editing.teacher_names.length > 0 ? (
              <div className="space-y-1">
                {editing.teacher_names.map((tName, idx) => (
                  <div key={idx} className="font-medium text-ink">
                    • {formatTeacherName(tName, lang)}
                  </div>
                ))}
              </div>
            ) : (
              <div className="italic text-ink-faint">
                {lang === "en" ? "No teachers assigned yet." : "Chưa phân công giáo viên."}
              </div>
            )}
          </div>
        )}
        {editing && (editing.student_count ?? 0) > 0 && (
          <div className="text-xs rounded-control px-3 py-2" style={{ background: "#F6EED9", color: "#8A5E12" }}>
            {lang === "en"
              ? `Class currently has ${editing.student_count} students — cannot delete until all are transferred.`
              : `Lớp đang có ${editing.student_count} bé — không xóa được cho đến khi chuyển hết các bé sang lớp khác.`}
          </div>
        )}
      </Drawer>

      <ConfirmDialog
        open={!!confirmDel}
        title={lang === "en" ? "Delete class?" : "Xóa lớp?"}
        message={
          (confirmDel?.student_count ?? 0) > 0
            ? (lang === "en"
                ? `Class "${formatClassName(confirmDel?.name, lang)}" still has ${confirmDel?.student_count} students so it CANNOT be deleted. Please transfer them first.`
                : `Lớp "${confirmDel?.name}" còn ${confirmDel?.student_count} học sinh nên KHÔNG xóa được. Vui lòng chuyển các bé sang lớp khác trước.`)
            : (lang === "en"
                ? `Are you sure you want to delete "${formatClassName(confirmDel?.name, lang)}"? This cannot be undone.`
                : `Bạn có chắc muốn xóa lớp "${confirmDel?.name}"? Thao tác này không thể hoàn tác.`)
        }
        confirmLabel={lang === "en" ? "Delete" : "Xóa"}
        onConfirm={() => confirmDel && handleDelete(confirmDel)}
        onCancel={() => setConfirmDel(null)}
      />

      <ConfirmDialog
        open={confirmBulkDel}
        title={lang === "en" ? `Delete ${selectedIds.length} selected classes?` : `Xóa ${selectedIds.length} lớp đã chọn?`}
        message={lang === "en"
          ? "Only empty classes will be deleted. Classes with students will be kept and reported."
          : "Chỉ những lớp đã hết học sinh mới bị xóa. Các lớp còn bé sẽ được giữ lại và báo rõ."}
        confirmLabel={bulkDeleting ? (lang === "en" ? "Deleting..." : "Đang xóa...") : (lang === "en" ? `Delete ${selectedIds.length} classes` : `Xóa ${selectedIds.length} lớp`)}
        onConfirm={handleBulkDelete}
        onCancel={() => !bulkDeleting && setConfirmBulkDel(false)}
      />

      {toast && <Toast message={toast.msg} tone={toast.tone} onClose={() => setToast(null)} />}
    </SchoolAdminLayout>
  );
}
