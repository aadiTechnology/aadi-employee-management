import { useState, type ReactNode } from "react";
import { ActivityIndicator, KeyboardAvoidingView, Modal, Platform, Pressable, SafeAreaView, ScrollView, StyleSheet, Text, TextInput as RnTextInput, View, useWindowDimensions } from "react-native";
import { useAadiMobile } from "./AadiMobileProvider";
import { layoutFor } from "./theme";

// ---- Layout ----------------------------------------------------------------------------------------------------------------------
/** The screen frame: safe areas, keyboard avoidance, scrolling, and a readable column on tablets and in landscape (width follows layout.contentWidth). */
export function ScreenContainer({ children, scroll = true, centered = false }: { children: ReactNode; scroll?: boolean; centered?: boolean }) {
  const { theme, config } = useAadiMobile();
  const { width, height } = useWindowDimensions();
  const l = layoutFor(width, height, config.layout?.contentWidth);
  const inner = { width: "100%" as const, maxWidth: l.maxWidth, alignSelf: "center" as const, padding: l.padding, flexGrow: 1, ...(centered ? { justifyContent: "center" as const } : null) };
  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: theme.colors.background }}>
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === "ios" ? "padding" : undefined}>
        {scroll ? <ScrollView contentContainerStyle={inner} keyboardShouldPersistTaps="handled">{children}</ScrollView> : <View style={[inner, { flex: 1 }]}>{children}</View>}
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

export function Card({ title, children }: { title?: string; children: ReactNode }) {
  const { theme } = useAadiMobile();
  return (
    <View style={[s.card, { backgroundColor: theme.colors.surface, borderColor: theme.colors.line, borderRadius: theme.radius + 4 }]}>
      {title ? <Text accessibilityRole="header" style={[s.cardTitle, { color: theme.colors.ink }]}>{title}</Text> : null}
      {children}
    </View>
  );
}

export function Caption({ children }: { children: ReactNode }) {
  const { theme } = useAadiMobile();
  return <Text style={{ color: theme.colors.muted }}>{children}</Text>;
}

/** A label and a value on one line; the value wraps instead of running off the screen. */
export function Row({ children }: { children: ReactNode }) {
  return <View style={s.row}>{children}</View>;
}

export function ListItem({ title, subtitle, trailing, onPress }: { title: string; subtitle?: string; trailing?: ReactNode; onPress?: () => void }) {
  const { theme } = useAadiMobile();
  const body = (
    <View style={[s.listItem, { borderColor: theme.colors.line }]}>
      <View style={{ flex: 1, flexShrink: 1 }}>
        <Text style={{ color: theme.colors.ink, fontSize: 16, fontWeight: "600" }}>{title}</Text>
        {subtitle ? <Text style={{ color: theme.colors.muted }}>{subtitle}</Text> : null}
      </View>
      {trailing}
    </View>
  );
  return onPress ? <Pressable accessibilityRole="button" accessibilityLabel={title} onPress={onPress}>{body}</Pressable> : body;
}

// ---- Buttons ---------------------------------------------------------------------------------------------------------------------
interface ButtonProps { label: string; onPress: () => void; busy?: boolean; disabled?: boolean; danger?: boolean }

function BaseButton({ label, onPress, busy, disabled, danger, secondary }: ButtonProps & { secondary?: boolean }) {
  const { theme } = useAadiMobile();
  const off = !!busy || !!disabled;
  const fg = secondary ? (danger ? theme.colors.danger : theme.colors.primary) : theme.colors.onPrimary;
  const bg = secondary ? theme.colors.surface : danger ? theme.colors.danger : theme.colors.primary;
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={label} accessibilityState={{ disabled: off, busy: !!busy }} disabled={off} onPress={onPress}
      style={[s.btn, { minHeight: theme.button.minHeight, borderRadius: theme.button.radius, backgroundColor: bg, opacity: off ? 0.5 : 1 }, secondary && { borderWidth: 1, borderColor: fg }]}>
      {busy ? <ActivityIndicator color={fg} /> : <Text style={{ color: fg, fontWeight: "600", fontSize: 15, textAlign: "center" }}>{label}</Text>}
    </Pressable>
  );
}
/** Size and shape come from the tenant's configuration (components.Button). */
export const PrimaryButton = (p: ButtonProps) => <BaseButton {...p} />;
export const SecondaryButton = (p: ButtonProps) => <BaseButton {...p} secondary />;

// ---- Form fields -----------------------------------------------------------------------------------------------------------------
export function TextInput({ label, value, onChangeText, error, secureTextEntry, keyboardType, placeholder, multiline, editable = true }: {
  label: string; value: string; onChangeText: (v: string) => void; error?: string; secureTextEntry?: boolean; placeholder?: string; multiline?: boolean; editable?: boolean;
  keyboardType?: "default" | "email-address" | "numeric" | "phone-pad";
}) {
  const { theme } = useAadiMobile();
  return (
    <View style={{ marginBottom: 12 }}>
      <Text style={{ color: theme.colors.muted, marginBottom: 4 }}>{label}</Text>
      <RnTextInput accessibilityLabel={label} value={value} onChangeText={onChangeText} secureTextEntry={secureTextEntry} keyboardType={keyboardType} placeholder={placeholder}
        placeholderTextColor={theme.colors.muted} multiline={multiline} editable={editable}
        style={{ minHeight: 44, borderWidth: 1, borderColor: error ? theme.colors.danger : theme.colors.line, borderRadius: theme.radius, paddingHorizontal: 12, paddingVertical: 8, color: theme.colors.ink, backgroundColor: theme.colors.surface, fontSize: 16 }} />
      {error ? <Text accessibilityRole="alert" style={{ color: theme.colors.danger, marginTop: 4 }}>{error}</Text> : null}
    </View>
  );
}

// ---- Feedback --------------------------------------------------------------------------------------------------------------------
export function Alert({ message, severity = "error" }: { message: string; severity?: "error" | "success" | "warning" }) {
  const { theme } = useAadiMobile();
  if (!message) return null;
  const color = severity === "error" ? theme.colors.danger : severity === "success" ? theme.colors.ok : theme.colors.warn;
  return <Text accessibilityRole="alert" style={{ color, marginVertical: 6 }}>{message}</Text>;
}

export function LoadingIndicator({ label = "Loading" }: { label?: string }) {
  const { theme } = useAadiMobile();
  return <View accessibilityRole="progressbar" accessibilityLabel={label} style={{ paddingVertical: 24, alignItems: "center" }}><ActivityIndicator color={theme.colors.primary} /></View>;
}

export function EmptyState({ title, description, action }: { title: string; description?: string; action?: ReactNode }) {
  const { theme } = useAadiMobile();
  return (
    <View style={{ alignItems: "center", paddingVertical: 32, gap: 8 }}>
      <Text style={{ color: theme.colors.ink, fontSize: 17, fontWeight: "600", textAlign: "center" }}>{title}</Text>
      {description ? <Text style={{ color: theme.colors.muted, textAlign: "center" }}>{description}</Text> : null}
      {action}
    </View>
  );
}

export function ConfirmDialog({ visible, title, message, confirmLabel = "Confirm", cancelLabel = "Cancel", danger, onConfirm, onCancel }: {
  visible: boolean; title: string; message: string; confirmLabel?: string; cancelLabel?: string; danger?: boolean; onConfirm: () => void; onCancel: () => void;
}) {
  const { theme } = useAadiMobile();
  return (
    <Modal visible={visible} transparent animationType="fade" onRequestClose={onCancel} supportedOrientations={["portrait", "landscape"]}>
      <View style={s.scrim}>
        <View accessibilityViewIsModal style={[s.dialog, { backgroundColor: theme.colors.surface, borderRadius: theme.radius + 4 }]}>
          <Text accessibilityRole="header" style={{ color: theme.colors.ink, fontSize: 18, fontWeight: "700", marginBottom: 8 }}>{title}</Text>
          <Text style={{ color: theme.colors.ink, marginBottom: 16 }}>{message}</Text>
          <View style={{ gap: 8 }}>
            <PrimaryButton label={confirmLabel} danger={danger} onPress={onConfirm} />
            <SecondaryButton label={cancelLabel} onPress={onCancel} />
          </View>
        </View>
      </View>
    </Modal>
  );
}

/** A choice from a short list (a bottom-sheet style picker is planned; this keeps every option visible and tappable). */
export function Select({ label, value, options, onChange }: { label: string; value: string; options: { value: string; label: string }[]; onChange: (v: string) => void }) {
  const { theme } = useAadiMobile();
  const [open, setOpen] = useState(false);
  const current = options.find((o) => o.value === value)?.label ?? "Choose";
  return (
    <View style={{ marginBottom: 12 }}>
      <Text style={{ color: theme.colors.muted, marginBottom: 4 }}>{label}</Text>
      <Pressable accessibilityRole="button" accessibilityLabel={`${label}: ${current}`} accessibilityState={{ expanded: open }} onPress={() => setOpen(!open)}
        style={{ minHeight: 44, borderWidth: 1, borderColor: theme.colors.line, borderRadius: theme.radius, paddingHorizontal: 12, justifyContent: "center", backgroundColor: theme.colors.surface }}>
        <Text style={{ color: theme.colors.ink }}>{current}</Text>
      </Pressable>
      {open && options.map((o) => (
        <Pressable key={o.value} accessibilityRole="menuitem" accessibilityState={{ selected: o.value === value }} onPress={() => { onChange(o.value); setOpen(false); }}
          style={{ minHeight: 44, justifyContent: "center", paddingHorizontal: 12 }}>
          <Text style={{ color: o.value === value ? theme.colors.primary : theme.colors.ink }}>{o.label}</Text>
        </Pressable>
      ))}
    </View>
  );
}

const s = StyleSheet.create({
  card: { padding: 16, marginBottom: 12, borderWidth: 1 },
  cardTitle: { fontSize: 16, fontWeight: "700", marginBottom: 8 },
  row: { flexDirection: "row", justifyContent: "space-between", alignItems: "center", paddingVertical: 6, gap: 8, flexWrap: "wrap" },
  listItem: { flexDirection: "row", alignItems: "center", gap: 12, paddingVertical: 12, borderBottomWidth: StyleSheet.hairlineWidth, minHeight: 56 },
  btn: { alignItems: "center", justifyContent: "center", paddingHorizontal: 16 },
  scrim: { flex: 1, backgroundColor: "rgba(0,0,0,0.45)", justifyContent: "center", alignItems: "center", padding: 16 },
  dialog: { width: "100%", maxWidth: 420, padding: 20 },
});
