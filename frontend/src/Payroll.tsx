import { useCallback, useEffect, useState } from "react";
import { api, ApiError, MyPayslip, Me, PayRun, SalaryPerson } from "./api";

const money = (x: number) => x.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const pdfUrl = (month: string, memberId: string) => `/api/payroll/runs/${month}/payslips/${memberId}.pdf`;

function Err({ message }: { message: string }) {
  return message ? <div className="err" role="alert">{message}</div> : null;
}

function MyPayslips({ me }: { me: Me }) {
  const [rows, setRows] = useState<MyPayslip[]>([]);
  useEffect(() => { api.myPayslips().then(setRows).catch(() => undefined); }, []);
  return (
    <div className="card" id="my-payslips">
      <h3>My payslips</h3>
      <table>
        <thead><tr><th>Month</th><th>Payable days</th><th>Net pay (INR)</th><th /></tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.month}><td>{r.month}</td><td>{r.payable_days}</td><td>{money(r.net_pay)}</td>
              <td><a href={pdfUrl(r.month, me.member_id)} target="_blank" rel="noreferrer">Payslip PDF</a></td></tr>
          ))}
          {rows.length === 0 && <tr><td colSpan={4} className="muted">No payslips yet.</td></tr>}
        </tbody>
      </table>
    </div>
  );
}

function CompanyName() {
  const [name, setName] = useState("");
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  useEffect(() => { api.payrollSettings().then((s) => setName(s.company_name)).catch(() => undefined); }, []);
  return (
    <div className="card">
      <h3>Company name on payslips</h3>
      <div className="row">
        <label>Name<input value={name} onChange={(e) => { setName(e.target.value); setMsg(""); }} /></label>
        <button className="primary" onClick={async () => { setErr(""); try { await api.setPayrollSettings(name); setMsg("Saved."); } catch (e) { setErr((e as ApiError).message); } }}>Save</button>
      </div>
      {msg && <p className="muted" role="status">{msg}</p>}<Err message={err} />
    </div>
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
    <div className="card" id="salaries">
      <h3>Monthly base salaries</h3>
      <div className="row">
        <label>Person<select value={who} onChange={(e) => setWho(e.target.value)}><option value="">Choose</option>{people.map((p) => <option key={p.member_id} value={p.member_id}>{p.name}</option>)}</select></label>
        <label>Monthly base (INR)<input type="number" min="0" step="0.01" value={amount} onChange={(e) => setAmount(e.target.value)} /></label>
        <label>From<input type="date" value={from} onChange={(e) => setFrom(e.target.value)} /></label>
        <label>Note<input value={note} onChange={(e) => setNote(e.target.value)} /></label>
        <button className="primary" disabled={!who || !Number(amount) || !from} onClick={save}>Save salary</button>
      </div>
      <Err message={err} />
      <table style={{ marginTop: 12 }}>
        <thead><tr><th>Person</th><th>Monthly base (INR)</th><th>Since</th></tr></thead>
        <tbody>
          {people.map((p) => (
            <tr key={p.member_id} className="pick" onClick={() => setWho(p.member_id)}>
              <td>{p.name}</td><td>{p.current ? money(p.current.monthly_base) : <span className="muted">Not set</span>}</td><td>{p.current?.effective_from ?? ""}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Runs() {
  const lastMonth = (() => { const d = new Date(); d.setDate(1); d.setMonth(d.getMonth() - 1); return d.toISOString().slice(0, 7); })();
  const [month, setMonth] = useState(lastMonth);
  const [run, setRun] = useState<PayRun | null>(null);
  const [existing, setExisting] = useState<string[]>([]);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const refreshList = useCallback(() => api.payrollRuns().then((r) => setExisting(r.map((x) => `${x.month} (${x.status})`))).catch(() => undefined), []);
  useEffect(() => { refreshList(); }, [refreshList]);
  useEffect(() => { setRun(null); api.getRun(month).then(setRun).catch(() => undefined); }, [month]);
  const act = async (fn: () => Promise<PayRun>) => {
    setErr(""); setBusy(true);
    try { setRun(await fn()); await refreshList(); } catch (e) { setErr((e as ApiError).message); } finally { setBusy(false); }
  };
  const finalize = async () => {
    setErr(""); setBusy(true);
    try { setRun(await api.finalizeRun(month, false)); await refreshList(); }
    catch (e) {
      const msg = (e as ApiError).message;
      if ((e as ApiError).status === 409 && msg.includes("no attendance or leave") && window.confirm(`${msg}\n\nFinalise anyway?`)) {
        try { setRun(await api.finalizeRun(month, true)); await refreshList(); } catch (e2) { setErr((e2 as ApiError).message); }
      } else setErr(msg);
    } finally { setBusy(false); }
  };
  return (
    <div className="card" id="runs">
      <h3>Monthly payroll</h3>
      <div className="row">
        <label>Month<input type="month" value={month} onChange={(e) => e.target.value && setMonth(e.target.value)} /></label>
        <button className="primary" disabled={busy || run?.status === "final"} onClick={() => act(() => api.calculateRun(month))}>{run ? "Recalculate" : "Calculate"}</button>
        {run?.status === "draft" && <button className="primary" disabled={busy} onClick={finalize}>Finalise month</button>}
        {run?.status === "final" && <button className="link" disabled={busy} onClick={() => { if (window.confirm("Reopen this month? Payslips stay hidden from people until it is finalised again.")) act(() => api.reopenRun(month)); }}>Reopen</button>}
        {existing.length > 0 && <span className="muted">Runs: {existing.join(", ")}</span>}
      </div>
      <Err message={err} />
      {run && (
        <>
          <p><span className={`chip ${run.status === "final" ? "approved" : "in_review"}`}>{run.status}</span> {run.month_working_days} working days in the month.
            {run.status === "final" && run.finalised_at ? ` Finalised ${new Date(run.finalised_at).toLocaleDateString()} by ${run.finalised_by}.` : ""}</p>
          {run.missing_salary && run.missing_salary.length > 0 && <p className="err">No salary set, so not in this run: {run.missing_salary.join(", ")}.</p>}
          {(run.people_with_unmarked_days ?? 0) > 0 && <p className="err">{run.people_with_unmarked_days} person(s) have days with no attendance or leave. Those days are unpaid.</p>}
          <table id="run-lines">
            <thead><tr><th>ID</th><th>Name</th><th>Base</th><th>Working days</th><th>Unpaid days</th><th>Not marked</th><th>Net pay (INR)</th><th /></tr></thead>
            <tbody>
              {run.lines.map((l) => (
                <tr key={l.member_id}>
                  <td>{l.employee_code}</td><td>{l.name}</td><td>{money(l.monthly_base)}</td><td>{l.employed_working_days}</td><td>{l.unpaid_days}</td><td>{l.unmarked}</td>
                  <td><b>{money(l.net_pay)}</b></td><td><a href={pdfUrl(run.month, l.member_id)} target="_blank" rel="noreferrer">Payslip PDF</a></td>
                </tr>
              ))}
              {run.lines.length === 0 && <tr><td colSpan={8} className="muted">Nobody to pay: set salaries first.</td></tr>}
            </tbody>
            {run.total_net_pay !== undefined && run.lines.length > 0 && <tfoot><tr><td colSpan={6}><b>Total</b></td><td><b>{money(run.total_net_pay)}</b></td><td /></tr></tfoot>}
          </table>
        </>
      )}
    </div>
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
