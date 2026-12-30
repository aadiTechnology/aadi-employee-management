import { useCallback, useEffect, useState } from "react";
import { Alert, Caption, FormGrid, Section, StatusChip, TextField } from "@aadi/web-ui";
import { api, ApiError, HoursDashboard, HoursPeriod, minutesText, signedMinutesText } from "./api";

const days = (n: number) => `${n % 1 === 0 ? n : n.toFixed(1)} ${n === 1 ? "day" : "days"}`;

function Figure({ label, value, id }: { label: string; value: string; id?: string }) {
  return (
    <div style={{ minWidth: 150 }}>
      <Caption>{label}</Caption>
      <div id={id} style={{ fontSize: 24, fontWeight: 600 }}>{value}</div>
    </div>
  );
}

function PeriodCard({ title, p, id }: { title: string; p: HoursPeriod; id: string }) {
  const behind = p.balance_minutes < 0;
  return (
    <Section title={`${title}: ${p.start} to ${p.end}`} id={id}>
      <div style={{ display: "flex", flexWrap: "wrap", gap: 24 }}>
        <Figure id={`${id}-actual`} label="Hours worked" value={minutesText(p.actual_minutes)} />
        <Figure id={`${id}-target-so-far`} label="Target so far" value={minutesText(p.target_to_date_minutes)} />
        <Figure id={`${id}-target`} label={`Target for the ${title.toLowerCase().replace("this ", "")}`} value={minutesText(p.target_minutes)} />
        <div style={{ minWidth: 150 }}>
          <Caption>Ahead (+) or behind (-)</Caption>
          <div id={`${id}-balance`} style={{ fontSize: 24, fontWeight: 600 }}>{signedMinutesText(p.balance_minutes)}</div>
          <StatusChip tone={behind ? "warning" : "success"} label={behind ? "Behind target" : "On or ahead of target"} />
        </div>
      </div>
      <p>
        <progress aria-label={`${title}: hours worked against the target so far`} value={Math.min(p.actual_minutes, p.target_to_date_minutes || p.actual_minutes)} max={p.target_to_date_minutes || 1} style={{ width: "100%", height: 14 }} />
      </p>
      <Caption>
        Counted: {days(p.working_days)} of work. Not counted: {days(p.holiday_days)} of holiday, {days(p.leave_days)} of leave, {days(p.weekly_off_days)} off.
      </Caption>
      {p.missing_checkout_days > 0 && <Alert severity="warning">{p.missing_checkout_days} day(s) have a check-in but no check-out and count as no hours. Ask HR to correct them.</Alert>}
    </Section>
  );
}

/** My hours against the target, for the week and the month that contain the chosen date (today by default). */
export default function DashboardPage() {
  const [d, setD] = useState<HoursDashboard | null>(null);
  const [date, setDate] = useState("");
  const [err, setErr] = useState("");
  const load = useCallback(() => api.hoursDashboard(date).then((x) => { setD(x); setErr(""); }).catch((e) => setErr((e as ApiError).message)), [date]);
  useEffect(() => { load(); const t = setInterval(load, 60000); return () => clearInterval(t); }, [load]);
  return (
    <>
      <Section title="My hours" id="hours-dashboard">
        <Caption>
          {d ? `Target: ${minutesText(d.hours.target_minutes)} a working day (${d.hours.work_start} to ${d.hours.work_end}, less ${d.hours.lunch_minutes} minutes of lunch and tea). Holidays, weekly offs and approved leave are not in the target.` : ""}
        </Caption>
        <FormGrid min={200}><TextField label="Show the week and month of" type="date" value={date || d?.today || ""} max={d?.today} onChange={(v) => d && v && v <= d.today && setDate(v)} /></FormGrid>
        {err && <Alert severity="error">{err}</Alert>}
      </Section>
      {d && <PeriodCard title="This week" p={d.week} id="week-hours" />}
      {d && <PeriodCard title="This month" p={d.month} id="month-hours" />}
    </>
  );
}
