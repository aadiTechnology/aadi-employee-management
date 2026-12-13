import { useCallback, useEffect, useState } from "react";
import { api, ApiError, Holiday, Me } from "./api";

export default function HolidaysPage({ me }: { me: Me }) {
  const [year, setYear] = useState(new Date().getFullYear());
  const [rows, setRows] = useState<Holiday[]>([]);
  const [date, setDate] = useState("");
  const [name, setName] = useState("");
  const [editing, setEditing] = useState<string | null>(null);
  const [err, setErr] = useState("");
  const canManage = me.caps.includes("holidays.manage");
  const load = useCallback(() => api.holidays(year).then(setRows).catch((e) => setErr((e as ApiError).message)), [year]);
  useEffect(() => { load(); }, [load]);
  const run = async (fn: () => Promise<unknown>) => { setErr(""); try { await fn(); await load(); } catch (e) { setErr((e as ApiError).message); } };
  const startEdit = (h: Holiday) => { setEditing(h.id); setDate(h.date); setName(h.name); };
  const reset = () => { setEditing(null); setDate(""); setName(""); };
  return (
    <div className="card">
      <h3>Holidays</h3>
      <div className="row">
        <label>Year<input type="number" min={2000} max={2100} value={year} onChange={(e) => setYear(Number(e.target.value) || year)} /></label>
      </div>
      {canManage && (
        <div className="row" style={{ marginTop: 12 }}>
          <label>Date<input type="date" value={date} onChange={(e) => setDate(e.target.value)} /></label>
          <label>Name<input value={name} onChange={(e) => setName(e.target.value)} placeholder="Independence Day" /></label>
          <button className="primary" disabled={!date || !name.trim()}
            onClick={() => run(async () => { if (editing) await api.updateHoliday(editing, { date, name }); else await api.addHoliday(date, name); reset(); })}>
            {editing ? "Save holiday" : "Add holiday"}
          </button>
          {editing && <button className="link" onClick={reset}>Cancel</button>}
        </div>
      )}
      {err && <div className="err" role="alert">{err}</div>}
      <table style={{ marginTop: 12 }}>
        <thead><tr><th>Date</th><th>Day</th><th>Holiday</th>{canManage && <th />}</tr></thead>
        <tbody>
          {rows.map((h) => (
            <tr key={h.id}>
              <td>{h.date}</td><td>{h.weekday}</td><td>{h.name}</td>
              {canManage && <td><button className="link" onClick={() => startEdit(h)}>Edit</button>{" "}
                <button className="link" onClick={() => { if (window.confirm(`Remove ${h.name}?`)) run(() => api.deleteHoliday(h.id)); }}>Remove</button></td>}
            </tr>
          ))}
          {rows.length === 0 && <tr><td colSpan={4} className="muted">No holidays for {year}.</td></tr>}
        </tbody>
      </table>
    </div>
  );
}
