import { useCallback, useEffect, useState } from "react";
import { resolve, type UiConfig } from "@aadi/theme-engine";
import { AadiProvider, Alert, AppShell, Button, DataTable, FormGrid, PageHeader, Section, Select, StatusChip, TextField } from "@aadi/web-ui";
import { api, ApiError, Designation, Department, EMPLOYMENT_TYPES, Employee, Me } from "./api";
import OrgAdmin from "./aadi-org/OrgAdmin";
import AttendancePage from "./Attendance";
import HolidaysPage from "./Holidays";
import LeavePage from "./Leave";
import PayrollPage from "./Payroll";
import Notices from "./Notices";
import ProfilePage from "./Profile";
import DashboardPage from "./Dashboard";
import AppearancePage from "./Appearance";

import EmployeeUpload from "./EmployeeUpload";

/** Salary and payslips are not shown anywhere for now (menu and profile link). The pages and the server stay as they are, so turning this on brings them back. */
const SHOW_SALARY = false;

type Page = "appearance" | "dashboard" | "employees" | "attendance" | "leave" | "payroll" | "holidays" | "designations" | "people" | "profile";

function Errors({ message }: { message: string }) {
  return message ? <Alert severity="error">{message}</Alert> : null;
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
  const typeOptions = EMPLOYMENT_TYPES.map((t) => ({ value: t.value, label: t.label }));
  const grid = { display: "grid", gap: 16, gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", marginTop: 16 } as const;
  return (
    <Section title={employee ? `Edit ${employee.name || employee.email}` : "Add an employee"}>
      <div style={grid}>
        <TextField label="Email" type="email" value={f.email} disabled={!!employee} onChange={(v) => set("email", v)} />
        <TextField label="Name" value={f.name} onChange={(v) => set("name", v)} />
        <TextField label="Employee ID" value={f.employee_code} placeholder="Automatic" onChange={(v) => set("employee_code", v)} />
        <TextField label="Joining date *" type="date" value={f.joining_date} onChange={(v) => set("joining_date", v)} />
        <Select label="Type" value={f.employment_type} options={typeOptions} onChange={(v) => set("employment_type", v)} />
        <Select label="Designation" value={f.designation_id} emptyLabel="None" options={designations.filter((d) => d.active || d.id === f.designation_id).map((d) => ({ value: d.id, label: d.name }))} onChange={(v) => set("designation_id", v)} />
        <Select label="Department" value={f.department_id} emptyLabel="None" options={departments.map((d) => ({ value: d.id, label: d.name }))} onChange={(v) => set("department_id", v)} />
        <TextField label="Work location" value={f.work_location} onChange={(v) => set("work_location", v)} />
      </div>
      <Errors message={err} />
      <div style={{ display: "flex", gap: 12, marginTop: 16, flexWrap: "wrap" }}>
        <Button loading={busy} disabled={!employee && (!f.joining_date || !f.email.includes("@"))} onClick={save}>{employee ? "Save" : "Add employee"}</Button>
        <Button variant="text" onClick={onCancel}>Cancel</Button>
      </div>
    </Section>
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
  const [uploading, setUploading] = useState(false);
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
      <PageHeader title="Employees" subtitle="Everyone in the company" actions={canManage ? <div style={{ display: "flex", gap: 8 }}><Button variant="secondary" onClick={() => { setNote(""); setEditing(null); setUploading(true); }}>Upload from Excel</Button><Button onClick={() => { setNote(""); setUploading(false); setEditing("new"); }}>Add employee</Button></div> : undefined} />
      <div style={{ margin: "8px 0 16px", maxWidth: 480 }}>
        <TextField label="Search" value={q} placeholder="Name, email or employee ID" onChange={setQ} />
      </div>
      <Errors message={err} />
      {note && <Alert severity="success">{note}</Alert>}
      {uploading && canManage && <EmployeeUpload onCancel={() => setUploading(false)} onDone={(m) => { setNote(m); load(q); }} />}
      {editing && canManage && (
        <EmployeeForm designations={designations} departments={departments} employee={editing === "new" ? undefined : editing}
          onCancel={() => setEditing(null)}
          onSaved={(e) => { setEditing(null); setNote(e.integration?.message ?? "Saved."); load(q); }} />
      )}
      <DataTable label="Employees" rows={rows} getRowId={(r) => r.id} emptyMessage="No employees to show."
        columns={[
          { key: "code", header: "ID", render: (r) => r.employee_code },
          { key: "name", header: "Name", render: (r) => <>{r.name || r.email}<br /><small>{r.email}</small></> },
          { key: "designation", header: "Designation", render: (r) => r.designation ?? "" },
          { key: "department", header: "Department", render: (r) => r.department ?? "" },
          { key: "manager", header: "Manager", render: (r) => r.manager ?? "" },
          { key: "type", header: "Type", render: (r) => EMPLOYMENT_TYPES.find((t) => t.value === r.employment_type)?.label ?? "" },
          { key: "joined", header: "Joined", render: (r) => r.joining_date ?? "" },
          { key: "status", header: "Status", render: (r) => r.status },
          ...(canManage ? [{ key: "edit", header: "", render: (r: Employee) => <Button variant="text" onClick={() => { setNote(""); setEditing(r); }}>Edit</Button> }] : []),
        ]} />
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
    <Section title="Designations">
      {canManage && (
        <>
          <FormGrid><TextField label="New designation" value={name} placeholder="Software Engineer" onChange={setName} /></FormGrid>
          <Button disabled={!name.trim()} onClick={() => run(async () => { await api.addDesignation(name); setName(""); })}>Add</Button>
        </>
      )}
      <Errors message={err} />
      <DataTable label="Designations" rows={rows} getRowId={(d) => d.id} emptyMessage="No designations yet." pageSize={50}
        columns={[
          { key: "name", header: "Designation", render: (d) => <>{d.name} {!d.active && <StatusChip label="inactive" />}</> },
          ...(canManage ? [{ key: "act", header: "", render: (d: Designation) => <Button variant="text" onClick={() => run(() => api.updateDesignation(d.id, { active: !d.active }))}>{d.active ? "Deactivate" : "Activate"}</Button> }] : []),
        ]} />
    </Section>
  );
}

function SignedOut({ reason, signedIn }: { reason: string; signedIn: boolean }) {
  return (
    <main style={{ maxWidth: 480, margin: "10vh auto", padding: 16 }}>
      <h1 style={{ fontSize: 24 }}>Aadi Employee Management</h1>
      <p>{reason}</p>
      <a id="signin" href="/auth/login" style={{ textDecoration: "none" }}><Button>Sign in with Aadi</Button></a>
      {signedIn && <p><a href="/auth/logout">Sign out and use another account</a></p>}
    </main>
  );
}

export default function App() {
  const [me, setMe] = useState<Me | null>(null);
  const [reason, setReason] = useState("");
  const [signedIn, setSignedIn] = useState(false); // signed in at Aadi but refused here: there must still be a way out
  const [page, setPage] = useState<Page | null>(null);
  const [employee, setEmployee] = useState<Employee | null>(null);
  const [profileFailed, setProfileFailed] = useState(false);
  const [tenantUi, setTenantUi] = useState<UiConfig>({});
  const [canStyle, setCanStyle] = useState(false);
  useEffect(() => {
    api.me().then(setMe).catch((e) => {
      setSignedIn((e as ApiError).status === 403);
      setReason((e as ApiError).status === 401 ? "Sign in to continue." : (e as ApiError).message);
    });
  }, []);
  useEffect(() => {
    if (me) api.employee(me.member_id).then(setEmployee).catch(() => setProfileFailed(true));
  }, [me]);
  useEffect(() => {
    if (me) api.uiConfig().then((r) => { setTenantUi(r.config); setCanStyle(r.can_edit); }).catch(() => undefined); // the platform look is the safe fallback
  }, [me]);
  const { config } = resolve({ tenant: tenantUi });
  if (!me) return <AadiProvider config={config}>{reason ? <SignedOut reason={reason} signedIn={signedIn} /> : <main style={{ padding: 24 }}><p>Loading...</p></main>}</AadiProvider>;
  if (!employee && !profileFailed) return <AadiProvider config={config}><main style={{ padding: 24 }}><p>Loading...</p></main></AadiProvider>;
  // The Employee role sees a short menu: Employees, Payroll and Designations are for HR, payroll and administrators (the server still decides what anyone may do).
  const plainEmployee = employee?.role === "employee";
  const hasAttendance = me.caps.some((c) => c.startsWith("attendance.view"));
  const hasDashboard = hasAttendance && me.caps.includes("dashboard.view");  // an administrator can take the Dashboard menu away from a role
  const current: Page = page ?? (hasDashboard ? "dashboard" : hasAttendance ? "attendance" : "employees");
  const firstName = (me.name || me.email).split(/[\s@]/)[0];
  const pages: { id: Page; label: string; show: boolean }[] = [
    { id: "dashboard", label: "Dashboard", show: hasDashboard },
    { id: "employees", label: "Employees", show: !plainEmployee && me.caps.some((c) => c.startsWith("employees.view")) },
    { id: "attendance", label: "Attendance", show: me.caps.some((c) => c.startsWith("attendance.view")) },
    { id: "leave", label: "Leave", show: me.caps.some((c) => c.startsWith("leave.view") || c === "leave.request") },
    { id: "payroll", label: "Payroll", show: SHOW_SALARY && !plainEmployee && me.caps.some((c) => c.startsWith("payroll.")) },
    { id: "holidays", label: "Holidays", show: me.caps.includes("holidays.view") },
    { id: "designations", label: "Designations", show: !plainEmployee },
    { id: "people", label: "People and roles", show: me.caps.includes("org.users.view") },
    { id: "appearance", label: "Appearance", show: me.caps.includes("settings.manage") },
  ];
  const visible = pages.filter((p) => p.show);
  return (
    <AadiProvider config={config}>
      <AppShell nav={visible.map((p) => ({ key: p.id, label: p.label }))} current={current} onNavigate={(k) => setPage(k as Page)} userLabel={me.name || me.email}
        variant="light" logoUrl="/aadi-technology-logo.png" showBrandName={!!tenantUi.branding?.name} greetingName={firstName}
        profile={{ name: me.name || me.email, role: employee?.role_name ?? undefined, email: me.email, items: [
          { key: "profile", label: "My profile", onSelect: () => setPage("profile") },
          { key: "logout", label: "Logout", href: "/auth/logout" },
        ] }}
        headerActions={<Notices onOpen={() => me.caps.some((c) => c.startsWith("leave.view")) && setPage("leave")} />}>
        <div id="main">
          {current === "profile" && <ProfilePage me={me} employee={employee} failed={profileFailed} onPayslips={SHOW_SALARY && me.caps.some((c) => c.startsWith("payroll.view")) ? () => setPage("payroll") : undefined} />}
          {current === "dashboard" && <DashboardPage />}
          {current === "employees" && <EmployeesPage me={me} />}
          {current === "attendance" && <AttendancePage me={me} />}
          {current === "leave" && <LeavePage me={me} />}
          {current === "payroll" && <PayrollPage me={me} />}
          {current === "holidays" && <HolidaysPage me={me} />}
          {current === "designations" && <DesignationsPage me={me} />}
          {/* People and roles comes from the shared organization kit (aadi-org-kit), which has its own markup and styles. */}
          {current === "people" && <div className="legacy"><OrgAdmin base="/api" title="People and roles" /></div>}
          {current === "appearance" && canStyle && <AppearancePage current={tenantUi} onSaved={setTenantUi} />}
        </div>
      </AppShell>
    </AadiProvider>
  );
}
