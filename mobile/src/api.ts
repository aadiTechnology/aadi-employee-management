import * as SecureStore from "expo-secure-store";
import { API_BASE } from "./config";

const KEY = "employees.token";
let token: string | null = null;
let onExpired: (() => void) | null = null;

export class ApiError extends Error {
  constructor(message: string, public status: number) { super(message); }
}

export async function loadToken(): Promise<string | null> {
  token = await SecureStore.getItemAsync(KEY);
  return token;
}
export async function saveToken(t: string) { token = t; await SecureStore.setItemAsync(KEY, t); }
export async function clearToken() { token = null; await SecureStore.deleteItemAsync(KEY); }
export const authHeader = () => ({ Authorization: `Bearer ${token}` });
export function whenExpired(fn: () => void) { onExpired = fn; }

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE}/api${path}`, {
      method, headers: { ...(token ? authHeader() : {}), ...(body === undefined ? {} : { "Content-Type": "application/json" }) }, body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError("Cannot reach the server. Check your internet connection.", 0);
  }
  if (res.status === 401) { await clearToken(); onExpired?.(); throw new ApiError("Your session has ended. Sign in again.", 401); }
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try { const d = await res.json(); if (typeof d.detail === "string") msg = d.detail; } catch { /* keep the generic message */ }
    throw new ApiError(msg, res.status);
  }
  return res.status === 204 ? (undefined as T) : ((await res.json()) as T);
}

export async function exchangeCode(code: string, verifier: string): Promise<string> {
  const res = await fetch(`${API_BASE}/auth/mobile/exchange`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ code, verifier }) });
  if (!res.ok) {
    let msg = "Sign-in failed. Try again.";
    try { const d = await res.json(); if (typeof d.detail === "string") msg = d.detail; } catch { /* generic */ }
    throw new ApiError(msg, res.status);
  }
  return (await res.json()).token as string;
}

export interface Me { user_id: string; member_id: string; name: string; email: string; caps: string[] }
export interface DayRecord { status: string; check_in: string | null; check_out: string | null }
export interface Today { date: string; kind: string; holiday_name: string | null; record: DayRecord | null }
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
  checkOut: () => call<DayRecord>("POST", "/attendance/check-out"),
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
