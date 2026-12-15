import { useCallback, useEffect, useState } from "react";
import { Alert, FlatList, RefreshControl, ScrollView, Text, TextInput, View } from "react-native";
import { File, Paths } from "expo-file-system";
import * as Sharing from "expo-sharing";
import { API_BASE } from "./config";
import { api, ApiError, authHeader, Balance, LeaveRequest, LeaveType, Me, MyPayslip, Notice, Today } from "./api";
import { Button, Card, ErrorText, hhmm, inr, Muted, Row, useColors, useContentStyle } from "./ui";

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

export function Home({ me }: { me: Me }) {
  const content = useContentStyle();
  const colors = useColors();
  const { data: today, error, loading, reload } = useLoad<Today | null>(api.today, null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const r = today?.record;
  const act = async (fn: () => Promise<unknown>) => { setBusy(true); setErr(""); try { await fn(); await reload(); } catch (e) { setErr(msg(e)); } finally { setBusy(false); } };
  return (
    <ScrollView contentContainerStyle={content} refreshControl={<RefreshControl refreshing={loading} onRefresh={reload} />}>
      <Text style={{ fontSize: 22, fontWeight: "700", color: colors.ink, marginBottom: 12 }}>Hello, {me.name.split(" ")[0] || "there"}</Text>
      <Card title="Today">
        {today ? (
          <>
            <Muted>{today.date}{today.kind === "weekly_off" ? " · Weekly off" : today.kind === "holiday" ? ` · Holiday: ${today.holiday_name}` : ""}</Muted>
            <Text style={{ fontSize: 16, marginVertical: 8 }}>
              {r ? `Checked in ${hhmm(r.check_in)}${r.check_out ? `, out ${hhmm(r.check_out)}` : ""}${r.status === "half_day" ? " · Half day" : ""}` : "Not checked in yet"}
            </Text>
            {today.kind === "working" && !r?.check_in && <Button label="Check in" busy={busy} onPress={() => act(api.checkIn)} />}
            {today.kind === "working" && r?.check_in && !r.check_out && <Button label="Check out" busy={busy} onPress={() => act(api.checkOut)} />}
          </>
        ) : loading ? null : <Muted>Pull down to try again.</Muted>}
        <ErrorText message={err || error} />
      </Card>
    </ScrollView>
  );
}

function statusColor(c: ReturnType<typeof useColors>, s: string) { return s === "approved" ? c.ok : s === "pending" ? c.warn : c.danger; }

function AskLeave({ types, onDone }: { types: LeaveType[]; onDone: () => void }) {
  const colors = useColors();
  const input = { minHeight: 44, borderWidth: 1, borderColor: colors.line, borderRadius: 8, padding: 10, marginBottom: 8, backgroundColor: colors.surface, color: colors.ink, fontSize: 16 } as const;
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
      <View style={{ flexDirection: "row", gap: 8, marginBottom: 8 }}>
        {types.map((t) => <Button key={t.id} label={t.name} kind={typeId === t.id ? "primary" : "ghost"} onPress={() => setTypeId(t.id)} />)}
      </View>
      <Muted>From (YYYY-MM-DD)</Muted>
      <TextInput value={from} onChangeText={setFrom} autoCapitalize="none" style={input} accessibilityLabel="From date" />
      {!half && <><Muted>To (YYYY-MM-DD)</Muted><TextInput value={to} onChangeText={setTo} autoCapitalize="none" style={input} accessibilityLabel="To date" /></>}
      <Button label={half ? "Half day: on" : "Half day: off"} kind="ghost" onPress={() => setHalf(!half)} />
      <Muted>Reason (optional)</Muted>
      <TextInput value={reason} onChangeText={setReason} maxLength={500} style={input} accessibilityLabel="Reason" />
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
  const confirm = (title: string, ok: () => void) => Alert.alert(title, undefined, [{ text: "No" }, { text: "Yes", onPress: ok }]);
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
