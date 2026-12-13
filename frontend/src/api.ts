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
export interface Day { date: string; weekday: string; kind: string; holiday_name: string | null; employed: boolean; record: DayRecord | null }
export interface MonthView { month: string; today: string; member: { id: string; name: string; email: string }; days: Day[] }
export interface SummaryRow {
  member_id: string; name: string; email: string; employee_code: string; working_days: number; present: number; half_day: number; absent: number; unmarked: number; payable_days: number;
}
export interface WorkWeek { weekly_off: number[]; weekly_off_names: string[]; timezone: string }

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
  departments: () => call<Department[]>("GET", "/org/departments"),
};
