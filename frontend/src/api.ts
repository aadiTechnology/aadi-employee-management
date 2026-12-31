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
export interface DayRecord { status: string; check_in: string | null; check_out: string | null; source: string; note: string; marked_by: string; checkout_note: string }
export interface Break { id: string; start: string | null; end: string | null; note: string; open: boolean }
export interface Today {
  date: string; kind: string; holiday_name: string | null; record: DayRecord | null; check_in_at: string | null; check_out_at: string | null; now: string;
  breaks: Break[]; open_break: boolean; required_minutes: number; target_minutes: number; work_start: string; work_end: string; worked_minutes: number | null;
}
export interface LeaveInfo { fraction: number; paid: boolean; type: string }
export interface Day {
  date: string; weekday: string; kind: string; holiday_name: string | null; employed: boolean; record: DayRecord | null; leave: LeaveInfo | null;
  worked_minutes: number | null; break_minutes: number; breaks: Break[];
  can_correct?: boolean; correction?: { id: string; status: string; decision_note: string } | null;
}
export interface CorrBreak { start: string; end: string | null; note: string }
export interface CorrBlock { exists: boolean; check_in: string | null; check_out: string | null; breaks: CorrBreak[]; break_minutes: number; worked_minutes: number | null }
export interface Correction {
  id: string; date: string; member: { id: string; name: string; email: string }; status: string; reason: string; system: CorrBlock; edited: CorrBlock; system_status: string;
  difference_minutes: number | null; decided_by: string; decided_at: string | null; decision_note: string; created_at: string; can_approve: boolean; can_withdraw: boolean;
}
export interface MonthView { month: string; today: string; member: { id: string; name: string; email: string }; days: Day[] }
export interface SummaryRow {
  member_id: string; name: string; email: string; employee_code: string; working_days: number; present: number; half_day: number; absent: number; leave_paid: number; leave_unpaid: number; unmarked: number; payable_days: number;
}
export interface WeekView { week_start: string; week_end: string; can_go_next: boolean; today: string; member: { id: string; name: string; email: string }; days: Day[] }
export interface HoursPeriod {
  start: string; end: string; target_minutes: number; target_to_date_minutes: number; actual_minutes: number; balance_minutes: number;
  working_days: number; holiday_days: number; leave_days: number; weekly_off_days: number; missing_checkout_days: number;
}
export interface HoursDashboard {
  as_of: string; today: string; member: { id: string; name: string };
  hours: { required_minutes: number; target_minutes: number; lunch_minutes: number; work_start: string; work_end: string };
  week: HoursPeriod; month: HoursPeriod;
}
export interface WorkWeek {
  weekly_off: number[]; weekly_off_names: string[]; timezone: string; work_start: string; work_end: string; lunch_minutes: number;
  required_minutes: number; target_minutes: number; can_edit: boolean;
}
export const signedMinutesText = (m: number) => `${m < 0 ? "-" : m > 0 ? "+" : ""}${minutesText(Math.abs(m))}`;
export const minutesText = (m: number | null | undefined) => (m == null ? "" : `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, "0")} min`);

export interface LeaveType { id: string; name: string; paid: boolean; yearly_days: number | null; active: boolean; accrual: string; calendar_days: boolean; max_events: number; event_months: number }
export interface Balance { leave_type_id: string; name: string; paid: boolean; yearly_days: number | null; used: number; pending: number; available: number | null; accrual: string; earned: number | null; events_left: number | null }
export interface LeaveRequest {
  id: string; member: { id: string; name: string; email: string }; leave_type: { id: string; name: string; paid: boolean }; start_date: string; end_date: string;
  half_day: boolean; days: number; reason: string; status: string; decided_by: string; decided_at: string | null; decision_note: string; created_at: string;
  can_approve: boolean; can_cancel: boolean;
}
export interface Notice { id: string; kind: string; message: string; ref_id: string; read: boolean; created_at: string }

export interface SalaryEntry { effective_from: string; monthly_base: number; note: string; set_by: string }
export interface SalaryPerson { member_id: string; name: string; email: string; current: SalaryEntry | null }
export interface PayLine {
  member_id: string; name: string; employee_code: string; designation: string; monthly_base: number; employed_working_days: number; present: number; half_day: number;
  absent: number; unmarked: number; leave_paid: number; leave_unpaid: number; unpaid_days: number; payable_days: number; earned: number; loss_of_pay: number; net_pay: number;
}
export interface PayRun {
  month: string; status: string; month_working_days: number; company_name: string; calculated_at: string | null; finalised_at: string | null; finalised_by: string;
  lines: PayLine[]; total_net_pay?: number; people_with_unmarked_days?: number; missing_salary?: string[];
}
export interface RunHead { month: string; status: string }
export interface MyPayslip { month: string; net_pay: number; payable_days: number }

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

export interface ImportReport {
  ok: boolean; dry_run: boolean; imported: boolean; total: number; valid: number; with_errors: number; new_departments: string[];
  errors: { row: number; email: string; problems: string[] }[];
  preview: { row: number; email: string; name: string; role: string; department: string; joining_date: string }[];
  created?: number; identity_notified?: number; identity_issues?: { row: number; email: string; message: string }[];
}

async function upload<T>(path: string, file: File): Promise<T> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(`/api${path}`, { method: "POST", credentials: "same-origin", body: form });
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try { const d = await res.json(); if (typeof d.detail === "string") msg = d.detail; } catch { /* keep the generic message */ }
    throw new ApiError(msg, res.status);
  }
  return (await res.json()) as T;
}

export interface UiConfigResponse { config: import("@aadi/theme-engine").UiConfig; schema_version: number; can_edit: boolean }

export const api = {
  uiConfig: () => call<UiConfigResponse>("GET", "/ui-config"),
  saveUiConfig: (config: unknown) => call<UiConfigResponse>("PUT", "/ui-config", { config }),
  resetUiConfig: () => call<void>("DELETE", "/ui-config"),
  me: () => call<Me>("GET", "/me"),
  employee: (id: string) => call<Employee>("GET", `/employees/${id}`),
  employees: (q = "") => call<{ employees: Employee[] }>("GET", `/employees${q ? `?q=${encodeURIComponent(q)}` : ""}`).then((r) => r.employees),
  addEmployee: (b: Record<string, unknown>) => call<Employee>("POST", "/employees", b),
  importEmployees: (file: File, dryRun: boolean) => upload<ImportReport>(`/employees/import${dryRun ? "?dry_run=true" : ""}`, file),
  updateEmployee: (id: string, b: Record<string, unknown>) => call<Employee>("PATCH", `/employees/${id}`, b),
  designations: () => call<{ designations: Designation[] }>("GET", "/designations").then((r) => r.designations),
  addDesignation: (name: string) => call<Designation>("POST", "/designations", { name }),
  updateDesignation: (id: string, b: Record<string, unknown>) => call<Designation>("PATCH", `/designations/${id}`, b),
  holidays: (year: number) => call<{ year: number; holidays: Holiday[] }>("GET", `/holidays?year=${year}`).then((r) => r.holidays),
  addHoliday: (date: string, name: string) => call<Holiday>("POST", "/holidays", { date, name }),
  updateHoliday: (id: string, b: Record<string, unknown>) => call<Holiday>("PATCH", `/holidays/${id}`, b),
  deleteHoliday: (id: string) => call<void>("DELETE", `/holidays/${id}`),
  workWeek: () => call<WorkWeek>("GET", "/attendance/settings"),
  setWorkWeek: (b: { weekly_off: number[]; timezone: string; work_start: string; work_end: string; lunch_minutes: number }) => call<WorkWeek>("PUT", "/attendance/settings", b),
  today: () => call<Today>("GET", "/attendance/today"),
  checkIn: () => call<DayRecord>("POST", "/attendance/check-in"),
  checkOut: (note = "") => call<DayRecord>("POST", "/attendance/check-out", { note }),
  startBreak: (note = "") => call<Break>("POST", "/attendance/breaks/start", { note }),
  endBreak: () => call<Break>("POST", "/attendance/breaks/end"),
  addBreak: (b: { start: string; end: string; note: string }) => call<Break>("POST", "/attendance/breaks", b),
  deleteBreak: (id: string) => call<void>("DELETE", `/attendance/breaks/${id}`),
  hoursDashboard: (date = "") => call<HoursDashboard>("GET", `/dashboard/hours${date ? `?date=${date}` : ""}`),
  attendanceWeek: (date: string, memberId = "") => call<WeekView>("GET", `/attendance/week?date=${date}${memberId ? `&member_id=${memberId}` : ""}`),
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
  corrections: (q = "") => call<{ corrections: Correction[] }>("GET", `/attendance/corrections${q}`).then((r) => r.corrections),
  askCorrection: (b: Record<string, unknown>) => call<Correction>("POST", "/attendance/corrections", b),
  approveCorrection: (id: string, note = "") => call<Correction>("POST", `/attendance/corrections/${id}/approve`, { note }),
  rejectCorrection: (id: string, note: string) => call<Correction>("POST", `/attendance/corrections/${id}/reject`, { note }),
  withdrawCorrection: (id: string) => call<Correction>("POST", `/attendance/corrections/${id}/withdraw`),
  notices: () => call<{ unread: number; items: Notice[] }>("GET", "/notifications"),
  readNotice: (id: string) => call<void>("POST", `/notifications/${id}/read`),
  readAllNotices: () => call<void>("POST", "/notifications/read-all"),
  salaries: () => call<{ people: SalaryPerson[] }>("GET", "/payroll/salaries").then((r) => r.people),
  setSalary: (memberId: string, b: Record<string, unknown>) => call<SalaryEntry>("PUT", `/payroll/salary/${memberId}`, b),
  payrollSettings: () => call<{ company_name: string }>("GET", "/payroll/settings"),
  setPayrollSettings: (company_name: string) => call<{ company_name: string }>("PUT", "/payroll/settings", { company_name }),
  payrollRuns: () => call<{ runs: RunHead[] }>("GET", "/payroll/runs").then((r) => r.runs),
  calculateRun: (month: string) => call<PayRun>("POST", "/payroll/runs", { month }),
  getRun: (month: string) => call<PayRun>("GET", `/payroll/runs/${month}`),
  finalizeRun: (month: string, confirm_unmarked: boolean) => call<PayRun>("POST", `/payroll/runs/${month}/finalize`, { confirm_unmarked }),
  reopenRun: (month: string) => call<PayRun>("POST", `/payroll/runs/${month}/reopen`),
  myPayslips: () => call<{ payslips: MyPayslip[] }>("GET", "/payroll/my-payslips").then((r) => r.payslips),
  departments: () => call<Department[]>("GET", "/org/departments"),
};
