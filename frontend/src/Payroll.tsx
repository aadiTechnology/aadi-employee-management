import { useCallback, useEffect, useState } from "react";
import { Alert, Button, ButtonRow, Caption, ConfirmDialog, DataTable, FormGrid, Section, Select, StatusChip, TextField } from "@aadi/web-ui";
import { api, ApiError, MyPayslip, Me, PayRun, SalaryPerson } from "./api";

const money = (x: number) => x.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const pdfUrl = (month: string, memberId: string) => `/api/payroll/runs/${month}/payslips/${memberId}.pdf`;
const Err = ({ message }: { message: string }) => (message ? <Alert severity="error">{message}</Alert> : null);
const PdfLink = ({ href }: { href: string }) => <Button variant="text" href={href} target="_blank" rel="noreferrer">Payslip PDF</Button>;

function MyPayslips({ me }: { me: Me }) {
  const [rows, setRows] = useState<MyPayslip[]>([]);
  useEffect(() => { api.myPayslips().then(setRows).catch(() => undefined); }, []);
  return (
    <Section title="My payslips" id="my-payslips">
      <DataTable label="My payslips" rows={rows} getRowId={(r) => r.month} emptyMessage="No payslips yet." pageSize={50}
        columns={[
          { key: "month", header: "Month" }, { key: "payable_days", header: "Payable days" }, { key: "net", header: "Net pay (INR)", render: (r) => money(r.net_pay) },
          { key: "pdf", header: "", render: (r) => <PdfLink href={pdfUrl(r.month, me.member_id)} /> },
        ]} />
    </Section>
  );
}

function CompanyName() {
  const [name, setName] = useState("");
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  useEffect(() => { api.payrollSettings().then((s) => setName(s.company_name)).catch(() => undefined); }, []);
  return (
    <Section title="Company name on payslips">
      <FormGrid><TextField label="Name" value={name} onChange={(v) => { setName(v); setMsg(""); }} /></FormGrid>
      <Button onClick={async () => { setErr(""); try { await api.setPayrollSettings(name); setMsg("Saved."); } catch (e) { setErr((e as ApiError).message); } }}>Save</Button>
      {msg && <Alert severity="success">{msg}</Alert>}<Err message={err} />
    </Section>
  );
}

function Salaries() {
  const [people, setPeople] = useState<SalaryPerson[]>([]);
  const [who, setWho] = useState("");
  const [amount, setAmount] = useState("");
  const [from, setFrom] = useState(new Date().toISOString().slice(0, 10));
  const [note, setNote] = useState("");
  const [err, setErr] = useState("");
  const load = useCallback(() => api.salaries().then(setPeople).catch((e) => setErr((e as ApiError).message)), []);
  useEffect(() => { load(); }, [load]);
  const save = async () => {
    setErr("");
    try { await api.setSalary(who, { effective_from: from, monthly_base: amount, note }); setAmount(""); setNote(""); await load(); } catch (e) { setErr((e as ApiError).message); }
  };
  return (
    <Section title="Monthly base salaries" id="salaries">
      <FormGrid>
        <Select label="Person" value={who} emptyLabel="Choose" onChange={setWho} options={people.map((p) => ({ value: p.member_id, label: p.name }))} />
        <TextField label="Monthly base (INR)" type="number" min={0} step={0.01} value={amount} onChange={setAmount} />
        <TextField label="From" type="date" value={from} onChange={setFrom} />
        <TextField label="Note" value={note} onChange={setNote} />
      </FormGrid>
      <Button disabled={!who || !Number(amount) || !from} onClick={save}>Save salary</Button>
      <Err message={err} />
      <DataTable label="Salaries" rows={people} getRowId={(p) => p.member_id} onRowClick={(p) => setWho(p.member_id)} pageSize={50}
        columns={[
          { key: "name", header: "Person" }, { key: "base", header: "Monthly base (INR)", render: (p) => (p.current ? money(p.current.monthly_base) : <Caption>Not set</Caption>) },
          { key: "since", header: "Since", render: (p) => p.current?.effective_from ?? "" },
        ]} />
    </Section>
  );
}

function Runs() {
  const lastMonth = (() => { const d = new Date(); d.setDate(1); d.setMonth(d.getMonth() - 1); return d.toISOString().slice(0, 7); })();
  const [month, setMonth] = useState(lastMonth);
  const [run, setRun] = useState<PayRun | null>(null);
  const [existing, setExisting] = useState<string[]>([]);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [asking, setAsking] = useState<"reopen" | "anyway" | null>(null);
  const [anywayMessage, setAnywayMessage] = useState("");
  const refreshList = useCallback(() => api.payrollRuns().then((r) => setExisting(r.map((x) => `${x.month} (${x.status})`))).catch(() => undefined), []);
  useEffect(() => { refreshList(); }, [refreshList]);
  useEffect(() => { setRun(null); api.getRun(month).then(setRun).catch(() => undefined); }, [month]);
  const act = async (fn: () => Promise<PayRun>) => {
    setErr(""); setBusy(true);
    try { setRun(await fn()); await refreshList(); } catch (e) { setErr((e as ApiError).message); } finally { setBusy(false); }
  };
  const finalize = async (force: boolean) => {
    setErr(""); setBusy(true);
    try { setRun(await api.finalizeRun(month, force)); await refreshList(); }
    catch (e) {
      const msg = (e as ApiError).message;
      if (!force && (e as ApiError).status === 409 && msg.includes("no attendance or leave")) { setAnywayMessage(msg); setAsking("anyway"); } else setErr(msg);
    } finally { setBusy(false); }
  };
  return (
    <Section title="Monthly payroll" id="runs">
      <FormGrid min={200}><TextField label="Month" type="month" value={month} onChange={(v) => v && setMonth(v)} /></FormGrid>
      <ButtonRow>
        <Button loading={busy} disabled={run?.status === "final"} onClick={() => act(() => api.calculateRun(month))}>{run ? "Recalculate" : "Calculate"}</Button>
        {run?.status === "draft" && <Button loading={busy} onClick={() => finalize(false)}>Finalise month</Button>}
        {run?.status === "final" && <Button variant="secondary" disabled={busy} onClick={() => setAsking("reopen")}>Reopen</Button>}
      </ButtonRow>
      {existing.length > 0 && <p><Caption>Runs: {existing.join(", ")}</Caption></p>}
      <Err message={err} />
      {run && (
        <>
          <p><StatusChip label={run.status} tone={run.status === "final" ? "success" : "warning"} /> {run.month_working_days} working days in the month.
            {run.status === "final" && run.finalised_at ? ` Finalised ${new Date(run.finalised_at).toLocaleDateString()} by ${run.finalised_by}.` : ""}</p>
          {run.missing_salary && run.missing_salary.length > 0 && <Alert severity="warning">No salary set, so not in this run: {run.missing_salary.join(", ")}.</Alert>}
          {(run.people_with_unmarked_days ?? 0) > 0 && <Alert severity="warning">{run.people_with_unmarked_days} person(s) have days with no attendance or leave. Those days are unpaid.</Alert>}
          <DataTable label="Payroll lines" rows={run.lines} getRowId={(l) => l.member_id} emptyMessage="Nobody to pay: set salaries first." pageSize={100}
            footer={run.total_net_pay !== undefined && run.lines.length > 0 ? { name: "Total", net: <b>{money(run.total_net_pay)}</b> } : undefined}
            columns={[
              { key: "employee_code", header: "ID" }, { key: "name", header: "Name" }, { key: "base", header: "Base", render: (l) => money(l.monthly_base) },
              { key: "days", header: "Working days", render: (l) => l.employed_working_days }, { key: "unpaid", header: "Unpaid days", render: (l) => l.unpaid_days }, { key: "unmarked", header: "Not marked" },
              { key: "net", header: "Net pay (INR)", render: (l) => <b>{money(l.net_pay)}</b> }, { key: "pdf", header: "", render: (l) => <PdfLink href={pdfUrl(run.month, l.member_id)} /> },
            ]} />
        </>
      )}
      <ConfirmDialog open={asking === "reopen"} title="Reopen this month?" message="Payslips stay hidden from people until it is finalised again." confirmLabel="Reopen"
        onCancel={() => setAsking(null)} onConfirm={() => { setAsking(null); act(() => api.reopenRun(month)); }} />
      <ConfirmDialog open={asking === "anyway"} danger title="Finalise anyway?" message={anywayMessage} confirmLabel="Finalise anyway"
        onCancel={() => setAsking(null)} onConfirm={() => { setAsking(null); finalize(true); }} />
    </Section>
  );
}

export default function PayrollPage({ me }: { me: Me }) {
  const manage = me.caps.includes("payroll.manage");
  return (
    <>
      {manage && <Runs />}
      {manage && <Salaries />}
      {manage && <CompanyName />}
      {me.caps.some((c) => c.startsWith("payroll.view")) && <MyPayslips me={me} />}
    </>
  );
}
