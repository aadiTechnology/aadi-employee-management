import { useCallback, useEffect, useState } from "react";
import { api, ApiError, Day, DayRecord, MonthView, Me, STATUS_LABELS, SummaryRow, Today, WEEKDAYS, WorkWeek } from "./api";

const KIND_LABEL: Record<string, string> = { working: "Working day", holiday: "Holiday", weekly_off: "Weekly off" };

function Err({ message }: { message: string }) {
  return message ? <div className="err" role="alert">{message}</div> : null;
}

function statusChip(status: string) {
  return <span className={`chip ${status === "present" ? "approved" : "changes_required"}`}>{STATUS_LABELS[status] ?? status}</span>;
}

function CheckInCard({ onChange }: { onChange: () => void }) {
  const [t, setT] = useState<Today | null>(null);
  const [err, setErr] = useState("");
  const load = useCallback(() => api.today().then(setT).catch((e) => setErr((e as ApiError).message)), []);
  useEffect(() => { load(); }, [load]);
  const act = async (fn: () => Promise<unknown>) => { setErr(""); try { await fn(); await load(); onChange(); } catch (e) { setErr((e as ApiError).message); } };
  if (!t) return <div className="card"><Err message={err} /></div>;
  const r = t.record;
  return (
    <div className="card" id="checkin-card">
      <h3>Today, {t.date}</h3>
      <p className="muted">{KIND_LABEL[t.kind] ?? t.kind}{t.holiday_name ? `: ${t.holiday_name}` : ""}</p>
      {r ? (
        <p id="today-status">{statusChip(r.status)} {r.check_in ? `In ${r.check_in}` : ""}{r.check_out ? `, out ${r.check_out}` : ""}{r.source === "manual" ? " (marked by HR)" : ""}</p>
      ) : <p className="muted" id="today-status">You have not checked in today.</p>}
      <div className="row">
        <button className="primary" id="check-in" disabled={!!r} onClick={() => act(api.checkIn)}>Check in</button>
        <button className="primary" id="check-out" disabled={!r || !r.check_in || !!r.check_out} onClick={() => act(api.checkOut)}>Check out</button>
      </div>
      <Err message={err} />
    </div>
  );
}

function DayEditor({ memberId, day, onDone }: { memberId: string; day: Day; onDone: () => void }) {
  const r: DayRecord | null = day.record;
  const [status, setStatus] = useState(r?.status ?? "present");
  const [cin, setCin] = useState(r?.check_in ?? "");
  const [cout, setCout] = useState(r?.check_out ?? "");
  const [note, setNote] = useState(r?.note ?? "");
  const [err, setErr] = useState("");
  const save = async () => {
    setErr("");
    try { await api.markAttendance(memberId, day.date, { status, check_in: cin || null, check_out: cout || null, note }); onDone(); } catch (e) { setErr((e as ApiError).message); }
  };
  const clear = async () => { setErr(""); try { await api.clearAttendance(memberId, day.date); onDone(); } catch (e) { setErr((e as ApiError).message); } };
  return (
    <div className="card">
      <h4>Mark {day.date} ({day.weekday})</h4>
      <div className="row">
        <label>Status<select value={status} onChange={(e) => setStatus(e.target.value)}>{Object.entries(STATUS_LABELS).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
        <label>In<input type="time" value={cin} onChange={(e) => setCin(e.target.value)} /></label>
        <label>Out<input type="time" value={cout} onChange={(e) => setCout(e.target.value)} /></label>
        <label>Note<input value={note} onChange={(e) => setNote(e.target.value)} /></label>
        <button className="primary" onClick={save}>Save</button>
        {r && <button className="link" onClick={clear}>Clear</button>}
        <button className="link" onClick={onDone}>Cancel</button>
      </div>
      <Err message={err} />
    </div>
  );
}

function WorkWeekCard({ onSaved }: { onSaved: () => void }) {
  const [w, setW] = useState<WorkWeek | null>(null);
  const [off, setOff] = useState<number[]>([]);
  const [tz, setTz] = useState("");
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  useEffect(() => { api.workWeek().then((x) => { setW(x); setOff(x.weekly_off); setTz(x.timezone); }).catch((e) => setErr((e as ApiError).message)); }, []);
  const save = async () => {
    setErr(""); setMsg("");
    try { const x = await api.setWorkWeek(off, tz); setW(x); setMsg("Saved."); onSaved(); } catch (e) { setErr((e as ApiError).message); }
  };
  if (!w) return null;
  return (
    <div className="card">
      <h3>Work week</h3>
      <div className="row">
        {WEEKDAYS.map((d, i) => (
          <label key={d} style={{ display: "flex", gap: 6, alignItems: "center" }}>
            <input type="checkbox" style={{ minWidth: 0 }} checked={off.includes(i)} onChange={(e) => setOff(e.target.checked ? [...off, i].sort() : off.filter((x) => x !== i))} /> {d} off
          </label>
        ))}
        <label>Time zone<input value={tz} onChange={(e) => setTz(e.target.value)} /></label>
        <button className="primary" onClick={save}>Save work week</button>
      </div>
      {msg && <p className="muted" role="status">{msg}</p>}
      <Err message={err} />
    </div>
  );
}

export default function AttendancePage({ me }: { me: Me }) {
  const thisMonth = new Date().toISOString().slice(0, 7);
  const [month, setMonth] = useState(thisMonth);
  const [summary, setSummary] = useState<SummaryRow[]>([]);
  const [memberId, setMemberId] = useState(me.member_id);
  const [view, setView] = useState<MonthView | null>(null);
  const [editing, setEditing] = useState<Day | null>(null);
  const [err, setErr] = useState("");
  const canCheckIn = me.caps.includes("attendance.checkin");
  const canManage = me.caps.includes("attendance.manage");
  const load = useCallback(async () => {
    try {
      const [s, v] = await Promise.all([api.attendanceSummary(month), api.attendanceMonth(month, memberId)]);
      setSummary(s.rows); setView(v); setErr("");
    } catch (e) { setErr((e as ApiError).message); }
  }, [month, memberId]);
  useEffect(() => { load(); }, [load]);
  return (
    <>
      {canCheckIn && <CheckInCard onChange={load} />}
      <div className="card">
        <div className="row">
          <label>Month<input type="month" value={month} max={thisMonth} onChange={(e) => e.target.value && setMonth(e.target.value)} /></label>
        </div>
        <Err message={err} />
      </div>
      {summary.length > 1 && (
        <div className="card">
          <h3>Attendance for {month}</h3>
          <table id="summary">
            <thead><tr><th>ID</th><th>Name</th><th>Working days</th><th>Present</th><th>Half days</th><th>Absent</th><th>Leave (paid)</th><th>Leave (unpaid)</th><th>Not marked</th><th>Payable days</th></tr></thead>
            <tbody>
              {summary.map((r) => (
                <tr key={r.member_id} className="pick" onClick={() => { setEditing(null); setMemberId(r.member_id); }}>
                  <td>{r.employee_code}</td><td>{r.name}</td><td>{r.working_days}</td><td>{r.present}</td><td>{r.half_day}</td><td>{r.absent}</td><td>{r.leave_paid}</td><td>{r.leave_unpaid}</td><td>{r.unmarked}</td><td>{r.payable_days}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="muted">Select a person to see their days.</p>
        </div>
      )}
      {editing && view && <DayEditor memberId={view.member.id} day={editing} onDone={() => { setEditing(null); load(); }} />}
      {view && (
        <div className="card">
          <h3>{view.member.name}, {view.month}</h3>
          <table id="days">
            <thead><tr><th>Date</th><th>Day</th><th>Status</th><th>In</th><th>Out</th><th>Note</th>{canManage && <th />}</tr></thead>
            <tbody>
              {view.days.map((d) => (
                <tr key={d.date}>
                  <td>{d.date}</td><td>{d.weekday}</td>
                  <td>{d.record ? statusChip(d.record.status) : d.leave ? <span className="chip approved">{d.leave.type}{d.leave.fraction < 1 ? " (half day)" : ""}</span> : d.kind !== "working" ? <span className="muted">{d.holiday_name ?? KIND_LABEL[d.kind]}</span> : !d.employed ? <span className="muted">Not employed</span> : d.date <= view.today ? <span className="muted">Not marked</span> : ""}</td>
                  <td>{d.record?.check_in ?? ""}</td><td>{d.record?.check_out ?? ""}</td><td>{d.record?.note ?? ""}{d.record?.source === "manual" ? " (HR)" : ""}</td>
                  {canManage && <td>{d.employed && d.date <= view.today && <button className="link" onClick={() => setEditing(d)}>Mark</button>}</td>}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {canManage && <WorkWeekCard onSaved={load} />}
    </>
  );
}
