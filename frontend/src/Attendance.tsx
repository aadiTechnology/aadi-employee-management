import { useCallback, useEffect, useState } from "react";
import { Box, LinearProgress, Typography } from "@mui/material";
import { alpha, Theme } from "@mui/material/styles";
import { Alert, Button, ButtonRow, Caption, Checkbox, DataTable, FormGrid, Section, Select, StatusChip, TextField } from "@aadi/web-ui";
import { api, ApiError, CorrBlock, Correction, Day, DayRecord, MonthView, Me, minutesText, STATUS_LABELS, SummaryRow, Today, WeekView, WEEKDAYS, WorkWeek } from "./api";

const KIND_LABEL: Record<string, string> = { working: "Working day", holiday: "Holiday", weekly_off: "Weekly off" };

const Err = ({ message }: { message: string }) => (message ? <Alert severity="error">{message}</Alert> : null);
const statusChip = (status: string) => <StatusChip label={STATUS_LABELS[status] ?? status} tone={status === "present" ? "success" : "warning"} />;
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
/** "2026-12-28" as { wd: "Mon", dd: "28", mon: "Dec" } (no time zone maths: the date is the company's calendar date). */
const parts = (iso: string) => { const d = new Date(`${iso}T00:00:00Z`); return { wd: DAYS[d.getUTCDay()], dd: String(d.getUTCDate()), mon: MONTHS[d.getUTCMonth()] }; };
const shortDate = (iso: string) => { const p = parts(iso); return `${p.wd} ${p.dd} ${p.mon}`; };
const spanHours = (a: string, b: string) => { const m = (x: string) => Number(x.slice(0, 2)) * 60 + Number(x.slice(3, 5)); return Math.round(((m(b) - m(a)) / 60) * 10) / 10; };
const addDays = (iso: string, n: number) => { const d = new Date(`${iso}T00:00:00Z`); d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 10); };

const CORR_TONE: Record<string, "success" | "warning" | "error" | "neutral"> = { pending: "warning", approved: "success", rejected: "error", withdrawn: "neutral" };
const CORR_LABEL: Record<string, string> = { pending: "Correction waiting", approved: "Correction approved", rejected: "Correction not approved", withdrawn: "Correction withdrawn" };

/** Today: what state am I in, how far through the day, and the one thing to do next. */
function CheckInCard({ onChange, refresh = 0 }: { onChange: () => void; refresh?: number }) {
  const [t, setT] = useState<Today | null>(null);
  const [fetchedAt, setFetchedAt] = useState(Date.now());
  const [, tick] = useState(0);
  const [err, setErr] = useState("");
  const [note, setNote] = useState("");        // why the person leaves early
  const [breakNote, setBreakNote] = useState("");
  const load = useCallback(() => api.today().then((x) => { setT(x); setFetchedAt(Date.now()); }).catch((e) => setErr((e as ApiError).message)), []);
  useEffect(() => { load(); }, [load, refresh]);
  useEffect(() => { const a = setInterval(load, 60000), b = setInterval(() => tick((n) => n + 1), 30000); return () => { clearInterval(a); clearInterval(b); }; }, [load]);
  const act = async (fn: () => Promise<unknown>) => { setErr(""); try { await fn(); await load(); onChange(); } catch (e) { setErr((e as ApiError).message); } };
  if (!t) return err ? <Err message={err} /> : null;
  const r = t.record;
  const inOffice = !!t.check_in_at && !t.check_out_at;
  const finished = !!t.check_out_at;
  // The server counted the minutes worked when it answered; until the next answer, a running day adds the minutes since (not while on a break).
  const worked = t.worked_minutes == null ? 0 : t.worked_minutes + (inOffice && !t.open_break ? Math.floor((Date.now() - fetchedAt) / 60000) : 0);
  const early = inOffice && worked < t.required_minutes;
  const canCheckOut = inOffice && !t.open_break && (!early || note.trim() !== "");
  const checkOut = () => act(async () => { await api.checkOut(note.trim()); setNote(""); });
  const pct = t.required_minutes ? Math.min(100, Math.round((worked / t.required_minutes) * 100)) : 0;
  const p = parts(t.date);
  const pill = finished ? { text: "Checked out", c: "success" as const } : inOffice ? (t.open_break ? { text: "On a break", c: "warning" as const } : { text: "Checked in", c: "success" as const })
    : r ? { text: STATUS_LABELS[r.status] ?? r.status, c: r.status === "present" ? "success" as const : "warning" as const }
    : t.kind !== "working" ? { text: t.holiday_name ?? KIND_LABEL[t.kind], c: "success" as const } : { text: "Not checked in", c: "error" as const };
  const detail = finished ? `Checked out at ${r?.check_out}` : inOffice ? `Checked in at ${r?.check_in}` : r?.source === "manual" ? "Marked by HR" : "";
  return (
    <Section title="Today" id="checkin-card" actions={<StatusChip label={t.kind === "working" ? "Working day" : (t.holiday_name ?? KIND_LABEL[t.kind] ?? t.kind)} tone={t.kind === "working" ? "neutral" : "success"} />}>
      <Box sx={{ display: "flex", flexWrap: "wrap", gap: 3, alignItems: "center", p: 2, borderRadius: 3, bgcolor: tint("primary", 0.08) }}>
        <Box sx={{ bgcolor: "background.paper", minWidth: 72, textAlign: "center", border: 1, borderColor: "divider", borderRadius: 2, py: 1, px: 1.5 }} aria-hidden>
          <Typography variant="caption" color="text.secondary" sx={{ textTransform: "uppercase", letterSpacing: 0.5 }}>{p.wd}</Typography>
          <Typography variant="h4" component="div" sx={{ lineHeight: 1.1 }}>{p.dd}</Typography>
          <Typography variant="caption" color="text.secondary">{p.mon}</Typography>
        </Box>
        <Box sx={{ flex: 1, minWidth: 220 }}>
          <Typography variant="caption" color="text.secondary" sx={{ textTransform: "uppercase", letterSpacing: 0.5 }}>Attendance status</Typography>
          <Box><Typography component="span" id="today-status" sx={{ display: "inline-block", fontWeight: 700, fontSize: 20, px: 1.5, py: 0.25, borderRadius: 2, color: `${pill.c}.dark`, bgcolor: tint(pill.c, 0.14) }}>{pill.text}</Typography></Box>
          <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>{detail ? `${detail} · ` : ""}Working hours {t.work_start} to {t.work_end} ({spanHours(t.work_start, t.work_end)} h){r?.checkout_note ? ` · Left early: ${r.checkout_note}` : ""}</Typography>
          {(inOffice || finished) && (
            <Box sx={{ mt: 1.5 }} id="worked-today">
              <LinearProgress variant="determinate" value={pct} aria-label="Hours worked today against the required hours" sx={{ height: 8, borderRadius: 4 }} color={finished && worked < t.required_minutes ? "warning" : "primary"} />
              <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>Worked {minutesText(worked)} of {minutesText(t.required_minutes)}{t.open_break ? " (on a break)" : ""}</Typography>
            </Box>
          )}
        </Box>
        <ButtonRow>
          {!r && <Button id="check-in" onClick={() => act(api.checkIn)}>Check in</Button>}
          {r && !finished && <Button id="check-out" disabled={!canCheckOut} onClick={checkOut}>Check out</Button>}
        </ButtonRow>
      </Box>
      {early && <FormGrid min={320}><TextField label="Reason for leaving early (needed to check out before the full hours)" value={note} onChange={setNote} /></FormGrid>}
      {inOffice && (
        <Box sx={{ mt: 2, pt: 2, borderTop: 1, borderColor: "divider" }}>
          {t.open_break
            ? <ButtonRow><Button id="break-end" variant="secondary" onClick={() => act(api.endBreak)}>End break</Button></ButtonRow>
            : <FormGrid min={260}><TextField label="Short break: note (optional)" value={breakNote} onChange={setBreakNote} />
                <ButtonRow><Button id="break-start" variant="secondary" onClick={() => act(async () => { await api.startBreak(breakNote.trim()); setBreakNote(""); })}>Start break</Button></ButtonRow></FormGrid>}
        </Box>
      )}
      {t.breaks.length > 0 && (
        <Box sx={{ mt: 2 }}>
          <Typography variant="subtitle2" component="h3" sx={{ mb: 0.5 }}>Breaks today</Typography>
          <DataTable label="Breaks today" rows={t.breaks} getRowId={(b) => b.id} pageSize={20}
            columns={[
              { key: "start", header: "From" }, { key: "end", header: "To", render: (b) => b.end ?? "On break" }, { key: "note", header: "Note" },
              { key: "x", header: "", render: (b) => (b.open ? null : <Button variant="text" onClick={() => act(() => api.deleteBreak(b.id))}>Remove</Button>) },
            ]} />
        </Box>
      )}
      <Err message={err} />
    </Section>
  );
}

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
    <Section title={`Ask to correct ${shortDate(day.date)}`} id="correction-form">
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

/** The system's version beside the employee's, with the values that changed set in bold on a tinted background. */
function compareRows(s: CorrBlock, e: CorrBlock) {
  const brk = (b: CorrBlock["breaks"]) => b.map((x) => `${x.start} to ${x.end ?? "open"}`).join(", ") || "none";
  const sys = { in: s.exists ? s.check_in ?? "none" : "no record", out: s.exists ? s.check_out ?? "none" : "no record", brk: brk(s.breaks), bm: minutesText(s.break_minutes), wk: s.worked_minutes == null ? "not known" : minutesText(s.worked_minutes) };
  const ed = { in: e.check_in ?? "", out: e.check_out ?? "", brk: brk(e.breaks), bm: minutesText(e.break_minutes), wk: minutesText(e.worked_minutes) };
  return [["Check-in", sys.in, ed.in], ["Check-out", sys.out, ed.out], ["Breaks", sys.brk, ed.brk], ["Break time", sys.bm, ed.bm], ["Hours worked", sys.wk, ed.wk]].map(([label, a, b]) => ({ label, a, b, changed: a !== b }));
}

function CorrectionCard({ c, onDone }: { c: Correction; onDone: () => void }) {
  const [note, setNote] = useState("");
  const [err, setErr] = useState("");
  const act = async (fn: () => Promise<unknown>) => { setErr(""); try { await fn(); onDone(); } catch (e) { setErr((e as ApiError).message); } };
  const diff = c.difference_minutes;
  return (
    <Box component="article" aria-label={`Correction for ${c.member.name} on ${c.date}`} sx={{ border: 1, borderColor: "divider", borderRadius: 2, p: 2, mb: 1.5 }}>
      <Box sx={{ display: "flex", flexWrap: "wrap", gap: 1, alignItems: "center", justifyContent: "space-between", mb: 1 }}>
        <Typography variant="subtitle1" component="h3" sx={{ fontWeight: 600 }}>{c.member.name} <Typography component="span" color="text.secondary">· {shortDate(c.date)}</Typography></Typography>
        <Box sx={{ display: "flex", gap: 1, alignItems: "center" }}>
          {diff != null && diff !== 0 && <StatusChip tone={diff > 0 ? "success" : "warning"} label={`${diff > 0 ? "+" : "-"}${minutesText(Math.abs(diff))}`} />}
          <StatusChip tone={CORR_TONE[c.status] ?? "neutral"} label={CORR_LABEL[c.status] ?? c.status} />
        </Box>
      </Box>
      <Box role="table" aria-label="System record and employee edit" sx={{ display: "grid", gridTemplateColumns: "minmax(96px, 1fr) 2fr 2fr", rowGap: 0.5, columnGap: 1.5, fontSize: 14 }}>
        <Box role="row" sx={{ display: "contents" }}>
          <Box role="columnheader" />
          <Typography role="columnheader" variant="caption" color="text.secondary" sx={{ textTransform: "uppercase", letterSpacing: 0.5 }}>Captured by the system</Typography>
          <Typography role="columnheader" variant="caption" color="text.secondary" sx={{ textTransform: "uppercase", letterSpacing: 0.5 }}>Edited by the employee</Typography>
        </Box>
        {compareRows(c.system, c.edited).map((r) => (
          <Box role="row" key={r.label} sx={{ display: "contents" }}>
            <Typography role="rowheader" variant="body2" color="text.secondary">{r.label}</Typography>
            <Typography role="cell" variant="body2">{r.a}</Typography>
            <Typography role="cell" variant="body2" sx={r.changed ? { fontWeight: 600, bgcolor: "action.selected", borderRadius: 1, px: 0.75 } : undefined}>{r.b}</Typography>
          </Box>
        ))}
      </Box>
      <Typography variant="body2" sx={{ mt: 1.5 }}><Typography component="span" color="text.secondary">Reason: </Typography>{c.reason}</Typography>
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
      {c.can_withdraw && <ButtonRow><Button variant="text" onClick={() => act(() => api.withdrawCorrection(c.id))}>Withdraw request</Button></ButtonRow>}
      <Err message={err} />
    </Box>
  );
}

/** Corrections waiting for this person to decide. Shown first: it is what an approver came to do. */
function CorrectionsInbox({ rows, onDone }: { rows: Correction[]; onDone: () => void }) {
  if (!rows.length) return null;
  return <Section title={`Corrections waiting for you (${rows.length})`} id="corrections-to-approve">{rows.map((c) => <CorrectionCard key={c.id} c={c} onDone={onDone} />)}</Section>;
}

function MyCorrections({ rows, onDone }: { rows: Correction[]; onDone: () => void }) {
  if (!rows.length) return null;
  return <Section title="My correction requests" id="my-corrections">{rows.map((c) => <CorrectionCard key={c.id} c={c} onDone={onDone} />)}</Section>;
}

const ROW_COLS = { xs: "1fr", sm: "112px minmax(110px, 1fr) minmax(120px, 1.2fr) 150px" };
const tint = (c: "primary" | "success" | "error" | "warning", a = 0.1) => (t: Theme) => alpha(t.palette[c].main, a);

/** One day as a row: day, attendance, work hours and (when allowed) the action. */
function DayRow({ d, today, onAsk, onCheckIn }: { d: Day; today: string; onAsk: (d: Day) => void; onCheckIn?: () => void }) {
  const p = parts(d.date);
  const isToday = d.date === today, future = d.date > today;
  const r = d.record;
  let status: React.ReactNode = null;
  if (r) status = statusChip(r.status);
  else if (d.leave) status = <StatusChip tone="success" label={`${d.leave.type}${d.leave.fraction < 1 ? " (half day)" : ""}`} />;
  else if (d.kind !== "working") status = <StatusChip tone="neutral" label={d.holiday_name ?? KIND_LABEL[d.kind]} />;
  else if (!d.employed) status = <Caption>Not employed</Caption>;
  else if (isToday) status = <StatusChip tone="error" label="Not checked in" />;
  else if (!future) status = <StatusChip tone="error" label="Not marked" />;
  const notes = [!r?.check_in && r?.source === "manual" ? "Marked by HR" : "", r?.note ? `${r.note}${r.source === "manual" ? " (HR)" : r.source === "corrected" ? " (corrected)" : ""}` : "", r?.checkout_note ? `Left early: ${r.checkout_note}` : ""].filter(Boolean).join(" · ");
  const corr = d.correction;
  const canCheckInNow = !!onCheckIn && isToday && !r && d.kind === "working" && d.employed && !d.leave;
  const action = canCheckInNow ? <Button onClick={onCheckIn}>Check in</Button>
    : corr && corr.status === "pending" ? <StatusChip tone={CORR_TONE.pending} label={CORR_LABEL.pending} />
    : d.can_correct ? <Button variant="text" onClick={() => onAsk(d)}>{corr ? "Ask again" : "Ask to correct"}</Button>
    : corr ? <StatusChip tone={CORR_TONE[corr.status] ?? "neutral"} label={CORR_LABEL[corr.status] ?? corr.status} /> : null;
  return (
    <Box component="li" aria-current={isToday ? "date" : undefined}
      sx={{ display: "grid", gridTemplateColumns: ROW_COLS, gap: { xs: 0.75, sm: 2 }, alignItems: "center", py: 1.25, px: 1.5, borderBottom: 1, borderColor: "divider", opacity: future ? 0.55 : 1,
            bgcolor: isToday ? tint("primary", 0.1) : undefined, borderRadius: isToday ? 2 : 0 }}>
      <Box aria-label={`${d.weekday} ${d.date}`}>
        <Typography variant="body2" component="div" sx={{ fontWeight: 700 }}>{p.wd}</Typography>
        <Typography variant="body2" component="div" color="text.secondary">{p.dd} {p.mon}{isToday && <Box component="span" sx={{ ml: 0.75, px: 0.75, py: 0.1, borderRadius: 1, fontSize: 12, fontWeight: 600, color: "primary.main", bgcolor: "background.paper", border: 1, borderColor: "primary.main" }}>Today</Box>}</Typography>
      </Box>
      <Box>{status}</Box>
      <Box>
        {r?.check_in ? <Typography variant="body2">{r.check_in} to {r.check_out ?? "…"}</Typography> : <Typography variant="body2" color="text.secondary">—</Typography>}
        {(d.worked_minutes != null || d.break_minutes > 0) && (
          <Typography variant="body2" color="text.secondary">
            {d.worked_minutes != null ? <Typography component="span" variant="body2" sx={{ fontWeight: 600, color: "text.primary" }}>{minutesText(d.worked_minutes)}</Typography> : null}
            {d.break_minutes > 0 ? `${d.worked_minutes != null ? " · " : ""}${minutesText(d.break_minutes)} in breaks` : ""}
          </Typography>
        )}
        {notes && <Typography variant="caption" color="text.secondary">{notes}</Typography>}
      </Box>
      <Box sx={{ justifySelf: { xs: "start", sm: "end" } }}>{action}</Box>
    </Box>
  );
}

const Tile = ({ n, label, color }: { n: number; label: string; color: "primary" | "success" | "error" | "warning" }) => (
  <Box sx={{ borderRadius: 2, p: 1.5, textAlign: "center", bgcolor: tint(color, 0.12) }}>
    <Typography variant="h5" component="div" sx={{ fontWeight: 700, color: `${color}.dark` }}>{n}</Typography>
    <Typography variant="body2">{label}</Typography>
  </Box>
);

/** My attendance: status and week on the left; the week's numbers, the correction form and my requests on the right. */
function MyDays({ canCheckIn, refresh, onChange, mine, onCorrectionDone }: { canCheckIn: boolean; refresh: number; onChange: () => void; mine: Correction[]; onCorrectionDone: () => void }) {
  const [asking, setAsking] = useState<Day | null>(null);
  const [w, setW] = useState<WeekView | null>(null);
  const [pick, setPick] = useState("");
  const [err, setErr] = useState("");
  const load = useCallback((date: string) => api.attendanceWeek(date).then((x) => { setW(x); setErr(""); }).catch((e) => setErr((e as ApiError).message)), []);
  useEffect(() => { load(pick); }, [load, pick, refresh]);
  const go = (date: string) => { setAsking(null); setPick(date); };
  const quickCheckIn = async () => { try { await api.checkIn(); onChange(); } catch (e) { setErr((e as ApiError).message); } };
  const days = w?.days ?? [];
  const present = days.filter((d) => d.record?.status === "present").length;
  const notMarked = w ? days.filter((d) => !d.record && !d.leave && d.kind === "working" && d.employed && d.date < w.today).length : 0;
  const waiting = days.filter((d) => d.correction?.status === "pending").length;
  const onLeave = days.filter((d) => d.leave).length;
  const total = days.reduce((n, d) => n + (d.worked_minutes ?? 0), 0);
  return (
    <Box sx={{ display: "grid", gridTemplateColumns: { xs: "minmax(0, 1fr)", xl: "minmax(0, 1.4fr) minmax(0, 1fr)" }, gap: 2, alignItems: "start" }}>
      <Box sx={{ minWidth: 0 }}>
        {canCheckIn && <CheckInCard onChange={onChange} refresh={refresh} />}
        <Section title="My week" id="week" actions={
          <ButtonRow>
            <Button id="week-prev" variant="secondary" disabled={!w} onClick={() => w && go(addDays(w.week_start, -1))}>Previous</Button>
            <Button id="week-next" variant="secondary" disabled={!w || !w.can_go_next} onClick={() => w && go(addDays(w.week_end, 1))}>Next</Button>
          </ButtonRow>}>
          <Box sx={{ display: "flex", flexWrap: "wrap", gap: 2, alignItems: "center", justifyContent: "space-between", mb: 1.5 }}>
            <Box>
              <Typography variant="subtitle1" component="p" sx={{ fontWeight: 600, m: 0 }}>{w ? `${shortDate(w.week_start)} to ${shortDate(w.week_end)}` : "Loading…"}</Typography>
              {w && <Typography variant="body2" color="text.secondary">{total > 0 ? `${minutesText(total)} worked so far this week` : "No hours recorded yet this week"}</Typography>}
            </Box>
            <Box sx={{ width: 190 }}><TextField label="Jump to a date" type="date" value={pick || w?.today || ""} max={w?.today} onChange={(v) => v && w && v <= w.today && go(v)} /></Box>
          </Box>
          <Err message={err} />
          {w && (
            <>
              <Box aria-hidden sx={{ display: { xs: "none", sm: "grid" }, gridTemplateColumns: ROW_COLS, gap: 2, px: 1.5, py: 1, bgcolor: "action.hover", borderRadius: 1, fontWeight: 600, fontSize: 14 }}>
                <span>Day</span><span>Attendance</span><span>Work hours</span><span style={{ textAlign: "right" }}>Action</span>
              </Box>
              <Box component="ul" aria-label="Week" sx={{ listStyle: "none", m: 0, p: 0 }}>
                {w.days.map((d) => <DayRow key={d.date} d={d} today={w.today} onAsk={setAsking} onCheckIn={canCheckIn ? quickCheckIn : undefined} />)}
              </Box>
            </>
          )}
        </Section>
      </Box>
      <Box sx={{ minWidth: 0 }}>
        <Section title="This week">
          <Box sx={{ display: "grid", gridTemplateColumns: { xs: "repeat(2, 1fr)", sm: "repeat(4, 1fr)" }, gap: 1.5 }}>
            <Tile n={present} label="Present" color="success" />
            <Tile n={notMarked} label="Not marked" color="error" />
            <Tile n={waiting} label="Corrections" color="primary" />
            <Tile n={onLeave} label="Leave" color="warning" />
          </Box>
        </Section>
        {asking && <CorrectionForm day={asking} onDone={() => { setAsking(null); load(pick); onChange(); }} />}
        <MyCorrections rows={mine} onDone={onCorrectionDone} />
      </Box>
    </Box>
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


const MonthPicker = ({ month, max, onChange }: { month: string; max: string; onChange: (m: string) => void }) => (
  <Box sx={{ width: 190 }}><TextField label="Month" type="month" value={month} max={max} onChange={(v) => v && onChange(v)} /></Box>
);

export default function AttendancePage({ me }: { me: Me }) {
  const thisMonth = new Date().toISOString().slice(0, 7);
  const [month, setMonth] = useState(thisMonth);
  const [summary, setSummary] = useState<SummaryRow[]>([]);
  const [memberId, setMemberId] = useState(me.member_id);
  const [view, setView] = useState<MonthView | null>(null);
  const [editing, setEditing] = useState<Day | null>(null);
  const [err, setErr] = useState("");
  const [corrections, setCorrections] = useState<Correction[]>([]);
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
  const loadCorrections = useCallback(() => api.corrections().then(setCorrections).catch(() => setCorrections([])), []);
  useEffect(() => { loadCorrections(); }, [loadCorrections, reloaded]);
  const changed = () => { load(); loadCorrections(); setReloaded((n) => n + 1); };
  const dayCell = (d: Day) => {
    if (!view) return "";
    if (d.record) return statusChip(d.record.status);
    if (d.leave) return <StatusChip tone="success" label={`${d.leave.type}${d.leave.fraction < 1 ? " (half day)" : ""}`} />;
    if (d.kind !== "working") return <Caption>{d.holiday_name ?? KIND_LABEL[d.kind]}</Caption>;
    if (!d.employed) return <Caption>Not employed</Caption>;
    return d.date <= view.today ? <StatusChip tone="warning" label="Not marked" /> : "";
  };
  const toDecide = corrections.filter((c) => c.can_approve);
  const mine = corrections.filter((c) => c.member.id === me.member_id).slice(0, 10);
  return (
    <>
      <CorrectionsInbox rows={toDecide} onDone={changed} />
      <MyDays canCheckIn={canCheckIn} refresh={reloaded} onChange={changed} mine={mine} onCorrectionDone={changed} />
      {summary.length > 1 && (
        <Section title="Team attendance" id="summary" actions={<MonthPicker month={month} max={thisMonth} onChange={setMonth} />}>
          <Err message={err} />
          <DataTable label="Attendance summary" rows={summary} getRowId={(r) => r.member_id} onRowClick={(r) => { setEditing(null); setMemberId(r.member_id); }} pageSize={50}
            columns={[
              { key: "name", header: "Employee", render: (r) => <Box sx={{ minWidth: 150 }}><Typography variant="body2" sx={{ fontWeight: 600 }}>{r.name}</Typography><Typography variant="caption" color="text.secondary">{r.employee_code}</Typography></Box> },
              { key: "present", header: "Present", align: "right" }, { key: "half_day", header: "Half", align: "right" }, { key: "absent", header: "Absent", align: "right" },
              { key: "leave", header: "Leave", align: "right", render: (r) => r.leave_paid + r.leave_unpaid },
              { key: "unmarked", header: "Not marked", align: "right", render: (r) => (r.unmarked > 0 ? <StatusChip tone="warning" label={String(r.unmarked)} /> : "0") },
              { key: "payable_days", header: "Payable", align: "right" },
            ]} />
          <Caption>Of {summary[0]?.working_days ?? 0} working days. Select a person to see their days below.</Caption>
        </Section>
      )}
      {editing && view && <DayEditor memberId={view.member.id} day={editing} onDone={() => { setEditing(null); load(); }} />}
      {showMonth && view && (
        <Section title={`${view.member.name}, ${view.month}`} id="days" actions={summary.length <= 1 ? <MonthPicker month={month} max={thisMonth} onChange={setMonth} /> : undefined}>
          {summary.length <= 1 && <Err message={err} />}
          <DataTable label="Days" rows={view.days} getRowId={(d) => d.date} pageSize={50}
            columns={[
              { key: "date", header: "Date", render: (d) => <Box sx={{ whiteSpace: "nowrap" }}>{shortDate(d.date)}</Box> }, { key: "status", header: "Status", render: dayCell },
              { key: "hours", header: "Hours", render: (d) => (d.record?.check_in ? <Box sx={{ whiteSpace: "nowrap" }}>{d.record.check_in} to {d.record.check_out ?? "…"}</Box> : "") },
              { key: "worked", header: "Worked", render: (d) => (d.worked_minutes != null ? minutesText(d.worked_minutes) + (d.break_minutes ? ` (${minutesText(d.break_minutes)} breaks)` : "") : "") },
              { key: "note", header: "Note", render: (d) => [`${d.record?.note ?? ""}${d.record?.source === "manual" ? " (HR)" : d.record?.source === "corrected" ? " (corrected)" : ""}`.trim(), d.record?.checkout_note ? `Left early: ${d.record.checkout_note}` : ""].filter(Boolean).join(" · ") },
              ...(canManage ? [{ key: "mark", header: "", render: (d: Day) => (d.employed && d.date <= view.today ? <Button variant="text" onClick={() => setEditing(d)}>Mark</Button> : null) }] : []),
            ]} />
        </Section>
      )}
      {canSetHours && <WorkWeekCard onSaved={load} />}
    </>
  );
}
