import { API_BASE } from "./config";
import { ApiError } from "./errors";
import { authHeader, ensureFresh, refresh } from "./session";

export { ApiError, authHeader };

async function call<T>(method: string, path: string, body?: unknown, retried = false): Promise<T> {
  await ensureFresh();
  let res: Response;
  try {
    res = await fetch(`${API_BASE}/api${path}`, {
      method, headers: { ...authHeader(), ...(body === undefined ? {} : { "Content-Type": "application/json" }) }, body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError("Cannot reach the server. Check your internet connection.", 0);
  }
  if (res.status === 401) {
    if (!retried && (await refresh())) return call<T>(method, path, body, true);
    throw new ApiError("Your session has ended. Sign in again.", 401);
  }
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try { const d = await res.json(); if (typeof d.detail === "string") msg = d.detail; } catch { /* keep the generic message */ }
    throw new ApiError(msg, res.status);
  }
  return res.status === 204 ? (undefined as T) : ((await res.json()) as T);
}

export interface Me { user_id: string; member_id: string; name: string; email: string; caps: string[] }
export interface DayRecord { status: string; check_in: string | null; check_out: string | null }
export interface Brk { id: string; start: string | null; end: string | null; note: string; open: boolean }
export interface Today {
  date: string; kind: string; holiday_name: string | null; record: (DayRecord & { checkout_note?: string }) | null; now: string; check_in_at: string | null; check_out_at: string | null;
  breaks: Brk[]; open_break: boolean; required_minutes: number; work_start: string; work_end: string; worked_minutes: number | null;
}
export interface WeekDay { date: string; weekday: string; kind: string; holiday_name: string | null; record: DayRecord | null; worked_minutes: number | null; break_minutes: number; leave: { type: string; fraction: number } | null; employed: boolean }
export interface Week { week_start: string; week_end: string; today: string; days: WeekDay[] }
export interface CorrBlock { exists: boolean; check_in: string | null; check_out: string | null; break_minutes: number; worked_minutes: number | null }
export interface Correction { id: string; date: string; member: { id: string; name: string }; status: string; reason: string; system: CorrBlock; edited: CorrBlock; can_approve: boolean }
export interface Holiday { id: string; date: string; name: string; weekday: string }
export interface LeaveType { id: string; name: string; paid: boolean }
export interface Balance { leave_type_id: string; name: string; paid: boolean; yearly_days: number | null; used: number; pending: number; available: number | null }
export interface LeaveRequest {
  id: string; member: { id: string; name: string }; leave_type: { name: string }; start_date: string; end_date: string; half_day: boolean; days: number; reason: string; status: string;
  decision_note: string; can_approve: boolean; can_cancel: boolean;
}
export interface Notice { id: string; kind: string; message: string; read: boolean; created_at: string }
export interface MyPayslip { month: string; net_pay: number; payable_days: number }

export const api = {
  uiConfig: () => call<{ config: import("@aadi/theme-engine").UiConfig }>("GET", "/ui-config"),
  me: () => call<Me>("GET", "/me"),
  today: () => call<Today>("GET", "/attendance/today"),
  checkIn: () => call<DayRecord>("POST", "/attendance/check-in"),
  checkOut: (note = "") => call<DayRecord>("POST", "/attendance/check-out", { note }),
  startBreak: () => call<unknown>("POST", "/attendance/breaks/start", { note: "" }),
  endBreak: () => call<unknown>("POST", "/attendance/breaks/end"),
  week: () => call<Week>("GET", "/attendance/week"),
  corrections: () => call<{ corrections: Correction[] }>("GET", "/attendance/corrections?to_approve=true&status=pending").then((r) => r.corrections),
  approveCorrection: (id: string) => call<unknown>("POST", `/attendance/corrections/${id}/approve`, { note: "" }),
  rejectCorrection: (id: string, note: string) => call<unknown>("POST", `/attendance/corrections/${id}/reject`, { note }),
  holidays: (year: number) => call<{ holidays: Holiday[] }>("GET", `/holidays?year=${year}`).then((r) => r.holidays),
  leaveTypes: () => call<{ types: LeaveType[] }>("GET", "/leave/types").then((r) => r.types),
  balance: (year: number) => call<{ balances: Balance[] }>("GET", `/leave/balance?year=${year}`).then((r) => r.balances),
  myLeave: (memberId: string) => call<{ requests: LeaveRequest[] }>("GET", `/leave/requests?member_id=${memberId}`).then((r) => r.requests),
  teamLeave: () => call<{ requests: LeaveRequest[] }>("GET", "/leave/requests?to_approve=true&status=pending").then((r) => r.requests),
  askLeave: (b: Record<string, unknown>) => call<LeaveRequest>("POST", "/leave/requests", b),
  approve: (id: string) => call<LeaveRequest>("POST", `/leave/requests/${id}/approve`, { note: "" }),
  reject: (id: string, note: string) => call<LeaveRequest>("POST", `/leave/requests/${id}/reject`, { note }),
  cancel: (id: string) => call<LeaveRequest>("POST", `/leave/requests/${id}/cancel`),
  notices: () => call<{ unread: number; items: Notice[] }>("GET", "/notifications"),
  readAll: () => call<void>("POST", "/notifications/read-all"),
  payslips: () => call<{ payslips: MyPayslip[] }>("GET", "/payroll/my-payslips").then((r) => r.payslips),
  registerDevice: (tokenValue: string, platform: string) => call<void>("POST", "/devices", { token: tokenValue, platform }),
  unregisterDevice: (tokenValue: string) => call<void>("DELETE", `/devices?token=${encodeURIComponent(tokenValue)}`),
};
