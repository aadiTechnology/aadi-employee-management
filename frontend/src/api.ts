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
  departments: () => call<Department[]>("GET", "/org/departments"),
};
