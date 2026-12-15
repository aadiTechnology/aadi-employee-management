import { StatusBar } from "expo-status-bar";
import { useCallback, useEffect, useState } from "react";
import { ActivityIndicator, Pressable, SafeAreaView, Text, View } from "react-native";
import * as Notifications from "expo-notifications";
import { api, ApiError, clearToken, loadToken, Me, whenExpired } from "./src/api";
import { signIn } from "./src/auth";
import { registerForPush, unregisterPush } from "./src/push";
import { Home, Leave, Notices, Payslips } from "./src/screens";
import { AadiMobileProvider } from "@aadi/mobile-ui";
import { resolve, type UiConfig } from "@aadi/theme-engine";
import { Button, ErrorText, Muted, useColors } from "./src/ui";

type Tab = "home" | "leave" | "payslips" | "notices";

/** The app inside the Aadi UI kit: the company's configuration (fetched after sign-in) is the tenant layer. */
export default function App() {
  const [tenantUi, setTenantUi] = useState<UiConfig>({});
  const { config } = resolve({ tenant: tenantUi });
  return <AadiMobileProvider config={config}><Main onSignedIn={() => api.uiConfig().then((r) => setTenantUi(r.config)).catch(() => undefined)} /></AadiMobileProvider>;
}

function Main({ onSignedIn }: { onSignedIn: () => void }) {
  const colors = useColors();
  const [me, setMe] = useState<Me | null>(null);
  const [booting, setBooting] = useState(true);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [tab, setTab] = useState<Tab>("home");
  const [unread, setUnread] = useState(0);

  const refreshUnread = useCallback(() => { api.notices().then((n) => setUnread(n.unread)).catch(() => undefined); }, []);

  useEffect(() => {
    whenExpired(() => setMe(null));
    (async () => {
      try { if (await loadToken()) setMe(await api.me()); } catch { /* signed out */ } finally { setBooting(false); }
    })();
  }, []);

  useEffect(() => {
    if (!me) return;
    onSignedIn();
    registerForPush();
    refreshUnread();
    const sub = Notifications.addNotificationResponseReceivedListener((r) => {
      const kind = String(r.notification.request.content.data?.kind ?? "");
      setTab(kind.startsWith("payroll") || kind.startsWith("payslip") ? "payslips" : kind.startsWith("leave") ? "leave" : "notices");
    });
    return () => sub.remove();
  }, [me, refreshUnread]); // eslint-disable-line react-hooks/exhaustive-deps

  const login = async () => {
    setBusy(true); setErr("");
    try { await signIn(); setMe(await api.me()); } catch (e) { setErr(e instanceof ApiError ? e.message : "Sign-in failed. Try again."); } finally { setBusy(false); }
  };
  const logout = async () => { await unregisterPush(); await clearToken(); setMe(null); setTab("home"); };

  if (booting) return <View style={{ flex: 1, justifyContent: "center" }}><ActivityIndicator /></View>;
  if (!me) {
    return (
      <SafeAreaView style={{ flex: 1, backgroundColor: colors.background, justifyContent: "center", padding: 24 }}>
        <Text style={{ fontSize: 28, fontWeight: "800", color: colors.ink }}>Aadi Employees</Text>
        <Muted>Attendance, leave and payslips.</Muted>
        <View style={{ height: 24 }} />
        <ErrorText message={err} />
        <Button label="Sign in with Aadi Identity" busy={busy} onPress={login} />
        <StatusBar style="auto" />
      </SafeAreaView>
    );
  }
  const tabs: { id: Tab; label: string; show: boolean }[] = [
    { id: "home", label: "Today", show: true },
    { id: "leave", label: "Leave", show: me.caps.some((c) => c.startsWith("leave.")) },
    { id: "payslips", label: "Payslips", show: me.caps.some((c) => c.startsWith("payroll.view")) },
    { id: "notices", label: unread ? `Notices (${unread})` : "Notices", show: true },
  ];
  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: colors.background }}>
      <View style={{ flex: 1 }}>
        {tab === "home" && <Home me={me} />}
        {tab === "leave" && <Leave me={me} />}
        {tab === "payslips" && <Payslips me={me} />}
        {tab === "notices" && <Notices onRead={() => setUnread(0)} />}
      </View>
      <View style={{ flexDirection: "row", borderTopWidth: 1, borderColor: colors.line, backgroundColor: colors.surface }}>
        {tabs.filter((t) => t.show).map((t) => (
          <Pressable key={t.id} accessibilityRole="tab" accessibilityState={{ selected: tab === t.id }} onPress={() => setTab(t.id)} style={{ flex: 1, padding: 14, alignItems: "center" }}>
            <Text style={{ color: tab === t.id ? colors.primary : colors.muted, fontWeight: "600" }}>{t.label}</Text>
          </Pressable>
        ))}
        <Pressable accessibilityRole="button" onPress={logout} style={{ padding: 14 }}><Text style={{ color: colors.muted }}>Sign out</Text></Pressable>
      </View>
      <StatusBar style="auto" />
    </SafeAreaView>
  );
}
