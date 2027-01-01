import { useCallback, useEffect, useState } from "react";
import { FlatList, RefreshControl, ScrollView, View } from "react-native";
import { File, Paths } from "expo-file-system";
import * as Sharing from "expo-sharing";
import { API_BASE } from "./config";
import { ensureFresh } from "./session";
import { api, ApiError, authHeader, Balance, Correction, Holiday, LeaveRequest, LeaveType, Me, MyPayslip, Notice, Today, Week } from "./api";
import { Button, Card, ConfirmDialog, ErrorText, inr, Muted, Row, Select, Text, TextInput, useColors, useContentStyle } from "./ui";

const msg = (e: unknown) => (e instanceof ApiError ? e.message : "Something went wrong. Try again.");

function useLoad<T>(fn: () => Promise<T>, initial: T) {
  const [data, setData] = useState<T>(initial);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const reload = useCallback(async () => {
    setLoading(true);
    try { setData(await fn()); setError(""); } catch (e) { setError(msg(e)); } finally { setLoading(false); }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  useEffect(() => { reload(); }, [reload]);
  return { data, error, loading, reload };
}

export const minutesText = (m: number | null | undefined) => (m == null ? "" : `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, "0")} min`);
const DAYNAMES = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const dayLabel = (iso: string) => { const d = new Date(`${iso}T00:00:00Z`); return `${DAYNAMES[d.getUTCDay()]} ${d.getUTCDate()}`; };
const STATUS: Record<string, string> = { present: "Present", absent: "Absent", half_day: "Half day", leave: "Leave" };

/** Today: one state, one button. Below it, the week at a glance. */
export function Home({ me, waiting, onGo }: { me: Me; waiting: number; onGo: (t: "approvals") => void }) {
  const content = useContentStyle();
  const colors = useColors();
  const { data: today, error, loading, reload } = useLoad<Today | null>(api.today, null);
  const { data: week, reload: reloadWeek } = useLoad<Week | null>(api.week, null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [note, setNote] = useState("");
  const [fetchedAt, setFetchedAt] = useState(Date.now());
  const [, tick] = useState(0);
  useEffect(() => { setFetchedAt(Date.now()); }, [today]);
  useEffect(() => { const t = setInterval(() => tick((n) => n + 1), 30000); return () => clearInterval(t); }, []);
  const r = today?.record;
  const inOffice = !!today?.check_in_at && !today?.check_out_at;
  const finished = !!today?.check_out_at;
  const worked = today?.worked_minutes == null ? 0 : today.worked_minutes + (inOffice && !today.open_break ? Math.floor((Date.now() - fetchedAt) / 60000) : 0);
  const required = today?.required_minutes ?? 0;
  const early = inOffice && worked < required;
  const act = async (fn: () => Promise<unknown>) => { setBusy(true); setErr(""); try { await fn(); setNote(""); await Promise.all([reload(), reloadWeek()]); } catch (e) { setErr(msg(e)); } finally { setBusy(false); } };
  const headline = finished ? `Checked out at ${r?.check_out}` : inOffice ? (today?.open_break ? "On a break" : `Checked in at ${r?.check_in}`) : r ? (STATUS[r.status] ?? r.status) : today?.kind === "holiday" ? `Holiday: ${today.holiday_name}` : today?.kind === "weekly_off" ? "Weekly off" : "Not checked in";
  const pct = required ? Math.min(100, Math.round((worked / required) * 100)) : 0;
  return (
    <ScrollView contentContainerStyle={content} keyboardShouldPersistTaps="handled" refreshControl={<RefreshControl refreshing={loading} onRefresh={() => { reload(); reloadWeek(); }} />}>
      <Text style={{ fontSize: 16, color: colors.muted }}>Hello, {me.name.split(" ")[0] || "there"}</Text>
      {today ? (
        <View style={{ marginVertical: 16 }}>
          <Text accessibilityRole="header" style={{ fontSize: 30, fontWeight: "800" }}>{headline}</Text>
          <Muted>{today.date} · working hours {today.work_start} to {today.work_end}</Muted>
          {(inOffice || finished) && (
            <View style={{ marginTop: 14 }}>
              <View accessibilityRole="progressbar" accessibilityValue={{ min: 0, max: 100, now: pct }} style={{ height: 10, borderRadius: 5, backgroundColor: colors.line, overflow: "hidden" }}>
                <View style={{ width: `${pct}%`, height: 10, backgroundColor: finished && worked < required ? colors.warn : colors.primary }} />
              </View>
              <Muted>Worked {minutesText(worked)} of {minutesText(required)}</Muted>
            </View>
          )}
          <View style={{ height: 16 }} />
          {today.kind === "working" && !r?.check_in && <Button label="Check in" busy={busy} onPress={() => act(api.checkIn)} />}
          {inOffice && early && !today.open_break && <TextInput label="Why are you leaving early? (needed to check out)" value={note} onChangeText={setNote} />}
          {inOffice && today.open_break && <Button label="End break" busy={busy} onPress={() => act(api.endBreak)} />}
          {inOffice && !today.open_break && <Button label="Check out" busy={busy} disabled={early && !note.trim()} onPress={() => act(() => api.checkOut(note.trim()))} />}
          {inOffice && !today.open_break && <Button label="Start a break" kind="ghost" busy={busy} onPress={() => act(api.startBreak)} />}
        </View>
      ) : loading ? null : <Muted>Pull down to try again.</Muted>}
      <ErrorText message={err || error} />
      {waiting > 0 && <Button label={`${waiting} waiting for your decision`} kind="ghost" onPress={() => onGo("approvals")} />}
      {week && (
        <View style={{ marginTop: 20 }}>
          <Text accessibilityRole="header" style={{ fontSize: 16, fontWeight: "700", marginBottom: 6 }}>This week</Text>
          {week.days.filter((d) => d.date <= week.today).map((d) => {
            const what = d.record ? `${STATUS[d.record.status] ?? d.record.status}${d.record.check_in ? ` · ${d.record.check_in} to ${d.record.check_out ?? "…"}` : ""}` : d.leave ? `Leave: ${d.leave.type}` : d.kind !== "working" ? (d.holiday_name ?? "Weekly off") : d.date === week.today ? "Today" : "Not marked";
            return (
              <View key={d.date} style={{ flexDirection: "row", justifyContent: "space-between", paddingVertical: 8, borderBottomWidth: 1, borderColor: colors.line }}>
                <Text style={{ fontWeight: d.date === week.today ? "700" : "400", width: 70 }}>{dayLabel(d.date)}</Text>
                <View style={{ flex: 1 }}><Text>{what}</Text></View>
                <Muted>{d.worked_minutes != null ? minutesText(d.worked_minutes) : ""}</Muted>
              </View>
            );
          })}
        </View>
      )}
    </ScrollView>
  );
}

function statusColor(c: ReturnType<typeof useColors>, s: string) { return s === "approved" ? c.ok : s === "pending" ? c.warn : c.danger; }

function AskLeave({ types, onDone }: { types: LeaveType[]; onDone: () => void }) {
  const today = new Date().toISOString().slice(0, 10);
  const [typeId, setTypeId] = useState(types[0]?.id ?? "");
  const [from, setFrom] = useState(today);
  const [to, setTo] = useState(today);
  const [half, setHalf] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const send = async () => {
    setBusy(true); setErr("");
    try { await api.askLeave({ leave_type_id: typeId, start_date: from, end_date: half ? from : to, half_day: half, reason }); setReason(""); onDone(); } catch (e) { setErr(msg(e)); } finally { setBusy(false); }
  };
  return (
    <Card title="Ask for leave">
      <Select label="Type" value={typeId} options={types.map((t) => ({ value: t.id, label: t.name }))} onChange={setTypeId} />
      <TextInput label="From (YYYY-MM-DD)" value={from} onChangeText={setFrom} />
      {!half && <TextInput label="To (YYYY-MM-DD)" value={to} onChangeText={setTo} />}
      <Button label={half ? "Half day: on" : "Half day: off"} kind="ghost" onPress={() => setHalf(!half)} />
      <View style={{ height: 12 }} />
      <TextInput label="Reason (optional)" value={reason} onChangeText={setReason} />
      <ErrorText message={err} />
      <Button label="Send request" busy={busy} disabled={!typeId} onPress={send} />
    </Card>
  );
}


export function Leave({ me }: { me: Me }) {
  const content = useContentStyle();
  const colors = useColors();
  const year = new Date().getFullYear();
  const { data, error, loading, reload } = useLoad(async () => {
    const [types, balances, mine, toApprove] = await Promise.all([
      api.leaveTypes(), api.balance(year), api.myLeave(me.member_id),
      me.caps.some((c) => c.startsWith("leave.approve")) ? api.teamLeave() : Promise.resolve([] as LeaveRequest[]),
    ]);
    return { types, balances, mine, toApprove };
  }, { types: [] as LeaveType[], balances: [] as Balance[], mine: [] as LeaveRequest[], toApprove: [] as LeaveRequest[] });
  const [err, setErr] = useState("");
  const act = async (fn: () => Promise<unknown>) => { setErr(""); try { await fn(); await reload(); } catch (e) { setErr(msg(e)); } };
  const [asking, setAsking] = useState<{ title: string; ok: () => void } | null>(null);
  const confirm = (title: string, ok: () => void) => setAsking({ title, ok });
  return (
    <ScrollView contentContainerStyle={content} keyboardShouldPersistTaps="handled" refreshControl={<RefreshControl refreshing={loading} onRefresh={reload} />}>
      <ErrorText message={err || error} />
      {data.toApprove.length > 0 && (
        <Card title="Waiting for your decision">
          {data.toApprove.map((r) => (
            <View key={r.id} style={{ marginBottom: 10 }}>
              <Text style={{ fontWeight: "600" }}>{r.member.name} · {r.leave_type.name}</Text>
              <Muted>{r.start_date}{r.end_date !== r.start_date ? ` to ${r.end_date}` : ""} · {r.days} day(s){r.reason ? ` · ${r.reason}` : ""}</Muted>
              <Row><Button label="Approve" onPress={() => act(() => api.approve(r.id))} />
                <Button label="Reject" kind="danger" onPress={() => confirm("Reject this request?", () => act(() => api.reject(r.id, "Rejected from the mobile app")))} /></Row>
            </View>
          ))}
        </Card>
      )}
      <Card title={`My balance ${year}`}>
        {data.balances.map((b) => (
          <Row key={b.leave_type_id}><Text>{b.name}</Text><Muted>{b.available === null ? `${b.used} used` : `${b.available} of ${b.yearly_days} left`}{b.pending ? ` (${b.pending} pending)` : ""}</Muted></Row>
        ))}
      </Card>
      {data.types.length > 0 && <AskLeave types={data.types} onDone={reload} />}
      <Card title="My requests">
        {data.mine.length === 0 && <Muted>No requests yet.</Muted>}
        {data.mine.map((r) => (
          <View key={r.id} style={{ marginBottom: 8 }}>
            <Row><Text style={{ fontWeight: "600" }}>{r.start_date}{r.end_date !== r.start_date ? ` to ${r.end_date}` : ""}</Text><Text style={{ color: statusColor(colors, r.status), fontWeight: "600" }}>{r.status}</Text></Row>
            <Muted>{r.leave_type.name} · {r.days} day(s){r.decision_note ? ` · ${r.decision_note}` : ""}</Muted>
            {r.can_cancel && <Button label="Cancel request" kind="ghost" onPress={() => confirm("Cancel this request?", () => act(() => api.cancel(r.id)))} />}
          </View>
        ))}
      </Card>
      <ConfirmDialog visible={!!asking} title={asking?.title ?? ""} message="This cannot be undone." confirmLabel="Yes" cancelLabel="No" danger
        onCancel={() => setAsking(null)} onConfirm={() => { const a = asking; setAsking(null); a?.ok(); }} />
    </ScrollView>
  );
}

export function Payslips({ me }: { me: Me }) {
  const content = useContentStyle();
  const colors = useColors();
  const { data, error, loading, reload } = useLoad<MyPayslip[]>(api.payslips, []);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const open = async (m: MyPayslip) => {
    setBusy(m.month); setErr("");
    try {
      await ensureFresh();
      const file = new File(Paths.cache, `payslip-${m.month}.pdf`);
      await File.downloadFileAsync(`${API_BASE}/api/payroll/runs/${m.month}/payslips/${me.member_id}.pdf`, file, { headers: authHeader(), idempotent: true });
      if (await Sharing.isAvailableAsync()) await Sharing.shareAsync(file.uri, { mimeType: "application/pdf", dialogTitle: `Payslip ${m.month}` });
      else setErr("This device cannot open PDF files from here.");
    } catch (e) { setErr(e instanceof ApiError ? e.message : "Could not download the payslip."); } finally { setBusy(""); }
  };
  return (
    <FlatList contentContainerStyle={content} data={data} keyExtractor={(p) => p.month} refreshControl={<RefreshControl refreshing={loading} onRefresh={reload} />}
      ListHeaderComponent={<ErrorText message={err || error} />}
      ListEmptyComponent={loading ? undefined : <Muted>No payslips yet. They appear here once your company finalises a month.</Muted>}
      renderItem={({ item }) => (
        <Card>
          <Row><Text style={{ fontWeight: "700", fontSize: 16 }}>{item.month}</Text><Text style={{ fontWeight: "700" }}>INR {inr(item.net_pay)}</Text></Row>
          <Muted>{item.payable_days} payable days</Muted>
          <Button label="Open payslip PDF" kind="ghost" busy={busy === item.month} onPress={() => open(item)} />
        </Card>
      )} />
  );
}

export function Notices({ onRead }: { onRead: () => void }) {
  const content = useContentStyle();
  const colors = useColors();
  const { data, error, loading, reload } = useLoad(api.notices, { unread: 0, items: [] as Notice[] });
  useEffect(() => { if (data.unread > 0) api.readAll().then(onRead).catch(() => undefined); }, [data.unread, onRead]);
  return (
    <FlatList contentContainerStyle={content} data={data.items} keyExtractor={(n) => n.id} refreshControl={<RefreshControl refreshing={loading} onRefresh={reload} />}
      ListHeaderComponent={<ErrorText message={error} />} ListEmptyComponent={loading ? undefined : <Muted>Nothing new.</Muted>}
      renderItem={({ item }) => (
        <Card><Text style={{ fontWeight: item.read ? "400" : "700" }}>{item.message}</Text><Muted>{new Date(item.created_at).toLocaleString()}</Muted></Card>
      )} />
  );
}


/** Everything waiting for this person to decide: leave requests and attendance corrections, in one list. */
export function Approvals({ onChanged }: { onChanged: () => void }) {
  const content = useContentStyle();
  const { data, error, loading, reload } = useLoad(async () => {
    const [leave, corr] = await Promise.all([api.teamLeave().catch(() => [] as LeaveRequest[]), api.corrections().catch(() => [] as Correction[])]);
    return { leave, corr: corr.filter((c) => c.can_approve) };
  }, { leave: [] as LeaveRequest[], corr: [] as Correction[] });
  const [err, setErr] = useState("");
  const [rejecting, setRejecting] = useState("");
  const [note, setNote] = useState("");
  const done = async (fn: () => Promise<unknown>) => { setErr(""); try { await fn(); setRejecting(""); setNote(""); await reload(); onChanged(); } catch (e) { setErr(msg(e)); } };
  const Decide = ({ id, approve, reject }: { id: string; approve: () => Promise<unknown>; reject: (n: string) => Promise<unknown> }) => rejecting === id ? (
    <View>
      <TextInput label="Why is it not approved? (required)" value={note} onChangeText={setNote} />
      <Row><Button label="Send" kind="danger" disabled={!note.trim()} onPress={() => done(() => reject(note.trim()))} /><Button label="Back" kind="ghost" onPress={() => setRejecting("")} /></Row>
    </View>
  ) : (
    <Row><Button label="Approve" onPress={() => done(approve)} /><Button label="Reject" kind="ghost" onPress={() => { setRejecting(id); setNote(""); }} /></Row>
  );
  const empty = !loading && data.leave.length === 0 && data.corr.length === 0;
  return (
    <ScrollView contentContainerStyle={content} keyboardShouldPersistTaps="handled" refreshControl={<RefreshControl refreshing={loading} onRefresh={reload} />}>
      <ErrorText message={err || error} />
      {empty && <Muted>Nothing is waiting for you.</Muted>}
      {data.corr.map((c) => (
        <Card key={c.id} title={`${c.member.name} · attendance on ${dayLabel(c.date)}`}>
          <Row><Muted>Captured by the system</Muted><Muted>Edited by the employee</Muted></Row>
          <Row><Text>{c.system.exists ? `${c.system.check_in ?? "–"} to ${c.system.check_out ?? "–"}` : "No record"}</Text><Text style={{ fontWeight: "700" }}>{c.edited.check_in} to {c.edited.check_out}</Text></Row>
          <Row><Muted>{c.system.worked_minutes == null ? "" : minutesText(c.system.worked_minutes)}</Muted><Muted>{minutesText(c.edited.worked_minutes)} · breaks {minutesText(c.edited.break_minutes)}</Muted></Row>
          <Muted>Reason: {c.reason}</Muted>
          <Decide id={c.id} approve={() => api.approveCorrection(c.id)} reject={(n) => api.rejectCorrection(c.id, n)} />
        </Card>
      ))}
      {data.leave.map((r) => (
        <Card key={r.id} title={`${r.member.name} · ${r.leave_type.name}`}>
          <Muted>{r.start_date}{r.end_date !== r.start_date ? ` to ${r.end_date}` : ""} · {r.days} day(s){r.reason ? ` · ${r.reason}` : ""}</Muted>
          <Decide id={r.id} approve={() => api.approve(r.id)} reject={(n) => api.reject(r.id, n)} />
        </Card>
      ))}
    </ScrollView>
  );
}

export function Holidays() {
  const content = useContentStyle();
  const year = new Date().getFullYear();
  const today = new Date().toISOString().slice(0, 10);
  const { data, error, loading, reload } = useLoad<Holiday[]>(() => api.holidays(year), []);
  const upcoming = data.filter((h) => h.date >= today);
  return (
    <FlatList contentContainerStyle={content} data={upcoming} keyExtractor={(h) => h.id} refreshControl={<RefreshControl refreshing={loading} onRefresh={reload} />}
      ListHeaderComponent={<ErrorText message={error} />} ListEmptyComponent={loading ? undefined : <Muted>No more holidays this year.</Muted>}
      renderItem={({ item }) => <Row><Text style={{ fontWeight: "600" }}>{item.name}</Text><Muted>{item.weekday.slice(0, 3)} {item.date}</Muted></Row>} />
  );
}
