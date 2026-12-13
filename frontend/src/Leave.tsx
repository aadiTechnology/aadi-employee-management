import { useCallback, useEffect, useState } from "react";
import { api, ApiError, Balance, LeaveRequest, LeaveType, Me } from "./api";

function Err({ message }: { message: string }) {
  return message ? <div className="err" role="alert">{message}</div> : null;
}

const STATUS_CHIP: Record<string, string> = { approved: "approved", pending: "in_review", rejected: "changes_required", cancelled: "" };

function Chip({ status }: { status: string }) {
  return <span className={`chip ${STATUS_CHIP[status] ?? ""}`}>{status}</span>;
}

function range(r: LeaveRequest) {
  return r.start_date === r.end_date ? r.start_date : `${r.start_date} to ${r.end_date}`;
}

function Balances({ year, refresh }: { year: number; refresh: number }) {
  const [rows, setRows] = useState<Balance[]>([]);
  useEffect(() => { api.leaveBalance(year).then(setRows).catch(() => undefined); }, [year, refresh]);
  return (
    <div className="grid2" id="balances">
      {rows.map((b) => (
        <div className="card" key={b.leave_type_id}>
          <h3>{b.name}</h3>
          {b.paid ? (
            <p><b>{b.available}</b> of {b.yearly_days} days left in {year}<br /><span className="muted">{b.used} taken, {b.pending} waiting for a decision</span></p>
          ) : <p className="muted">Not limited. {b.used} day(s) taken in {year}. Salary is reduced for these days.</p>}
        </div>
      ))}
    </div>
  );
}

function AskForm({ types, onDone }: { types: LeaveType[]; onDone: () => void }) {
  const [f, setF] = useState({ leave_type_id: "", start_date: "", end_date: "", half_day: false, reason: "" });
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k: string, v: string | boolean) => setF((p) => ({ ...p, [k]: v }));
  const typeId = f.leave_type_id || types[0]?.id || "";
  const submit = async () => {
    setErr(""); setBusy(true);
    try {
      await api.askLeave({ ...f, leave_type_id: typeId, end_date: f.half_day ? f.start_date : f.end_date || f.start_date });
      setF({ leave_type_id: "", start_date: "", end_date: "", half_day: false, reason: "" });
      onDone();
    } catch (e) { setErr((e as ApiError).message); } finally { setBusy(false); }
  };
  return (
    <div className="card" id="ask-leave">
      <h3>Ask for leave</h3>
      <div className="row">
        <label>Type<select value={typeId} onChange={(e) => set("leave_type_id", e.target.value)}>{types.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}</select></label>
        <label>From<input type="date" value={f.start_date} onChange={(e) => set("start_date", e.target.value)} /></label>
        <label>To<input type="date" value={f.half_day ? f.start_date : f.end_date} disabled={f.half_day} onChange={(e) => set("end_date", e.target.value)} /></label>
        <label style={{ display: "flex", gap: 6, alignItems: "center" }}><input type="checkbox" style={{ minWidth: 0 }} checked={f.half_day} onChange={(e) => set("half_day", e.target.checked)} /> Half day</label>
        <label>Reason<input value={f.reason} onChange={(e) => set("reason", e.target.value)} /></label>
        <button className="primary" disabled={busy || !f.start_date || !typeId} onClick={submit}>Send request</button>
      </div>
      <Err message={err} />
    </div>
  );
}

function Decisions({ rows, onDone }: { rows: LeaveRequest[]; onDone: () => void }) {
  const [err, setErr] = useState("");
  const run = async (fn: () => Promise<unknown>) => { setErr(""); try { await fn(); onDone(); } catch (e) { setErr((e as ApiError).message); } };
  if (rows.length === 0) return null;
  return (
    <div className="card" id="to-decide">
      <h3>Waiting for your decision</h3>
      <table>
        <thead><tr><th>Person</th><th>Type</th><th>Dates</th><th>Days</th><th>Reason</th><th /></tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id}>
              <td>{r.member.name}</td><td>{r.leave_type.name}</td><td>{range(r)}{r.half_day ? " (half day)" : ""}</td><td>{r.days}</td><td>{r.reason}</td>
              <td>
                <button className="link" onClick={() => run(() => api.approveLeave(r.id))}>Approve</button>{" "}
                <button className="link" onClick={() => { const note = window.prompt("Why is this leave not approved?"); if (note) run(() => api.rejectLeave(r.id, note)); }}>Reject</button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <Err message={err} />
    </div>
  );
}

function TypesCard({ onChange }: { onChange: () => void }) {
  const [rows, setRows] = useState<LeaveType[]>([]);
  const [name, setName] = useState("");
  const [days, setDays] = useState("");
  const [paid, setPaid] = useState(true);
  const [err, setErr] = useState("");
  const load = useCallback(() => api.leaveTypes(true).then(setRows).catch((e) => setErr((e as ApiError).message)), []);
  useEffect(() => { load(); }, [load]);
  const run = async (fn: () => Promise<unknown>) => { setErr(""); try { await fn(); await load(); onChange(); } catch (e) { setErr((e as ApiError).message); } };
  return (
    <div className="card">
      <h3>Leave types</h3>
      <table>
        <thead><tr><th>Name</th><th>Kind</th><th>Days a year</th><th /></tr></thead>
        <tbody>
          {rows.map((t) => (
            <tr key={t.id}>
              <td>{t.name} {!t.active && <span className="chip">inactive</span>}</td><td>{t.paid ? "Paid" : "Unpaid"}</td><td>{t.paid ? t.yearly_days : "Not limited"}</td>
              <td>
                {t.paid && <button className="link" onClick={() => { const v = window.prompt(`Days a year for ${t.name}`, String(t.yearly_days)); if (v) run(() => api.updateLeaveType(t.id, { yearly_days: Number(v) })); }}>Change days</button>}{" "}
                <button className="link" onClick={() => run(() => api.updateLeaveType(t.id, { active: !t.active }))}>{t.active ? "Deactivate" : "Activate"}</button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="row" style={{ marginTop: 12 }}>
        <label>New type<input value={name} onChange={(e) => setName(e.target.value)} placeholder="Study leave" /></label>
        <label style={{ display: "flex", gap: 6, alignItems: "center" }}><input type="checkbox" style={{ minWidth: 0 }} checked={paid} onChange={(e) => setPaid(e.target.checked)} /> Paid</label>
        {paid && <label>Days a year<input type="number" min={1} max={366} value={days} onChange={(e) => setDays(e.target.value)} /></label>}
        <button className="primary" disabled={!name.trim() || (paid && !Number(days))} onClick={() => run(async () => { await api.addLeaveType({ name, paid, yearly_days: paid ? Number(days) : 0 }); setName(""); setDays(""); })}>Add type</button>
      </div>
      <Err message={err} />
    </div>
  );
}

export default function LeavePage({ me }: { me: Me }) {
  const year = new Date().getFullYear();
  const [types, setTypes] = useState<LeaveType[]>([]);
  const [mine, setMine] = useState<LeaveRequest[]>([]);
  const [others, setOthers] = useState<LeaveRequest[]>([]);
  const [toDecide, setToDecide] = useState<LeaveRequest[]>([]);
  const [tick, setTick] = useState(0);
  const [err, setErr] = useState("");
  const canAsk = me.caps.includes("leave.request");
  const canDecide = me.caps.some((c) => c.startsWith("leave.approve"));
  const canManage = me.caps.includes("leave.manage");
  const reload = useCallback(() => setTick((t) => t + 1), []);
  useEffect(() => {
    (async () => {
      try {
        const [t, all] = await Promise.all([api.leaveTypes(), api.leaveRequests(`?year=${year}`)]);
        setTypes(t);
        setMine(all.filter((r) => r.member.id === me.member_id));
        setOthers(all.filter((r) => r.member.id !== me.member_id));
        setToDecide(canDecide ? all.filter((r) => r.can_approve) : []);
        setErr("");
      } catch (e) { setErr((e as ApiError).message); }
    })();
  }, [tick, year, me.member_id, canDecide]);
  const cancel = async (id: string) => { try { await api.cancelLeave(id); reload(); } catch (e) { setErr((e as ApiError).message); } };
  const table = (rows: LeaveRequest[], showPerson: boolean) => (
    <table>
      <thead><tr>{showPerson && <th>Person</th>}<th>Type</th><th>Dates</th><th>Days</th><th>Status</th><th>Note</th><th /></tr></thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.id}>
            {showPerson && <td>{r.member.name}</td>}
            <td>{r.leave_type.name}</td><td>{range(r)}{r.half_day ? " (half day)" : ""}</td><td>{r.days}</td><td><Chip status={r.status} /></td>
            <td>{r.decision_note || r.reason}</td>
            <td>{r.can_cancel && <button className="link" onClick={() => { if (window.confirm("Cancel this leave?")) cancel(r.id); }}>Cancel</button>}</td>
          </tr>
        ))}
        {rows.length === 0 && <tr><td colSpan={7} className="muted">Nothing to show.</td></tr>}
      </tbody>
    </table>
  );
  return (
    <>
      <Err message={err} />
      {canAsk && <Balances year={year} refresh={tick} />}
      {canAsk && types.length > 0 && <AskForm types={types} onDone={reload} />}
      <Decisions rows={toDecide} onDone={reload} />
      {canAsk && <div className="card"><h3>My leave in {year}</h3>{table(mine, false)}</div>}
      {others.length > 0 && <div className="card"><h3>{me.caps.includes("leave.view:all") ? "Everyone's leave" : "Team leave"} in {year}</h3>{table(others, true)}</div>}
      {canManage && <TypesCard onChange={reload} />}
    </>
  );
}
