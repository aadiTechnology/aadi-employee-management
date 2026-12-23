import { useCallback, useEffect, useState } from "react";
import { Alert, Button, Caption, Checkbox, ConfirmDialog, DataTable, FormGrid, PromptDialog, Section, Select, StatusChip, TextField } from "@aadi/web-ui";
import { api, ApiError, Balance, LeaveRequest, LeaveType, Me } from "./api";

const Err = ({ message }: { message: string }) => (message ? <Alert severity="error">{message}</Alert> : null);
const TONE: Record<string, "success" | "warning" | "error" | "neutral"> = { approved: "success", pending: "warning", rejected: "error", cancelled: "neutral" };
const range = (r: LeaveRequest) => (r.start_date === r.end_date ? r.start_date : `${r.start_date} to ${r.end_date}`);
const dates = (r: LeaveRequest) => `${range(r)}${r.half_day ? " (half day)" : ""}`;

function Balances({ year, refresh }: { year: number; refresh: number }) {
  const [rows, setRows] = useState<Balance[]>([]);
  useEffect(() => { api.leaveBalance(year).then(setRows).catch(() => undefined); }, [year, refresh]);
  return (
    <div id="balances" style={{ display: "grid", gap: 16, gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 260px), 1fr))" }}>
      {rows.map((b) => (
        <Section key={b.leave_type_id} title={b.name}>
          {b.accrual === "event" ? (
            <><p>Up to <b>{b.yearly_days}</b> days each time{b.paid ? "" : ", without pay"}</p>
              <Caption>{b.events_left === null ? `${b.used} day(s) taken in ${year}` : `${b.events_left} occasion(s) left`}{b.pending ? `, ${b.pending} waiting for a decision` : ""}</Caption></>
          ) : b.accrual === "monthly" ? (
            <><p><b>{b.available}</b> days free now ({b.earned} of {b.yearly_days} earned in {year})</p><Caption>{b.used} taken, {b.pending} waiting for a decision. Unused days lapse on 31 December.</Caption></>
          ) : b.paid ? (
            <><p><b>{b.available}</b> of {b.yearly_days} days left in {year}</p><Caption>{b.used} taken, {b.pending} waiting for a decision</Caption></>
          ) : <Caption>Not limited. {b.used} day(s) taken in {year}. Salary is reduced for these days.</Caption>}
        </Section>
      ))}
    </div>
  );
}

function AskForm({ types, onDone }: { types: LeaveType[]; onDone: () => void }) {
  const [f, setF] = useState({ leave_type_id: "", start_date: "", end_date: "", half_day: false, reason: "", event_date: "" });
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k: string, v: string | boolean) => setF((p) => ({ ...p, [k]: v }));
  const typeId = f.leave_type_id || (types.find((t) => t.accrual === "monthly") ?? types[0])?.id || "";
  const chosen = types.find((t) => t.id === typeId);
  const half = f.half_day && !chosen?.calendar_days;
  const submit = async () => {
    setErr(""); setBusy(true);
    try {
      await api.askLeave({ ...f, half_day: half, leave_type_id: typeId, end_date: half ? f.start_date : f.end_date || f.start_date, event_date: (chosen?.event_months && f.event_date) || null });
      setF({ leave_type_id: "", start_date: "", end_date: "", half_day: false, reason: "", event_date: "" });
      onDone();
    } catch (e) { setErr((e as ApiError).message); } finally { setBusy(false); }
  };
  return (
    <Section title="Ask for leave" id="ask-leave">
      <FormGrid>
        <Select label="Type" value={typeId} onChange={(v) => set("leave_type_id", v)} options={types.map((t) => ({ value: t.id, label: t.name }))} />
        <TextField label="From" type="date" value={f.start_date} onChange={(v) => set("start_date", v)} />
        <TextField label="To" type="date" value={half ? f.start_date : f.end_date} disabled={half} onChange={(v) => set("end_date", v)} />
        {!chosen?.calendar_days && <Checkbox label="Half day" checked={f.half_day} onChange={(c) => set("half_day", c)} />}
        {!!chosen?.event_months && <TextField label="Date of birth of the child" type="date" value={f.event_date} onChange={(v) => set("event_date", v)} />}
        <TextField label="Reason" value={f.reason} onChange={(v) => set("reason", v)} />
      </FormGrid>
      <Button loading={busy} disabled={!f.start_date || !typeId} onClick={submit}>Send request</Button>
      <Err message={err} />
    </Section>
  );
}

function Decisions({ rows, onDone }: { rows: LeaveRequest[]; onDone: () => void }) {
  const [err, setErr] = useState("");
  const [rejecting, setRejecting] = useState<LeaveRequest | null>(null);
  const run = async (fn: () => Promise<unknown>) => { setErr(""); try { await fn(); onDone(); } catch (e) { setErr((e as ApiError).message); } };
  if (rows.length === 0) return null;
  return (
    <Section title="Waiting for your decision" id="to-decide">
      <DataTable label="Waiting for your decision" rows={rows} getRowId={(r) => r.id} pageSize={50}
        columns={[
          { key: "person", header: "Person", render: (r) => r.member.name }, { key: "type", header: "Type", render: (r) => r.leave_type.name },
          { key: "dates", header: "Dates", render: dates }, { key: "days", header: "Days", render: (r) => r.days }, { key: "reason", header: "Reason", render: (r) => r.reason },
          { key: "act", header: "", render: (r) => <><Button variant="text" onClick={() => run(() => api.approveLeave(r.id))}>Approve</Button><Button variant="text" onClick={() => setRejecting(r)}>Reject</Button></> },
        ]} />
      <Err message={err} />
      <PromptDialog open={!!rejecting} title="Why is this leave not approved?" label="Reason" submitLabel="Reject" multiline
        onCancel={() => setRejecting(null)} onSubmit={(note) => { const r = rejecting; setRejecting(null); if (r) run(() => api.rejectLeave(r.id, note)); }} />
    </Section>
  );
}

// The leave types of the common Indian policy. Adding them never changes types that already exist with the same name.
const STANDARD = [
  { name: "Monthly paid leave", paid: true, yearly_days: 12, accrual: "monthly" },
  { name: "Marriage leave", paid: true, yearly_days: 3, accrual: "event", max_events: 1 },
  { name: "Paternity leave", paid: true, yearly_days: 2, accrual: "event", max_events: 2, event_months: 6 },
  { name: "Maternity leave", paid: false, yearly_days: 182, accrual: "event", calendar_days: true },
];
const rule = (t: LeaveType) => {
  if (t.accrual === "monthly") return "Earned each month, lapses 31 December";
  if (t.accrual !== "event") return "Each calendar year";
  const limit = t.max_events ? `, ${t.max_events === 1 ? "once" : `${t.max_events} times`} in employment` : "";
  return `Per occasion${limit}${t.event_months ? `, within ${t.event_months} months` : ""}${t.calendar_days ? ", every day counted" : ""}`;
};

function TypesCard({ onChange }: { onChange: () => void }) {
  const [adding, setAdding] = useState(false);
  const [rows, setRows] = useState<LeaveType[]>([]);
  const [name, setName] = useState("");
  const [days, setDays] = useState("");
  const [paid, setPaid] = useState(true);
  const [changing, setChanging] = useState<LeaveType | null>(null);
  const [err, setErr] = useState("");
  const load = useCallback(() => api.leaveTypes(true).then(setRows).catch((e) => setErr((e as ApiError).message)), []);
  useEffect(() => { load(); }, [load]);
  const run = async (fn: () => Promise<unknown>) => { setErr(""); try { await fn(); await load(); onChange(); } catch (e) { setErr((e as ApiError).message); } };
  const missing = STANDARD.filter((s) => !rows.some((t) => t.name.toLowerCase() === s.name.toLowerCase()));
  const addStandard = () => run(async () => {
    for (const s of missing) await api.addLeaveType(s);
    const old = rows.find((t) => t.name === "Paid leave" && t.active);
    if (old) await api.updateLeaveType(old.id, { active: false });
  });
  return (
    <Section title="Leave types">
      <DataTable label="Leave types" rows={rows} getRowId={(t) => t.id} pageSize={50}
        columns={[
          { key: "name", header: "Name", render: (t) => <>{t.name} {!t.active && <StatusChip label="inactive" />}</> },
          { key: "kind", header: "Kind", render: (t) => (t.paid ? "Paid" : "Unpaid") }, { key: "days", header: "Days", render: (t) => t.yearly_days ?? "Not limited" },
          { key: "rule", header: "Rule", render: rule },
          { key: "act", header: "", render: (t) => (
            <>
              {t.yearly_days !== null && <Button variant="text" onClick={() => setChanging(t)}>Change days</Button>}
              <Button variant="text" onClick={() => run(() => api.updateLeaveType(t.id, { active: !t.active }))}>{t.active ? "Deactivate" : "Activate"}</Button>
            </>
          ) },
        ]} />
      <FormGrid>
        <TextField label="New type" value={name} placeholder="Study leave" onChange={setName} />
        <Checkbox label="Paid" checked={paid} onChange={setPaid} />
        {paid && <TextField label="Days a year" type="number" min={1} max={366} value={days} onChange={setDays} />}
      </FormGrid>
      <Button disabled={!name.trim() || (paid && !Number(days))} onClick={() => run(async () => { await api.addLeaveType({ name, paid, yearly_days: paid ? Number(days) : 0 }); setName(""); setDays(""); })}>Add type</Button>
      {missing.length > 0 && <Button variant="secondary" onClick={() => setAdding(true)}>Add standard policy types</Button>}
      <ConfirmDialog open={adding} title="Add the standard leave types?" confirmLabel="Add them" cancelLabel="Not now"
        message={`Adds ${missing.map((s) => s.name.toLowerCase()).join(", ")}, and switches off "Paid leave". "Unpaid leave" stays.`}
        onCancel={() => setAdding(false)} onConfirm={() => { setAdding(false); addStandard(); }} />
      <Err message={err} />
      <PromptDialog open={!!changing} title={`Days for ${changing?.name ?? ""}`} label="Days" initialValue={String(changing?.yearly_days ?? "")}
        onCancel={() => setChanging(null)} onSubmit={(v) => { const t = changing; setChanging(null); if (t && Number(v)) run(() => api.updateLeaveType(t.id, { yearly_days: Number(v) })); }} />
    </Section>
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
  const [cancelling, setCancelling] = useState<LeaveRequest | null>(null);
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
  const table = (rows: LeaveRequest[], showPerson: boolean, label: string) => (
    <DataTable label={label} rows={rows} getRowId={(r) => r.id} emptyMessage="Nothing to show." pageSize={50}
      columns={[
        ...(showPerson ? [{ key: "person", header: "Person", render: (r: LeaveRequest) => r.member.name }] : []),
        { key: "type", header: "Type", render: (r) => r.leave_type.name }, { key: "dates", header: "Dates", render: dates }, { key: "days", header: "Days", render: (r) => r.days },
        { key: "status", header: "Status", render: (r) => <StatusChip label={r.status} tone={TONE[r.status] ?? "neutral"} /> }, { key: "note", header: "Note", render: (r) => r.decision_note || r.reason },
        { key: "act", header: "", render: (r) => (r.can_cancel ? <Button variant="text" onClick={() => setCancelling(r)}>Cancel</Button> : null) },
      ]} />
  );
  return (
    <>
      <Err message={err} />
      {canAsk && <Balances year={year} refresh={tick} />}
      {canAsk && types.length > 0 && <AskForm types={types} onDone={reload} />}
      <Decisions rows={toDecide} onDone={reload} />
      {canAsk && <Section title={`My leave in ${year}`}>{table(mine, false, "My leave")}</Section>}
      {others.length > 0 && <Section title={`${me.caps.includes("leave.view:all") ? "Everyone's leave" : "Team leave"} in ${year}`}>{table(others, true, "Team leave")}</Section>}
      {canManage && <TypesCard onChange={reload} />}
      <ConfirmDialog open={!!cancelling} danger title="Cancel this leave?" message="The request will be cancelled." confirmLabel="Cancel leave" cancelLabel="Keep it"
        onCancel={() => setCancelling(null)} onConfirm={() => { const r = cancelling; setCancelling(null); if (r) cancel(r.id); }} />
    </>
  );
}
