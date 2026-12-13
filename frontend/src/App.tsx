import { useCallback, useEffect, useState } from "react";
import { api, ApiError, Designation, Department, EMPLOYMENT_TYPES, Employee, Me } from "./api";
import OrgAdmin from "./aadi-org/OrgAdmin";
import AttendancePage from "./Attendance";
import HolidaysPage from "./Holidays";
import LeavePage from "./Leave";
import PayrollPage from "./Payroll";
import Notices from "./Notices";

type Page = "employees" | "attendance" | "leave" | "payroll" | "holidays" | "designations" | "people";

function Errors({ message }: { message: string }) {
  return message ? <div className="err" role="alert">{message}</div> : null;
}

function EmployeeForm({ designations, departments, onSaved, onCancel, employee }: {
  designations: Designation[]; departments: Department[]; onSaved: (e: Employee) => void; onCancel: () => void; employee?: Employee;
}) {
  const [f, setF] = useState({
    email: employee?.email ?? "", name: employee?.name ?? "", employee_code: employee?.employee_code ?? "", joining_date: employee?.joining_date ?? "",
    employment_type: employee?.employment_type ?? "full_time", designation_id: employee?.designation_id ?? "", department_id: employee?.department_id ?? "",
    work_location: employee?.work_location ?? "",
  });
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k: string, v: string) => setF((p) => ({ ...p, [k]: v }));
  const save = async () => {
    setErr(""); setBusy(true);
    try {
      const body: Record<string, unknown> = {
        name: f.name, employee_code: f.employee_code, joining_date: f.joining_date || null, employment_type: f.employment_type,
        designation_id: f.designation_id || null, department_id: f.department_id || null, work_location: f.work_location,
      };
      if (employee) {
        
        onSaved(await api.updateEmployee(employee.id, body));
      } else {
        onSaved(await api.addEmployee({ ...body, email: f.email }));
      }
    } catch (e) { setErr((e as ApiError).message); } finally { setBusy(false); }
  };
  return (
    <div className="card">
      <h3>{employee ? `Edit ${employee.name || employee.email}` : "Add an employee"}</h3>
      <div className="row">
        <label>Email<input type="email" value={f.email} disabled={!!employee} onChange={(e) => set("email", e.target.value)} /></label>
        <label>Name<input value={f.name} onChange={(e) => set("name", e.target.value)} /></label>
        <label>Employee ID<input value={f.employee_code} onChange={(e) => set("employee_code", e.target.value)} placeholder="Automatic" /></label>
        <label>Joining date<input type="date" value={f.joining_date} onChange={(e) => set("joining_date", e.target.value)} /></label>
      </div>
      <div className="row" style={{ marginTop: 12 }}>
        <label>Type<select value={f.employment_type} onChange={(e) => set("employment_type", e.target.value)}>{EMPLOYMENT_TYPES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}</select></label>
        <label>Designation<select value={f.designation_id} onChange={(e) => set("designation_id", e.target.value)}><option value="">None</option>{designations.filter((d) => d.active || d.id === f.designation_id).map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select></label>
        <label>Department<select value={f.department_id} onChange={(e) => set("department_id", e.target.value)}><option value="">None</option>{departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select></label>
        <label>Work location<input value={f.work_location} onChange={(e) => set("work_location", e.target.value)} /></label>
      </div>
      <Errors message={err} />
      <div className="row" style={{ marginTop: 12 }}>
        <button className="primary" disabled={busy || (!employee && !f.email.includes("@"))} onClick={save}>{employee ? "Save" : "Add employee"}</button>
        <button className="link" onClick={onCancel}>Cancel</button>
      </div>
    </div>
  );
}

function EmployeesPage({ me }: { me: Me }) {
  const [rows, setRows] = useState<Employee[]>([]);
  const [designations, setDesignations] = useState<Designation[]>([]);
  const [departments, setDepartments] = useState<Department[]>([]);
  const [q, setQ] = useState("");
  const [err, setErr] = useState("");
  const [note, setNote] = useState("");
  const [editing, setEditing] = useState<Employee | "new" | null>(null);
  const canManage = me.caps.includes("employees.manage");
  const load = useCallback(async (query: string) => {
    try { setRows(await api.employees(query)); setErr(""); } catch (e) { setErr((e as ApiError).message); }
  }, []);
  useEffect(() => { load(q); }, [q, load]);
  useEffect(() => {
    api.designations().then(setDesignations).catch(() => undefined);
    if (me.caps.includes("org.users.view")) api.departments().then(setDepartments).catch(() => undefined);
  }, [me]);
  return (
    <>
      <div className="card">
        <div className="row">
          <label>Search<input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Name, email or employee ID" /></label>
          <span className="spacer" />
          {canManage && <button className="primary" onClick={() => { setNote(""); setEditing("new"); }}>Add employee</button>}
        </div>
        <Errors message={err} />
        {note && <p className="muted" role="status">{note}</p>}
      </div>
      {editing && canManage && (
        <EmployeeForm designations={designations} departments={departments} employee={editing === "new" ? undefined : editing}
          onCancel={() => setEditing(null)}
          onSaved={(e) => { setEditing(null); setNote(e.integration?.message ?? "Saved."); load(q); }} />
      )}
      <div className="card">
        <table>
          <thead><tr><th>ID</th><th>Name</th><th>Designation</th><th>Department</th><th>Manager</th><th>Type</th><th>Joined</th><th>Status</th>{canManage && <th />}</tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                <td>{r.employee_code}</td>
                <td>{r.name || r.email}<div className="muted">{r.email}</div></td>
                <td>{r.designation ?? ""}</td><td>{r.department ?? ""}</td><td>{r.manager ?? ""}</td>
                <td>{EMPLOYMENT_TYPES.find((t) => t.value === r.employment_type)?.label}</td>
                <td>{r.joining_date ?? ""}</td>
                <td><span className={`chip ${r.status === "active" ? "approved" : r.status === "invited" ? "in_review" : "changes_required"}`}>{r.status}</span></td>
                {canManage && <td><button className="link" onClick={() => { setNote(""); setEditing(r); }}>Edit</button></td>}
              </tr>
            ))}
            {rows.length === 0 && <tr><td colSpan={9} className="muted">No employees to show.</td></tr>}
          </tbody>
        </table>
      </div>
    </>
  );
}

function DesignationsPage({ me }: { me: Me }) {
  const [rows, setRows] = useState<Designation[]>([]);
  const [name, setName] = useState("");
  const [err, setErr] = useState("");
  const canManage = me.caps.includes("designations.manage");
  const load = useCallback(() => api.designations().then(setRows).catch((e) => setErr((e as ApiError).message)), []);
  useEffect(() => { load(); }, [load]);
  const run = async (fn: () => Promise<unknown>) => { setErr(""); try { await fn(); await load(); } catch (e) { setErr((e as ApiError).message); } };
  return (
    <div className="card">
      <h3>Designations</h3>
      {canManage && (
        <div className="row">
          <label>New designation<input value={name} onChange={(e) => setName(e.target.value)} placeholder="Software Engineer" /></label>
          <button className="primary" disabled={!name.trim()} onClick={() => run(async () => { await api.addDesignation(name); setName(""); })}>Add</button>
        </div>
      )}
      <Errors message={err} />
      <ul>
        {rows.map((d) => (
          <li key={d.id}>{d.name} {!d.active && <span className="chip">inactive</span>}{" "}
            {canManage && <button className="link" onClick={() => run(() => api.updateDesignation(d.id, { active: !d.active }))}>{d.active ? "deactivate" : "activate"}</button>}</li>
        ))}
        {rows.length === 0 && <li className="muted">No designations yet.</li>}
      </ul>
    </div>
  );
}

function SignedOut({ reason }: { reason: string }) {
  return (
    <main>
      <div className="card">
        <h2>Aadi Employee Management</h2>
        <p className="muted">{reason}</p>
        <p><a className="btn" id="signin" href="/auth/login">Sign in with Aadi</a></p>
      </div>
    </main>
  );
}

export default function App() {
  const [me, setMe] = useState<Me | null>(null);
  const [reason, setReason] = useState("");
  const [page, setPage] = useState<Page>("employees");
  useEffect(() => {
    api.me().then(setMe).catch((e) => setReason((e as ApiError).status === 401 ? "Sign in to continue." : (e as ApiError).message));
  }, []);
  if (!me) return reason ? <SignedOut reason={reason} /> : <main><p className="muted">Loading...</p></main>;
  const pages: { id: Page; label: string; show: boolean }[] = [
    { id: "employees", label: "Employees", show: me.caps.some((c) => c.startsWith("employees.view")) },
    { id: "attendance", label: "Attendance", show: me.caps.some((c) => c.startsWith("attendance.view")) },
    { id: "leave", label: "Leave", show: me.caps.some((c) => c.startsWith("leave.view") || c === "leave.request") },
    { id: "payroll", label: "Payroll", show: me.caps.some((c) => c.startsWith("payroll.")) },
    { id: "holidays", label: "Holidays", show: me.caps.includes("holidays.view") },
    { id: "designations", label: "Designations", show: true },
    { id: "people", label: "People and roles", show: me.caps.includes("org.users.view") },
  ];
  return (
    <div className="app">
      <nav className="sb" aria-label="Main">
        <div className="brand"><span className="logo">E</span><span><b>Employee Management</b><small>Aadi</small></span></div>
        {pages.filter((p) => p.show).map((p) => (
          <button key={p.id} className={`nav ${page === p.id ? "active" : ""}`} onClick={() => setPage(p.id)}>{p.label}</button>
        ))}
        <div className="sbfoot">Sign-in and companies are managed by Aadi Identity.</div>
      </nav>
      <div className="mainCol">
        <header className="top">
          <span className="spacer" />
          <Notices onOpen={() => me.caps.some((c) => c.startsWith("leave.view")) && setPage("leave")} />
          <span className="who"><b>{me.name || me.email}</b>{me.email}</span>
          {me.hub_url && <a className="btn" href={me.hub_url}>Switch product</a>}
          <a className="btn" href="/auth/logout">Sign out</a>
        </header>
        <main id="main">
          {page === "employees" && <EmployeesPage me={me} />}
          {page === "attendance" && <AttendancePage me={me} />}
          {page === "leave" && <LeavePage me={me} />}
          {page === "payroll" && <PayrollPage me={me} />}
          {page === "holidays" && <HolidaysPage me={me} />}
          {page === "designations" && <DesignationsPage me={me} />}
          {page === "people" && <OrgAdmin base="/api" title="People and roles" />}
        </main>
      </div>
    </div>
  );
}
