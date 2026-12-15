import { useCallback, useEffect, useState } from "react";
import { Alert, Button, ButtonRow, Caption, Checkbox, DataTable, FormGrid, Section, Select, StatusChip, TextField } from "@aadi/web-ui";
import { api, ApiError, Day, DayRecord, MonthView, Me, STATUS_LABELS, SummaryRow, Today, WEEKDAYS, WorkWeek } from "./api";

const KIND_LABEL: Record<string, string> = { working: "Working day", holiday: "Holiday", weekly_off: "Weekly off" };

const Err = ({ message }: { message: string }) => (message ? <Alert severity="error">{message}</Alert> : null);
const statusChip = (status: string) => <StatusChip label={STATUS_LABELS[status] ?? status} tone={status === "present" ? "success" : "warning"} />;

function CheckInCard({ onChange }: { onChange: () => void }) {
  const [t, setT] = useState<Today | null>(null);
  const [err, setErr] = useState("");
  const load = useCallback(() => api.today().then(setT).catch((e) => setErr((e as ApiError).message)), []);
  useEffect(() => { load(); }, [load]);
  const act = async (fn: () => Promise<unknown>) => { setErr(""); try { await fn(); await load(); onChange(); } catch (e) { setErr((e as ApiError).message); } };
  if (!t) return err ? <Err message={err} /> : null;
  const r = t.record;
  return (
    <Section title={`Today, ${t.date}`} id="checkin-card">
      <Caption>{KIND_LABEL[t.kind] ?? t.kind}{t.holiday_name ? `: ${t.holiday_name}` : ""}</Caption>
      <p id="today-status">
        {r ? <>{statusChip(r.status)} {r.check_in ? `In ${r.check_in}` : ""}{r.check_out ? `, out ${r.check_out}` : ""}{r.source === "manual" ? " (marked by HR)" : ""}</> : <Caption>You have not checked in today.</Caption>}
      </p>
      <ButtonRow>
        <Button id="check-in" disabled={!!r} onClick={() => act(api.checkIn)}>Check in</Button>
        <Button id="check-out" disabled={!r || !r.check_in || !!r.check_out} onClick={() => act(api.checkOut)}>Check out</Button>
      </ButtonRow>
      <Err message={err} />
    </Section>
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
    <Section title={`Mark ${day.date} (${day.weekday})`}>
      <FormGrid min={160}>
        <Select label="Status" value={status} onChange={setStatus} options={Object.entries(STATUS_LABELS).map(([value, label]) => ({ value, label }))} />
        <TextField label="In" type="time" value={cin} onChange={setCin} />
        <TextField label="Out" type="time" value={cout} onChange={setCout} />
        <TextField label="Note" value={note} onChange={setNote} />
      </FormGrid>
      <ButtonRow>
        <Button onClick={save}>Save</Button>
        {r && <Button variant="secondary" onClick={clear}>Clear</Button>}
        <Button variant="text" onClick={onDone}>Cancel</Button>
      </ButtonRow>
      <Err message={err} />
    </Section>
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
    <Section title="Work week">
      <div style={{ display: "flex", flexWrap: "wrap", columnGap: 16 }}>
        {WEEKDAYS.map((d, i) => <Checkbox key={d} label={`${d} off`} checked={off.includes(i)} onChange={(c) => setOff(c ? [...off, i].sort() : off.filter((x) => x !== i))} />)}
      </div>
      <FormGrid min={240}><TextField label="Time zone" value={tz} onChange={setTz} /></FormGrid>
      <Button onClick={save}>Save work week</Button>
      {msg && <Alert severity="success">{msg}</Alert>}
      <Err message={err} />
    </Section>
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
  const dayCell = (d: Day) => {
    if (!view) return "";
    if (d.record) return statusChip(d.record.status);
    if (d.leave) return <StatusChip tone="success" label={`${d.leave.type}${d.leave.fraction < 1 ? " (half day)" : ""}`} />;
    if (d.kind !== "working") return <Caption>{d.holiday_name ?? KIND_LABEL[d.kind]}</Caption>;
    if (!d.employed) return <Caption>Not employed</Caption>;
    return d.date <= view.today ? <Caption>Not marked</Caption> : "";
  };
  return (
    <>
      {canCheckIn && <CheckInCard onChange={load} />}
      <Section title="Month">
        <FormGrid min={200}><TextField label="Month" type="month" value={month} max={thisMonth} onChange={(v) => v && setMonth(v)} /></FormGrid>
        <Err message={err} />
      </Section>
      {summary.length > 1 && (
        <Section title={`Attendance for ${month}`} id="summary">
          <DataTable label="Attendance summary" rows={summary} getRowId={(r) => r.member_id} onRowClick={(r) => { setEditing(null); setMemberId(r.member_id); }} pageSize={50}
            columns={[
              { key: "employee_code", header: "ID" }, { key: "name", header: "Name" }, { key: "working_days", header: "Working days" }, { key: "present", header: "Present" },
              { key: "half_day", header: "Half days" }, { key: "absent", header: "Absent" }, { key: "leave_paid", header: "Leave (paid)" }, { key: "leave_unpaid", header: "Leave (unpaid)" },
              { key: "unmarked", header: "Not marked" }, { key: "payable_days", header: "Payable days" },
            ]} />
          <Caption>Select a person to see their days.</Caption>
        </Section>
      )}
      {editing && view && <DayEditor memberId={view.member.id} day={editing} onDone={() => { setEditing(null); load(); }} />}
      {view && (
        <Section title={`${view.member.name}, ${view.month}`} id="days">
          <DataTable label="Days" rows={view.days} getRowId={(d) => d.date} pageSize={50}
            columns={[
              { key: "date", header: "Date" }, { key: "weekday", header: "Day" }, { key: "status", header: "Status", render: dayCell },
              { key: "in", header: "In", render: (d) => d.record?.check_in ?? "" }, { key: "out", header: "Out", render: (d) => d.record?.check_out ?? "" },
              { key: "note", header: "Note", render: (d) => `${d.record?.note ?? ""}${d.record?.source === "manual" ? " (HR)" : ""}` },
              ...(canManage ? [{ key: "mark", header: "", render: (d: Day) => (d.employed && d.date <= view.today ? <Button variant="text" onClick={() => setEditing(d)}>Mark</Button> : null) }] : []),
            ]} />
        </Section>
      )}
      {canManage && <WorkWeekCard onSaved={load} />}
    </>
  );
}
