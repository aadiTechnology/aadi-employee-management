import { StatusBar } from "expo-status-bar";
import { useCallback, useEffect, useRef, useState } from "react";
import { ActivityIndicator, Image, Linking, Platform, Pressable, SafeAreaView, ScrollView, StatusBar as RNStatusBar, View } from "react-native";
import * as Notifications from "expo-notifications";
import { api, ApiError, Me } from "./src/api";
import { IDENTITY_URL } from "./src/config";
import { loadSession, signIn, signOut, whenSignedOut } from "./src/session";
import { registerForPush, unregisterPush } from "./src/push";
import { Approvals, Holidays, Home, Leave, Notices, Payslips } from "./src/screens";
import { AadiMobileProvider } from "@aadi/mobile-ui";
import { resolve, type UiConfig } from "@aadi/theme-engine";
import { Button, ErrorText, Muted, Text, TextInput, useColors } from "./src/ui";
import { AnimatedScreen, SplashOverlay, TabIndicator } from "./src/motion";

/** Salary and payslips are not shown anywhere for now. The screen and the server stay, so turning this on brings them back. */
const SHOW_SALARY = false;
/** Space above the top bar so the phone's clock and icons (the system status bar) do not sit on top of it. */
const TOP_INSET = Platform.OS === "android" ? (RNStatusBar.currentHeight ?? 24) + 6 : 0;
const LOGO = require("./assets/aadi-technology-logo.png");

type Tab = "home" | "approvals" | "leave" | "holidays" | "account" | "notices" | "payslips";

/** The suite's product modules. Each product says when a person has it and which tabs it adds; the shell adds sign-in, the bell and the profile.
 *  Employee Management is the first module; the next product registers here the same way. */
const canApprove = (me: Me) => me.caps.some((c) => c.startsWith("leave.approve") || c.startsWith("attendance.approve"));

/** The app inside the Aadi UI kit: the company's configuration (fetched after sign-in) is the tenant layer. */
export default function App() {
  const [tenantUi, setTenantUi] = useState<UiConfig>({});
  const [booted, setBooted] = useState(false);
  const { config } = resolve({ tenant: tenantUi });
  return (
    <AadiMobileProvider config={config}>
      <Main onSignedIn={() => api.uiConfig().then((r) => setTenantUi(r.config)).catch(() => undefined)} onBooted={() => setBooted(true)} />
      <SplashOverlay ready={booted} />
    </AadiMobileProvider>
  );
}

function Main({ onSignedIn, onBooted }: { onSignedIn: () => void; onBooted: () => void }) {
  const colors = useColors();
  const [me, setMe] = useState<Me | null>(null);
  const [booting, setBooting] = useState(true);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [tab, setTab] = useState<Tab>("home");
  const [unread, setUnread] = useState(0);
  const [waiting, setWaiting] = useState(0);

  const refreshUnread = useCallback(() => { api.notices().then((n) => setUnread(n.unread)).catch(() => undefined); }, []);
  const refreshWaiting = useCallback((m: Me | null) => {
    if (!m || !canApprove(m)) { setWaiting(0); return; }
    Promise.all([api.teamLeave().catch(() => []), api.corrections().catch(() => [])]).then(([l, c]) => setWaiting(l.length + c.filter((x) => x.can_approve).length));
  }, []);

  useEffect(() => {
    whenSignedOut(() => setMe(null));
    (async () => {
      try { if (await loadSession()) setMe(await api.me()); } catch { /* signed out, or offline: the sign-in screen shows */ } finally { setBooting(false); onBooted(); }
    })();
  }, []);

  useEffect(() => {
    if (!me) return;
    onSignedIn();
    registerForPush();
    refreshUnread();
    refreshWaiting(me);
    const sub = Notifications.addNotificationResponseReceivedListener((r) => {
      const kind = String(r.notification.request.content.data?.kind ?? "");
      refreshWaiting(me); refreshUnread();
      setTab(SHOW_SALARY && (kind.startsWith("payroll") || kind.startsWith("payslip")) ? "payslips" : kind.endsWith("requested") ? "approvals" : kind.startsWith("leave") ? "leave" : "notices");
    });
    return () => sub.remove();
  }, [me, refreshUnread, refreshWaiting]); // eslint-disable-line react-hooks/exhaustive-deps

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [companies, setCompanies] = useState<{ tenant_id: string; name: string }[] | null>(null);
  const login = async (tenantId = "") => {
    setBusy(true); setErr("");
    try {
      const r = await signIn(email, password, tenantId);
      if (!r.done) { setCompanies(r.choose); return; }
      setPassword(""); setCompanies(null); setMe(await api.me());
    } catch (e) { setErr(e instanceof ApiError ? e.message : "Sign-in failed. Try again."); } finally { setBusy(false); }
  };
  const logout = async () => { await unregisterPush(); await signOut(); setMe(null); setTab("home"); setWaiting(0); setUnread(0); setEmail(""); setPassword(""); setCompanies(null); };

  // Hooks stay above the early returns below: their number must not change between the login screen and the signed-in screen.
  const prev = useRef<Tab>("home");
  useEffect(() => { prev.current = tab; }, [tab]);
  const [barWidth, setBarWidth] = useState(0);
  if (booting) return <View style={{ flex: 1, backgroundColor: "#ffffff" }} />;
  if (!me) {
    return (
      <SafeAreaView style={{ flex: 1, backgroundColor: colors.background, paddingTop: TOP_INSET }}>
        <ScrollView contentContainerStyle={{ flexGrow: 1, justifyContent: "center", padding: 24 }} keyboardShouldPersistTaps="handled">
          <Text style={{ fontSize: 28, fontWeight: "800", color: colors.ink }}>Aadi</Text>
          <Muted>Your work, in one place.</Muted>
          <View style={{ height: 24 }} />
          {companies ? (
            <>
              <Text style={{ fontWeight: "700", marginBottom: 8 }}>Which company?</Text>
              {companies.map((c) => <View key={c.tenant_id} style={{ marginBottom: 8 }}><Button label={c.name} busy={busy} onPress={() => login(c.tenant_id)} /></View>)}
              <Button label="Back" kind="ghost" onPress={() => { setCompanies(null); setPassword(""); }} />
            </>
          ) : (
            <>
              <TextInput label="Email" value={email} onChangeText={setEmail} keyboardType="email-address" />
              <TextInput label="Password" value={password} onChangeText={setPassword} secureTextEntry />
              <ErrorText message={err} />
              <Button label="Sign in" busy={busy} disabled={!email.trim() || !password} onPress={() => login()} />
              <View style={{ height: 8 }} />
              <Button label="Forgot password?" kind="ghost" onPress={() => Linking.openURL(`${IDENTITY_URL}/forgot`)} />
            </>
          )}
        </ScrollView>
        <StatusBar style="auto" />
      </SafeAreaView>
    );
  }
  const tabs: { id: Tab; label: string; show: boolean }[] = [
    { id: "home", label: "Today", show: true },
    { id: "approvals", label: waiting ? `Approvals (${waiting})` : "Approvals", show: canApprove(me) },
    { id: "leave", label: "Leave", show: me.caps.some((c) => c.startsWith("leave.")) },
    { id: "holidays", label: "Holidays", show: true },
  ];
  const ORDER: Tab[] = ["home", "approvals", "leave", "holidays"];
  const depth = (t: Tab) => (ORDER.includes(t) ? ORDER.indexOf(t) : 10);  // screens outside the tab bar sit "deeper": they arrive from the right, and Back returns from the left
  const dir = Math.sign(depth(tab) - depth(prev.current)) || 1;
  const go = (t: Tab) => { setTab(t); refreshWaiting(me); };
  const title: Record<Tab, string> = { home: "Today", approvals: "Approvals", leave: "Leave", holidays: "Holidays", account: "Account", notices: "Notices", payslips: "Payslips" };
  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: colors.background }}>
      <View style={{ flexDirection: "row", alignItems: "center", paddingHorizontal: 14, paddingBottom: 10, paddingTop: TOP_INSET + 10, borderBottomWidth: 1, borderColor: colors.line, backgroundColor: colors.surface }}>
        {(tab === "payslips" || tab === "account" || tab === "notices") && <Pressable accessibilityRole="button" accessibilityLabel="Back" onPress={() => go(tab === "payslips" ? "account" : "home")} style={{ paddingRight: 12 }}><Text style={{ color: colors.primary, fontWeight: "700" }}>Back</Text></Pressable>}
        <Image source={LOGO} accessibilityLabel="Aadi Technology" resizeMode="contain" style={{ width: 52, height: 33, marginRight: 10 }} />
        <Text accessibilityRole="header" style={{ flex: 1, fontSize: 18, fontWeight: "700" }}>{title[tab]}</Text>
        <Pressable accessibilityRole="button" accessibilityLabel={unread ? `Notices, ${unread} unread` : "Notices"} onPress={() => go("notices")}>
          <Text style={{ color: unread ? colors.primary : colors.muted, fontWeight: "700" }}>{unread ? `Notices (${unread})` : "Notices"}</Text>
        </Pressable>
        <Pressable accessibilityRole="button" accessibilityLabel="Account" onPress={() => go("account")} style={{ marginLeft: 14, width: 32, height: 32, borderRadius: 16, backgroundColor: colors.primary, alignItems: "center", justifyContent: "center" }}>
          <Text style={{ color: "#fff", fontWeight: "700" }}>{(me.name || me.email).charAt(0).toUpperCase()}</Text>
        </Pressable>
      </View>
      <AnimatedScreen screenKey={tab} dir={dir}>
        {tab === "home" && <Home me={me} waiting={waiting} onGo={go} />}
        {tab === "approvals" && <Approvals onChanged={() => refreshWaiting(me)} />}
        {tab === "leave" && <Leave me={me} />}
        {tab === "payslips" && <Payslips me={me} />}
        {tab === "holidays" && <Holidays />}
        {tab === "notices" && <Notices onRead={() => setUnread(0)} />}
        {tab === "account" && (
          <View style={{ padding: 16 }}>
            <Text style={{ fontSize: 18, fontWeight: "700" }}>{me.name}</Text>
            <Muted>{me.email}</Muted>
            <View style={{ height: 16 }} />
            {SHOW_SALARY && me.caps.some((c) => c.startsWith("payroll.view")) && <Button label="Payslips" kind="ghost" onPress={() => go("payslips")} />}
            <View style={{ height: 24 }} />
            <Button label="Sign out" kind="ghost" onPress={logout} />
          </View>
        )}
      </AnimatedScreen>
      <View onLayout={(e) => setBarWidth(e.nativeEvent.layout.width)} style={{ flexDirection: "row", borderTopWidth: 1, borderColor: colors.line, backgroundColor: colors.surface }}>
        <TabIndicator index={tabs.filter((t) => t.show).findIndex((t) => t.id === tab)} count={tabs.filter((t) => t.show).length} width={barWidth} />
        {tabs.filter((t) => t.show).map((t) => {
          const on = tab === t.id;
          return (
            <Pressable key={t.id} accessibilityRole="tab" accessibilityState={{ selected: on }} onPress={() => go(t.id)} style={{ flex: 1, padding: 14, alignItems: "center" }}>
              <Text style={{ color: on ? colors.primary : colors.muted, fontWeight: "600" }}>{t.label}</Text>
            </Pressable>
          );
        })}
      </View>
      <StatusBar style="auto" />
    </SafeAreaView>
  );
}
