import { useCallback, useEffect, useState } from "react";
import { Alert, Button, ButtonRow, Caption, Checkbox, DataTable, FormGrid, Section, Select, StatusChip, TextField } from "@aadi/web-ui";
import { api, ApiError, CorrBlock, Correction, Day, DayRecord, MonthView, Me, minutesText, STATUS_LABELS, SummaryRow, Today, WeekView, WEEKDAYS, WorkWeek } from "./api";

const KIND_LABEL: Record<string, string> = { working: "Working day", holiday: "Holiday", weekly_off: "Weekly off" };

const Err = ({ message }: { message: string }) => (message ? <Alert severity="error">{message}</Alert> : null);
const statusChip = (status: string) => <StatusChip label={STATUS_LABELS[status] ?? status} tone={status === "present" ? "success" : "warning"} />;

function CheckInCard({ onChange }: { onChange: () => void }) {
  const [t, setT] = useState<Today | null>(null);
  const [fetchedAt, setFetchedAt] = useState(Date.now());
  const [, tick] = useState(0);
  const [err, setErr] = useState("");
  const [note, setNote] = useState("");        // why the person leaves early
  const [breakNote, setBreakNote] = useState("");
  const load = useCallback(() => api.today().then((x) => { setT(x); setFetchedAt(Date.now()); }).catch((e) => setErr((e as ApiError).message)), []);
  useEffect(() => { load(); const a = setInterval(load, 60000), b = setInterval(() => tick((n) => n + 1), 30000); return () => { clearInterval(a); clearInterval(b); }; }, [load]);
  const act = async (fn: () => Promise<unknown>) => { setErr(""); try { await fn(); await load(); onChange(); } catch (e) { setErr((e as ApiError).message); } };
  if (!t) return err ? <Err message={err} /> : null;
  const r = t.record;
  const inOffice = !!t.check_in_at && !t.check_out_at;
  // The server counted the minutes worked when it answered; until the next answer, a running day adds the minutes since (not while on a break).
  const worked = t.worked_minutes == null ? 0 : t.worked_minutes + (inOffice && !t.open_break ? Math.floor((Date.now() - fetchedAt) / 60000) : 0);
  const early = inOffice && worked < t.required_minutes;
  const canCheckOut = inOffice && !t.open_break && (!early || note.trim() !== "");
  const checkOut = () => act(async () => { await api.checkOut(note.trim()); setNote(""); });
  return (
    <Section title={`Today, ${t.date}`} id="checkin-card">
      <Caption>{KIND_LABEL[t.kind] ?? t.kind}{t.holiday_name ? `: ${t.holiday_name}` : ""} (working hours {t.work_start} to {t.work_end})</Caption>
      <p id="today-status">
        {r ? <>{statusChip(r.status)} {r.check_in ? `In ${r.check_in}` : ""}{r.check_out ? `, out ${r.check_out}` : ""}{r.source === "manual" ? " (marked by HR)" : ""}</> : <Caption>You have not checked in today.</Caption>}
      </p>
      {r?.check_in && <p id="worked-today"><Caption>Worked {minutesText(worked)} of {minutesText(t.required_minutes)}{t.open_break ? " (on a break)" : ""}{r.checkout_note ? `. Left early: ${r.checkout_note}` : ""}</Caption></p>}
      {early && <FormGrid min={320}><TextField label="Reason for leaving early (needed to check out before the full hours)" value={note} onChange={setNote} /></FormGrid>}
      <ButtonRow>
        <Button id="check-in" disabled={!!r} onClick={() => act(api.checkIn)}>Check in</Button>
        <Button id="check-out" disabled={!canCheckOut} onClick={checkOut}>Check out</Button>
      </ButtonRow>
      {inOffice && (
        <>
          <h3 style={{ marginBottom: 4 }}>Short breaks</h3>
          {t.open_break
            ? <ButtonRow><Button id="break-end" variant="secondary" onClick={() => act(api.endBreak)}>End break</Button></ButtonRow>
            : <FormGrid min={260}><TextField label="Note for the break (optional)" value={breakNote} onChange={setBreakNote} />
                <ButtonRow><Button id="break-start" variant="secondary" onClick={() => act(async () => { await api.startBreak(breakNote.trim()); setBreakNote(""); })}>Start break</Button></ButtonRow></FormGrid>}
        </>
      )}
      {t.breaks.length > 0 && (
        <DataTable label="Breaks today" rows={t.breaks} getRowId={(b) => b.id} pageSize={20}
          columns={[
            { key: "start", header: "From" }, { key: "end", header: "To", render: (b) => b.end ?? "On break" }, { key: "note", header: "Note" },
            { key: "x", header: "", render: (b) => (b.open ? null : <Button variant="text" onClick={() => act(() => api.deleteBreak(b.id))}>Remove</Button>) },
          ]} />
      )}
      <Err message={err} />
    </Section>
  );
}

const addDays = (iso: string, n: number) => { const d = new Date(`${iso}T00:00:00Z`); d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 10); };

/** My week, Monday to Sunday: previous and next week buttons and a date picker; nothing after today can be chosen. */
const CORR_TONE: Record<string, "success" | "warning" | "error" | "neutral"> = { pending: "warning", approved: "success", rejected: "error", withdrawn: "neutral" };
const CORR_LABEL: Record<string, string> = { pending: "Correction waiting", approved: "Correction approved", rejected: "Correction not approved", withdrawn: "Correction withdrawn" };

function CorrectionForm({ day, onDone }: { day: Day; onDone: () => void }) {
  const r = day.record;
  const [cin, setCin] = useState(r?.check_in ?? "");
  const [cout, setCout] = useState(r?.check_out ?? "");
  const [breaks, setBreaks] = useState<{ start: string; end: string; note: string }[]>(day.breaks.filter((b) => b.start && b.end).map((b) => ({ start: b.start ?? "", end: b.end ?? "", note: b.note })));
  const [reason, setReason] = useState("");
  const [err, setErr] = useState("");
  const setBreak = (i: number, k: "start" | "end" | "note", v: string) => setBreaks((x) => x.map((b, j) => (j === i ? { ...b, [k]: v } : b)));
  const send = async () => {
    setErr("");
    try { await api.askCorrection({ date: day.date, check_in: cin, check_out: cout, breaks, reason }); onDone(); } catch (e) { setErr((e as ApiError).message); }
  };
  return (
    <Section title={`Ask to correct ${day.date} (${day.weekday})`} id="correction-form">
      <Caption>{r ? `The system recorded ${r.check_in ?? "no check-in"} to ${r.check_out ?? "no check-out"}. ` : "The system has no record for this day. "}Your change is sent for approval and the day stays as recorded until it is approved.</Caption>
      <FormGrid min={160}>
        <TextField label="In" type="time" value={cin} onChange={setCin} />
        <TextField label="Out" type="time" value={cout} onChange={setCout} />
      </FormGrid>
      {breaks.map((b, i) => (
        <FormGrid min={140} key={i}>
          <TextField label={`Break ${i + 1} from`} type="time" value={b.start} onChange={(v) => setBreak(i, "start", v)} />
          <TextField label="to" type="time" value={b.end} onChange={(v) => setBreak(i, "end", v)} />
          <TextField label="Note" value={b.note} onChange={(v) => setBreak(i, "note", v)} />
          <Button variant="text" onClick={() => setBreaks((x) => x.filter((_, j) => j !== i))}>Remove break</Button>
        </FormGrid>
      ))}
      <ButtonRow><Button variant="secondary" onClick={() => setBreaks((x) => [...x, { start: "", end: "", note: "" }])}>Add a break</Button></ButtonRow>
      <FormGrid min={320}><TextField label="Why does it need to change? *" value={reason} onChange={setReason} /></FormGrid>
      <ButtonRow>
        <Button id="correction-send" disabled={!cin || !cout || reason.trim().length < 3} onClick={send}>Send for approval</Button>
        <Button variant="text" onClick={onDone}>Cancel</Button>
      </ButtonRow>
      <Err message={err} />
    </Section>
  );
}

const blockRows = (s: CorrBlock, e: CorrBlock) => [
  { id: "in", label: "Check-in", system: s.exists ? s.check_in ?? "none" : "no record", edited: e.check_in ?? "" },
  { id: "out", label: "Check-out", system: s.exists ? s.check_out ?? "none" : "no record", edited: e.check_out ?? "" },
  { id: "brk", label: "Breaks", system: s.breaks.map((b) => `${b.start} to ${b.end ?? "open"}`).join(", ") || "none", edited: e.breaks.map((b) => `${b.start} to ${b.end}`).join(", ") || "none" },
  { id: "bm", label: "Break time", system: minutesText(s.break_minutes), edited: minutesText(e.break_minutes) },
  { id: "wk", label: "Hours worked", system: s.worked_minutes == null ? "not known" : minutesText(s.worked_minutes), edited: minutesText(e.worked_minutes) },
];

function CorrectionCard({ c, onDone }: { c: Correction; onDone: () => void }) {
  const [note, setNote] = useState("");
  const [err, setErr] = useState("");
  const act = async (fn: () => Promise<unknown>) => { setErr(""); try { await fn(); onDone(); } catch (e) { setErr((e as ApiError).message); } };
  return (
    <Section title={`${c.member.name}, ${c.date}`}>
      <DataTable label={`Correction for ${c.member.name} on ${c.date}`} rows={blockRows(c.system, c.edited)} getRowId={(r) => r.id} pageSize={10}
        columns={[{ key: "label", header: "" }, { key: "system", header: "Captured by the system" }, { key: "edited", header: "Edited by the employee" }]} />
      <Caption>Reason: {c.reason}{c.difference_minutes != null && c.difference_minutes !== 0 ? `. Difference: ${c.difference_minutes > 0 ? "+" : "-"}${minutesText(Math.abs(c.difference_minutes))}` : ""}</Caption>
      {c.status !== "pending" && <Caption>{CORR_LABEL[c.status] ?? c.status}{c.decided_by ? ` by ${c.decided_by}` : ""}{c.decision_note ? `: ${c.decision_note}` : ""}</Caption>}
      {c.can_approve && (
        <>
          <FormGrid min={320}><TextField label="Note (needed to reject)" value={note} onChange={setNote} /></FormGrid>
          <ButtonRow>
            <Button onClick={() => act(() => api.approveCorrection(c.id, note))}>Approve</Button>
            <Button variant="secondary" disabled={!note.trim()} onClick={() => act(() => api.rejectCorrection(c.id, note))}>Reject</Button>
          </ButtonRow>
        </>
      )}
      {c.can_withdraw && <ButtonRow><Button variant="text" onClick={() => act(() => api.withdrawCorrection(c.id))}>Withdraw</Button></ButtonRow>}
      <Err message={err} />
    </Section>
  );
}

function CorrectionsSection({ me, refresh, onChange }: { me: Me; refresh: number; onChange: () => void }) {
  const [rows, setRows] = useState<Correction[]>([]);
  const [err, setErr] = useState("");
  const canApprove = me.caps.some((c) => c.startsWith("attendance.approve"));
  const load = useCallback(() => api.corrections().then((x) => { setRows(x); setErr(""); }).catch((e) => setErr((e as ApiError).message)), []);
  useEffect(() => { load(); }, [load, refresh]);
  const done = () => { load(); onChange(); };
  const toDecide = rows.filter((c) => c.can_approve);
  const mine = rows.filter((c) => c.member.id === me.member_id).slice(0, 10);
  if (!err && !toDecide.length && !mine.length) return null;
  return (
    <>
      {canApprove && toDecide.length > 0 && <Section title={`Attendance corrections to approve (${toDecide.length})`} id="corrections-to-approve">{toDecide.map((c) => <CorrectionCard key={c.id} c={c} onDone={done} />)}</Section>}
      {mine.length > 0 && <Section title="My correction requests" id="my-corrections">{mine.map((c) => <CorrectionCard key={c.id} c={c} onDone={done} />)}</Section>}
      <Err message={err} />
    </>
  );
}

function WeekCard({ refresh, onChange }: { refresh: number; onChange: () => void }) {
  const [asking, setAsking] = useState<Day | null>(null);
  const [w, setW] = useState<WeekView | null>(null);
  const [pick, setPick] = useState("");
  const [err, setErr] = useState("");
  const load = useCallback((date: string) => api.attendanceWeek(date).then((x) => { setW(x); setErr(""); }).catch((e) => setErr((e as ApiError).message)), []);
  useEffect(() => { load(pick); }, [load, pick, refresh]);
  const go = (date: string) => setPick(date);
  const status = (d: Day) => {
    if (d.record) return statusChip(d.record.status);
    if (d.leave) return <StatusChip tone="success" label={`${d.leave.type}${d.leave.fraction < 1 ? " (half day)" : ""}`} />;
    if (d.kind !== "working") return <Caption>{d.holiday_name ?? KIND_LABEL[d.kind]}</Caption>;
    if (!d.employed) return <Caption>Not employed</Caption>;
    return w && d.date <= w.today ? <Caption>Not marked</Caption> : "";
  };
  return (
    <Section title="My week" id="week">
      <ButtonRow>
        <Button id="week-prev" variant="secondary" disabled={!w} onClick={() => w && go(addDays(w.week_start, -1))}>Previous week</Button>
        <Button id="week-next" variant="secondary" disabled={!w || !w.can_go_next} onClick={() => w && go(addDays(w.week_end, 1))}>Next week</Button>
      </ButtonRow>
      <FormGrid min={200}>
        <TextField label={w ? `Week of ${w.week_start} to ${w.week_end}: pick a date` : "Pick a date"} type="date" value={pick || w?.today || ""} max={w?.today} onChange={(v) => v && w && v <= w.today && go(v)} />
      </FormGrid>
      <Err message={err} />
      {w && (
        <DataTable label="Week" rows={w.days} getRowId={(d) => d.date} pageSize={7}
          columns={[
            { key: "date", header: "Date" }, { key: "weekday", header: "Day" }, { key: "status", header: "Status", render: status },
            { key: "in", header: "In", render: (d) => d.record?.check_in ?? "" }, { key: "out", header: "Out", render: (d) => d.record?.check_out ?? "" },
            { key: "break", header: "Breaks", render: (d) => (d.break_minutes ? minutesText(d.break_minutes) : "") },
            { key: "worked", header: "Worked", render: (d) => minutesText(d.worked_minutes) },
            { key: "note", header: "Note", render: (d) => [d.record?.note, d.record?.checkout_note ? `Left early: ${d.record.checkout_note}` : ""].filter(Boolean).join(" / ") },
            { key: "fix", header: "", render: (d) => (d.correction && d.correction.status === "pending" ? <StatusChip tone={CORR_TONE.pending} label={CORR_LABEL.pending} />
              : d.can_correct ? <Button variant="text" onClick={() => setAsking(d)}>{d.correction ? `Ask again (${CORR_LABEL[d.correction.status]?.toLowerCase()})` : "Ask to correct"}</Button>
              : d.correction ? <StatusChip tone={CORR_TONE[d.correction.status] ?? "neutral"} label={CORR_LABEL[d.correction.status] ?? d.correction.status} /> : null) },
          ]} />
      )}
      {asking && <CorrectionForm day={asking} onDone={() => { setAsking(null); load(pick); onChange(); }} />}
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
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [lunch, setLunch] = useState("60");
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const fill = (x: WorkWeek) => { setW(x); setOff(x.weekly_off); setTz(x.timezone); setStart(x.work_start); setEnd(x.work_end); setLunch(String(x.lunch_minutes)); };
  useEffect(() => { api.workWeek().then(fill).catch((e) => setErr((e as ApiError).message)); }, []);
  const save = async () => {
    setErr(""); setMsg("");
    try { fill(await api.setWorkWeek({ weekly_off: off, timezone: tz, work_start: start, work_end: end, lunch_minutes: Number(lunch) || 0 })); setMsg("Saved."); onSaved(); } catch (e) { setErr((e as ApiError).message); }
  };
  if (!w) return null;
  return (
    <Section title="Working hours and work week" id="working-hours">
      <FormGrid min={160}>
        <TextField label="Day starts" type="time" value={start} onChange={setStart} />
        <TextField label="Day ends" type="time" value={end} onChange={setEnd} />
        <TextField label="Lunch and tea (minutes)" type="number" min={0} max={240} value={lunch} onChange={setLunch} />
      </FormGrid>
      <Caption>People must be in for {minutesText(w.required_minutes)} before they can check out without a note. The target for the dashboard is {minutesText(w.target_minutes)} a day (the lunch and tea time is taken off).</Caption>
      <div style={{ display: "flex", flexWrap: "wrap", columnGap: 16, marginTop: 8 }}>
        {WEEKDAYS.map((d, i) => <Checkbox key={d} label={`${d} off`} checked={off.includes(i)} onChange={(c) => setOff(c ? [...off, i].sort() : off.filter((x) => x !== i))} />)}
      </div>
      <FormGrid min={240}><TextField label="Time zone" value={tz} onChange={setTz} /></FormGrid>
      <Button onClick={save}>Save working hours</Button>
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
  const canSetHours = me.caps.includes("settings.manage");
  const [reloaded, setReloaded] = useState(0);
  // The month view is for people who look after others (the team summary, marking days); everyone else sees their own week only.
  const showMonth = summary.length > 1 || canManage;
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
      {canCheckIn && <CheckInCard onChange={() => { load(); setReloaded((n) => n + 1); }} />}
      <WeekCard refresh={reloaded} onChange={() => setReloaded((n) => n + 1)} />
      <CorrectionsSection me={me} refresh={reloaded} onChange={() => { load(); setReloaded((n) => n + 1); }} />
      {showMonth && (
        <Section title="Month">
          <FormGrid min={200}><TextField label="Month" type="month" value={month} max={thisMonth} onChange={(v) => v && setMonth(v)} /></FormGrid>
          <Err message={err} />
        </Section>
      )}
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
      {showMonth && view && (
        <Section title={`${view.member.name}, ${view.month}`} id="days">
          <DataTable label="Days" rows={view.days} getRowId={(d) => d.date} pageSize={50}
            columns={[
              { key: "date", header: "Date" }, { key: "weekday", header: "Day" }, { key: "status", header: "Status", render: dayCell },
              { key: "in", header: "In", render: (d) => d.record?.check_in ?? "" }, { key: "out", header: "Out", render: (d) => d.record?.check_out ?? "" },
              { key: "break", header: "Breaks", render: (d) => (d.break_minutes ? minutesText(d.break_minutes) : "") },
              { key: "worked", header: "Worked", render: (d) => minutesText(d.worked_minutes) },
              { key: "note", header: "Note", render: (d) => [`${d.record?.note ?? ""}${d.record?.source === "manual" ? " (HR)" : d.record?.source === "corrected" ? " (corrected)" : ""}`.trim(), d.record?.checkout_note ? `Left early: ${d.record.checkout_note}` : ""].filter(Boolean).join(" / ") },
              ...(canManage ? [{ key: "mark", header: "", render: (d: Day) => (d.employed && d.date <= view.today ? <Button variant="text" onClick={() => setEditing(d)}>Mark</Button> : null) }] : []),
            ]} />
        </Section>
      )}
      {canSetHours && <WorkWeekCard onSaved={load} />}
    </>
  );
}
