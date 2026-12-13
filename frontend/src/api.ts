export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) { super(message); this.status = status; }
}

export interface Me { user_id: string; member_id: string; tenant_id: string; email: string; name: string; caps: string[]; hub_url: string }
export interface Employee {
  id: string; email: string; name: string; title: string; status: string; role: string | null; role_name: string | null;
  department_id: string | null; department: string | null; manager_id: string | null; manager: string | null;
  employee_code: string; joining_date: string | null; employment_type: string; designation_id: string | null; designation: string | null;
  work_location: string; exit_date: string | null; integration?: { ok: boolean; message?: string };
}
export interface Designation { id: string; name: string; active: boolean }
export interface Department { id: string; name: string }

export const EMPLOYMENT_TYPES: { value: string; label: string }[] = [
  { value: "full_time", label: "Full time" }, { value: "part_time", label: "Part time" }, { value: "contract", label: "Contract" }, { value: "intern", label: "Intern" },
];

export interface Holiday { id: string; date: string; name: string; weekday: string }
export interface DayRecord { status: string; check_in: string | null; check_out: string | null; source: string; note: string; marked_by: string }
export interface Today { date: string; kind: string; holiday_name: string | null; record: DayRecord | null }
export interface LeaveInfo { fraction: number; paid: boolean; type: string }
export interface Day { date: string; weekday: string; kind: string; holiday_name: string | null; employed: boolean; record: DayRecord | null; leave: LeaveInfo | null }
export interface MonthView { month: string; today: string; member: { id: string; name: string; email: string }; days: Day[] }
export interface SummaryRow {
  member_id: string; name: string; email: string; employee_code: string; working_days: number; present: number; half_day: number; absent: number; leave_paid: number; leave_unpaid: number; unmarked: number; payable_days: number;
}
export interface WorkWeek { weekly_off: number[]; weekly_off_names: string[]; timezone: string }

export interface LeaveType { id: string; name: string; paid: boolean; yearly_days: number | null; active: boolean }
export interface Balance { leave_type_id: string; name: string; paid: boolean; yearly_days: number | null; used: number; pending: number; available: number | null }
export interface LeaveRequest {
  id: string; member: { id: string; name: string; email: string }; leave_type: { id: string; name: string; paid: boolean }; start_date: string; end_date: string;
  half_day: boolean; days: number; reason: string; status: string; decided_by: string; decided_at: string | null; decision_note: string; created_at: string;
  can_approve: boolean; can_cancel: boolean;
}
export interface Notice { id: string; kind: string; message: string; ref_id: string; read: boolean; created_at: string }

export const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
export const STATUS_LABELS: Record<string, string> = { present: "Present", half_day: "Half day", absent: "Absent" };

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(`/api${path}`, {
    method, credentials: "same-origin",
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try { const d = await res.json(); if (typeof d.detail === "string") msg = d.detail; } catch { /* keep the generic message */ }
    throw new ApiError(msg, res.status);
  }
  return res.status === 204 ? (undefined as T) : ((await res.json()) as T);
}

export const api = {
  me: () => call<Me>("GET", "/me"),
  employees: (q = "") => call<{ employees: Employee[] }>("GET", `/employees${q ? `?q=${encodeURIComponent(q)}` : ""}`).then((r) => r.employees),
  addEmployee: (b: Record<string, unknown>) => call<Employee>("POST", "/employees", b),
  updateEmployee: (id: string, b: Record<string, unknown>) => call<Employee>("PATCH", `/employees/${id}`, b),
  designations: () => call<{ designations: Designation[] }>("GET", "/designations").then((r) => r.designations),
  addDesignation: (name: string) => call<Designation>("POST", "/designations", { name }),
  updateDesignation: (id: string, b: Record<string, unknown>) => call<Designation>("PATCH", `/designations/${id}`, b),
  holidays: (year: number) => call<{ year: number; holidays: Holiday[] }>("GET", `/holidays?year=${year}`).then((r) => r.holidays),
  addHoliday: (date: string, name: string) => call<Holiday>("POST", "/holidays", { date, name }),
  updateHoliday: (id: string, b: Record<string, unknown>) => call<Holiday>("PATCH", `/holidays/${id}`, b),
  deleteHoliday: (id: string) => call<void>("DELETE", `/holidays/${id}`),
  workWeek: () => call<WorkWeek>("GET", "/attendance/settings"),
  setWorkWeek: (weekly_off: number[], timezone: string) => call<WorkWeek>("PUT", "/attendance/settings", { weekly_off, timezone }),
  today: () => call<Today>("GET", "/attendance/today"),
  checkIn: () => call<DayRecord>("POST", "/attendance/check-in"),
  checkOut: () => call<DayRecord>("POST", "/attendance/check-out"),
  attendanceMonth: (month: string, memberId: string) => call<MonthView>("GET", `/attendance?month=${month}&member_id=${memberId}`),
  attendanceSummary: (month: string) => call<{ month: string; holidays_on_working_days: number; rows: SummaryRow[] }>("GET", `/attendance/summary?month=${month}`),
  markAttendance: (memberId: string, date: string, b: Record<string, unknown>) => call<DayRecord>("PUT", `/attendance/${memberId}/${date}`, b),
  clearAttendance: (memberId: string, date: string) => call<void>("DELETE", `/attendance/${memberId}/${date}`),
  leaveTypes: (all = false) => call<{ types: LeaveType[] }>("GET", `/leave/types${all ? "?all=true" : ""}`).then((r) => r.types),
  addLeaveType: (b: Record<string, unknown>) => call<LeaveType>("POST", "/leave/types", b),
  updateLeaveType: (id: string, b: Record<string, unknown>) => call<LeaveType>("PATCH", `/leave/types/${id}`, b),
  leaveBalance: (year: number) => call<{ year: number; balances: Balance[] }>("GET", `/leave/balance?year=${year}`).then((r) => r.balances),
  leaveRequests: (q = "") => call<{ requests: LeaveRequest[] }>("GET", `/leave/requests${q}`).then((r) => r.requests),
  askLeave: (b: Record<string, unknown>) => call<LeaveRequest>("POST", "/leave/requests", b),
  approveLeave: (id: string, note = "") => call<LeaveRequest>("POST", `/leave/requests/${id}/approve`, { note }),
  rejectLeave: (id: string, note: string) => call<LeaveRequest>("POST", `/leave/requests/${id}/reject`, { note }),
  cancelLeave: (id: string) => call<LeaveRequest>("POST", `/leave/requests/${id}/cancel`),
  notices: () => call<{ unread: number; items: Notice[] }>("GET", "/notifications"),
  readNotice: (id: string) => call<void>("POST", `/notifications/${id}/read`),
  readAllNotices: () => call<void>("POST", "/notifications/read-all"),
  departments: () => call<Department[]>("GET", "/org/departments"),
};
