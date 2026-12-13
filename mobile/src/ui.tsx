import { ReactNode } from "react";
import { ActivityIndicator, Pressable, StyleSheet, Text, View } from "react-native";

export const colors = { brand: "#2563eb", ink: "#0f172a", muted: "#64748b", line: "#e2e8f0", bg: "#f8fafc", danger: "#b91c1c", ok: "#15803d", warn: "#b45309" };

export function Card({ title, children }: { title?: string; children: ReactNode }) {
  return <View style={s.card}>{title ? <Text style={s.cardTitle}>{title}</Text> : null}{children}</View>;
}
export function Button({ label, onPress, kind = "primary", busy, disabled }: { label: string; onPress: () => void; kind?: "primary" | "ghost" | "danger"; busy?: boolean; disabled?: boolean }) {
  const off = busy || disabled;
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={label} disabled={off} onPress={onPress}
      style={[s.btn, kind === "primary" && { backgroundColor: colors.brand }, kind === "danger" && { backgroundColor: colors.danger }, kind === "ghost" && s.ghost, off && { opacity: 0.5 }]}>
      {busy ? <ActivityIndicator color={kind === "ghost" ? colors.brand : "#fff"} /> : <Text style={[s.btnText, kind === "ghost" && { color: colors.brand }]}>{label}</Text>}
    </Pressable>
  );
}
export const ErrorText = ({ message }: { message: string }) => (message ? <Text accessibilityRole="alert" style={{ color: colors.danger, marginVertical: 6 }}>{message}</Text> : null);
export const Muted = ({ children }: { children: ReactNode }) => <Text style={{ color: colors.muted }}>{children}</Text>;
export const Row = ({ children }: { children: ReactNode }) => <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", paddingVertical: 6, gap: 8 }}>{children}</View>;
export const inr = (x: number) => x.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
export const hhmm = (iso: string | null) => (iso ? new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "");

const s = StyleSheet.create({
  card: { backgroundColor: "#fff", borderRadius: 12, padding: 16, marginBottom: 12, borderWidth: 1, borderColor: colors.line },
  cardTitle: { fontSize: 16, fontWeight: "700", color: colors.ink, marginBottom: 8 },
  btn: { minHeight: 44, borderRadius: 10, alignItems: "center", justifyContent: "center", paddingHorizontal: 16 },
  ghost: { borderWidth: 1, borderColor: colors.brand, backgroundColor: "#fff" },
  btnText: { color: "#fff", fontWeight: "600", fontSize: 15 },
});
