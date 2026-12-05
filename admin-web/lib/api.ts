/**
 * lib/api.ts
 * ===========
 * Wrapper cho fetch() với auto-attach JWT token + error handling.
 *
 * Hỗ trợ 2 loại tài khoản:
 *   - adminApp    : AdminUser (web admin / dev team) — quản lý bug reports.
 *   - schoolAdmin : users.role='admin' (admin trường) — quản lý GV/HS/PH/Lịch.
 *
 * Mỗi loại có token + user info lưu ở localStorage key riêng để tránh đụng nhau.
 */

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000";

/**
 * FastAPI trả `detail` dạng string, hoặc array `[{ msg, loc, ... }]` khi 422,
 * hoặc object `{ message }`. Chuẩn hoá về string để không render object vào JSX.
 */
function toMessage(detail: unknown, fallback: string): string {
  if (typeof detail === "string" && detail.trim()) return detail;
  if (Array.isArray(detail)) {
    const msgs = detail
      .map((d) => {
        if (typeof d === "string") return d;
        if (d && typeof d === "object" && "msg" in d) {
          const msg = (d as Record<string, unknown>).msg;
          if (typeof msg === "string") return msg;
        }
        return null;
      })
      .filter((m): m is string => !!m);
    if (msgs.length) return msgs.join("; ");
  }
  if (detail && typeof detail === "object" && "message" in detail) {
    const message = (detail as Record<string, unknown>).message;
    if (typeof message === "string") return message;
  }
  return fallback;
}

const TECHNICAL_ERROR_PATTERNS = [
  /^failed to fetch$/i,
  /^load failed$/i,
  /^network\s?error/i,
  /^fetch failed$/i,
  /typeerror|syntaxerror|referenceerror|aborterror/i,
];

export function getErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof ApiError && err.detail) return err.detail;
  if (err && typeof err === "object") {
    const rec = err as Record<string, unknown>;
    if (typeof rec.detail === "string" && rec.detail.trim()) return rec.detail;
    if (typeof rec.message === "string" && rec.message.trim()) {
      const msg = rec.message.trim();
      if (!TECHNICAL_ERROR_PATTERNS.some((pattern) => pattern.test(msg))) {
        return msg;
      }
    }
  }
  return fallback;
}

export function getErrorStatus(err: unknown): number | undefined {
  if (err instanceof ApiError) return err.status;
  if (err && typeof err === "object" && "status" in err) {
    const st = (err as Record<string, unknown>).status;
    if (typeof st === "number") return st;
  }
  return undefined;
}

export class ApiError extends Error {
  status: number;
  detail: string;
  constructor(status: number, detail: string) {
    super(detail);
    this.status = status;
    this.detail = detail;
  }
}

// ═══════════════════════════════════════════════════════════════════════════
//  KEY NAMESPACES
// ═══════════════════════════════════════════════════════════════════════════

const NS = {
  schoolAdmin: {
    token: "school_admin_token",
    refresh: "school_admin_refresh",
    sessionId: "school_admin_session_id",
    info: "school_admin_info",
  },
  adminApp: {
    token: "admin_token",
    info: "admin_info",
  },
};

export type AccountKind = "schoolAdmin" | "adminApp";

function currentKind(): AccountKind {
  if (typeof window === "undefined") return "adminApp";
  // Ưu tiên schoolAdmin nếu có token (admin trường đăng nhập gần nhất)
  if (window.localStorage.getItem(NS.schoolAdmin.token)) return "schoolAdmin";
  return "adminApp";
}

function keysFor(kind: AccountKind) {
  return kind === "schoolAdmin" ? NS.schoolAdmin : NS.adminApp;
}

/**
 * device_id ổn định cho RIÊNG từng trình duyệt (web).
 *
 * Backend giữ 1 phiên cho mỗi device_id. Nếu mọi trình duyệt dùng chung một
 * device_id cố định thì đăng nhập ở Chrome sẽ giết phiên của Edge/Firefox ->
 * 401 liên tục và bị đăng xuất oan. Vì vậy ta sinh 1 mã ngẫu nhiên duy nhất
 * cho từng trình duyệt rồi lưu trong localStorage.
 */
const DEVICE_ID_KEY = "school_admin_device_id";

export function getSchoolAdminDeviceId(): string {
  if (typeof window === "undefined") return "school_admin_web";
  let id = window.localStorage.getItem(DEVICE_ID_KEY);
  if (!id) {
    const rand =
      typeof crypto !== "undefined" && "randomUUID" in crypto
        ? crypto.randomUUID()
        : Math.random().toString(36).slice(2) + Date.now().toString(36);
    id = `web_${rand}`;
    window.localStorage.setItem(DEVICE_ID_KEY, id);
  }
  return id;
}

// ═══════════════════════════════════════════════════════════════════════════
//  TOKEN & INFO GETTERS / SETTERS
// ═══════════════════════════════════════════════════════════════════════════

export function getToken(kind?: AccountKind): string | null {
  if (typeof window === "undefined") return null;
  const k = kind ?? currentKind();
  return window.localStorage.getItem(keysFor(k).token);
}

export function setToken(token: string, kind: AccountKind) {
  window.localStorage.setItem(keysFor(kind).token, token);
}

export function getRefreshToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(NS.schoolAdmin.refresh);
}

export function setRefreshToken(token: string) {
  window.localStorage.setItem(NS.schoolAdmin.refresh, token);
}

function decodeJwtPayload(token: string): Record<string, unknown> | null {
  try {
    const parts = token.split(".");
    if (parts.length < 2) return null;
    const base64 = parts[1].replace(/-/g, "+").replace(/_/g, "/");
    const padded = base64.padEnd(Math.ceil(base64.length / 4) * 4, "=");
    return JSON.parse(atob(padded)) as Record<string, unknown>;
  } catch {
    return null;
  }
}

export function getSessionId(): string | null {
  if (typeof window === "undefined") return null;
  const stored = window.localStorage.getItem(NS.schoolAdmin.sessionId);
  if (stored) return stored;
  // Fallback: giải mã từ JWT access token nếu session_id chưa lưu riêng
  const token = getToken("schoolAdmin");
  if (token) {
    const payload = decodeJwtPayload(token);
    if (payload && typeof payload.session_id === "string") {
      return payload.session_id;
    }
  }
  return null;
}

export function setSessionId(sid: string) {
  if (typeof window !== "undefined") {
    window.localStorage.setItem(NS.schoolAdmin.sessionId, sid);
  }
}

export function clearAllTokens() {
  window.localStorage.removeItem(NS.schoolAdmin.token);
  window.localStorage.removeItem(NS.schoolAdmin.refresh);
  window.localStorage.removeItem(NS.schoolAdmin.sessionId);
  window.localStorage.removeItem(NS.schoolAdmin.info);
  window.localStorage.removeItem(NS.adminApp.token);
  window.localStorage.removeItem(NS.adminApp.info);
}

export function clearToken(kind?: AccountKind) {
  const k = kind ?? currentKind();
  const ks = keysFor(k);
  window.localStorage.removeItem(ks.token);
  window.localStorage.removeItem(ks.info);
  if (k === "schoolAdmin") {
    window.localStorage.removeItem(NS.schoolAdmin.refresh);
    window.localStorage.removeItem(NS.schoolAdmin.sessionId);
  }
}

export async function logoutAccount(kind?: AccountKind): Promise<void> {
  const k = kind ?? currentKind();
  const token = getToken(k);
  clearToken(k);
  if (k === "schoolAdmin" && token) {
    try {
      await fetch(`${API_BASE}/api/auth/logout`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
        },
      });
    } catch {
      // Bỏ qua lỗi mạng khi đăng xuất để người dùng vẫn thoát được phiên local
    }
  }
}

// ── User info objects ────────────────────────────────────────────────────

export interface SchoolAdminInfo {
  user_id: string;
  username: string;
  full_name: string;
  role: "admin";
  school_id?: string | null;
  school_name?: string | null;
}

export interface AdminAppInfo {
  admin_user_id: string;
  email: string;
  full_name: string;
  is_super_admin: boolean;
}

export function getStoredSchoolAdmin(): SchoolAdminInfo | null {
  if (typeof window === "undefined") return null;
  const raw = window.localStorage.getItem(NS.schoolAdmin.info);
  if (!raw) return null;
  try {
    return JSON.parse(raw);
  } catch {
    return null;
  }
}

export function setStoredSchoolAdmin(info: SchoolAdminInfo) {
  window.localStorage.setItem(NS.schoolAdmin.info, JSON.stringify(info));
}

export function getStoredAdmin(): AdminAppInfo | null {
  if (typeof window === "undefined") return null;
  const raw = window.localStorage.getItem(NS.adminApp.info);
  if (!raw) return null;
  try {
    return JSON.parse(raw);
  } catch {
    return null;
  }
}

export function setStoredAdmin(admin: AdminAppInfo) {
  window.localStorage.setItem(NS.adminApp.info, JSON.stringify(admin));
}

// ═══════════════════════════════════════════════════════════════════════════
//  FETCH WRAPPER
// ═══════════════════════════════════════════════════════════════════════════

interface RequestOpts {
  method?: "GET" | "POST" | "PATCH" | "DELETE" | "PUT";
  body?: unknown;
  query?: Record<string, string | number | undefined | null | boolean>;
  auth?: boolean;
  isFormData?: boolean;
  account?: AccountKind;
}

export function isTokenExpiringSoon(token: string, thresholdSeconds = 120): boolean {
  const payload = decodeJwtPayload(token);
  if (!payload || typeof payload.exp !== "number") return false;
  const nowSec = Math.floor(Date.now() / 1000);
  return payload.exp - nowSec <= thresholdSeconds;
}

const DEFAULT_TIMEOUT_MS = 30_000;
const REFRESH_TIMEOUT_MS = 15_000;
const BLOB_TIMEOUT_MS = 60_000;

async function fetchWithTimeout(
  url: string,
  init: RequestInit,
  timeoutMs = DEFAULT_TIMEOUT_MS,
): Promise<Response> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await fetch(url, { ...init, signal: controller.signal });
  } catch (err: unknown) {
    if (err instanceof DOMException && err.name === "AbortError") {
      throw new ApiError(408, "Kết nối máy chủ bị quá thời gian. Vui lòng thử lại.");
    }
    throw err;
  } finally {
    clearTimeout(timer);
  }
}

let isRefreshingPromise: Promise<string | null> | null = null;

async function performTokenRefresh(): Promise<string | null> {
  const sid = getSessionId();
  const rf = getRefreshToken();
  if (!sid || !rf) return null;

  try {
    const res = await fetchWithTimeout(
      `${API_BASE}/api/auth/refresh`,
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          session_id: sid,
          refresh_token: rf,
        }),
      },
      REFRESH_TIMEOUT_MS,
    );

    if (!res.ok) {
      return null;
    }

    const data = await res.json();
    if (data.access_token) {
      setToken(data.access_token, "schoolAdmin");
      if (data.refresh_token) {
        setRefreshToken(data.refresh_token);
      }
      if (data.session_id) {
        setSessionId(data.session_id);
      }
      if (typeof window !== "undefined") {
        window.dispatchEvent(new CustomEvent("kinderlog_token_refreshed", { detail: data }));
      }
      return data.access_token;
    }
    return null;
  } catch {
    return null;
  }
}

export async function refreshAccessToken(): Promise<string | null> {
  if (isRefreshingPromise) {
    return isRefreshingPromise;
  }
  isRefreshingPromise = performTokenRefresh().finally(() => {
    isRefreshingPromise = null;
  });
  return isRefreshingPromise;
}

/**
 * Tải file từ API (blob) — có hỗ trợ tự động làm mới token khi gặp 401.
 * Dùng cho các endpoint trả về file nhị phân (export Excel, tải mẫu...).
 */
export async function apiFetchBlob(
  path: string,
  opts: { method?: string; query?: Record<string, string | number | undefined | null> } = {},
  isRetry = false,
): Promise<{ blob: Blob; headers: Headers }> {
  let url = `${API_BASE}${path}`;
  if (opts.query && Object.keys(opts.query).length > 0) {
    const params = new URLSearchParams();
    Object.entries(opts.query).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== "") {
        params.append(k, String(v));
      }
    });
    const qs = params.toString();
    if (qs) url += `?${qs}`;
  }

  const headers: Record<string, string> = {};
  let token = getToken("schoolAdmin");
  if (token && isTokenExpiringSoon(token, 120)) {
    const refreshed = await refreshAccessToken();
    if (refreshed) {
      token = refreshed;
    }
  }
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const res = await fetchWithTimeout(
    url,
    { method: opts.method || "GET", headers },
    BLOB_TIMEOUT_MS,
  );

  if (res.status === 401 && !isRetry) {
    const newToken = await refreshAccessToken();
    if (newToken) {
      return apiFetchBlob(path, opts, true);
    }
  }

  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const errJson = await res.json();
      detail = toMessage(errJson.detail, detail);
    } catch {
      /* ignore */
    }
    throw new ApiError(res.status, detail);
  }

  return { blob: await res.blob(), headers: res.headers };
}

export async function apiFetch<T = unknown>(
  path: string,
  opts: RequestOpts = {},
  isRetry = false,
): Promise<T> {
  const {
    method = "GET",
    body,
    query,
    auth = true,
    isFormData = false,
    account,
  } = opts;

  // URL
  let url = `${API_BASE}${path}`;
  if (query && Object.keys(query).length > 0) {
    const params = new URLSearchParams();
    Object.entries(query).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== "") {
        params.append(k, String(v));
      }
    });
    const qs = params.toString();
    if (qs) url += `?${qs}`;
  }

  // Headers
  const headers: Record<string, string> = {};
  if (!isFormData && body) {
    headers["Content-Type"] = "application/json";
  }
  const k = account ?? currentKind();
  if (auth) {
    let token = getToken(k);
    if (k === "schoolAdmin" && token && isTokenExpiringSoon(token, 120)) {
      const refreshedToken = await refreshAccessToken();
      if (refreshedToken) {
        token = refreshedToken;
      }
    }
    if (token) {
      headers["Authorization"] = `Bearer ${token}`;
    }
  }

  // Body
  let payload: BodyInit | undefined;
  if (body) {
    payload = isFormData ? (body as FormData) : JSON.stringify(body);
  }

  const res = await fetchWithTimeout(url, {
    method,
    headers,
    body: payload,
  });

  if (!res.ok) {
    // Tự động làm mới token nếu 401 khi gọi API có auth của schoolAdmin
    if (
      res.status === 401 &&
      auth &&
      k === "schoolAdmin" &&
      !isRetry &&
      !path.includes("/login") &&
      !path.includes("/refresh")
    ) {
      const newToken = await refreshAccessToken();
      if (newToken) {
        // Thử lại request gốc với token mới vừa được cấp
        return apiFetch<T>(path, opts, true);
      }
    }

    let detail = `HTTP ${res.status}`;
    try {
      const errJson = await res.json();
      detail = toMessage(errJson.detail, detail);
    } catch {
      try {
        detail = await res.text();
      } catch {
        /* ignore */
      }
    }
    if (res.status === 401) {
      // KHÔNG xóa token ở đây — component tự quyết định (giữ cho login flow hiển thị lỗi)
    }
    throw new ApiError(res.status, detail);
  }

  if (res.status === 204) return null as T;
  return res.json();
}

// ═══════════════════════════════════════════════════════════════════════════
//  AUTH-SPECIFIC HELPERS
// ═══════════════════════════════════════════════════════════════════════════

export async function schoolAdminLoginRequest(payload: {
  username: string;
  password: string;
}) {
  return apiFetch<{
    access_token: string;
    refresh_token: string;
    session_id: string;
    token_type: string;
    role: string;
    user_id: string;
    username: string;
    full_name: string;
    school_id?: string | null;
    school_name?: string | null;
  }>("/api/school-admin/login", {
    method: "POST",
    body: {
      ...payload,
      // device_id riêng theo trình duyệt — tránh đăng nhập 1 nơi giết phiên nơi khác.
      device_id: getSchoolAdminDeviceId(),
      device_name:
        typeof navigator !== "undefined" ? navigator.userAgent.slice(0, 80) : "KinderLog Admin Web",
    },
    auth: false,
  });
}

export async function adminAppLoginRequest(payload: {
  email: string;
  password: string;
}) {
  return apiFetch<{
    access_token: string;
    admin: AdminAppInfo;
  }>("/api/admin-auth/login", {
    method: "POST",
    body: payload,
    auth: false,
  });
}

// ═══════════════════════════════════════════════════════════════════════════
//  SYSTEM HEALTH (Admin tổng — VPS, RunPod, AI & External Services)
// ═══════════════════════════════════════════════════════════════════════════

export interface ServiceHealthItem {
  key: string;
  name: string;
  group: "vps" | "ai_workers" | "external" | string;
  status: "healthy" | "degraded" | "error" | string;
  latency_ms?: number | null;
  detail: string;
  meta?: Record<string, string | number | boolean | null>;
}

export interface SystemHealthResponse {
  overall_status: "healthy" | "degraded" | "error" | string;
  database_status: string;
  redis_status: string;
  api_status: string;
  server_time: string;
  components: ServiceHealthItem[];
}

export async function fetchSystemHealthOverview(): Promise<SystemHealthResponse> {
  return apiFetch<SystemHealthResponse>(
    "/api/admin/dashboard/system-health-overview",
    { account: "adminApp" }
  );
}