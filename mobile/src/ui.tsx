// Employee Management's small helpers on top of the Aadi mobile UI kit (src/aadi-ui, vendored). Components and the look come from the kit and the company's configuration.
import type { ReactNode } from "react";
import { Text as RnText, useWindowDimensions, type TextProps } from "react-native";
import { Alert, Caption, layoutFor, PrimaryButton, SecondaryButton, useAadiMobile } from "@aadi/mobile-ui";

export { Card, ConfirmDialog, Row, Select, TextInput } from "@aadi/mobile-ui";

/** The theme's colours, so screens never hard-code a brand colour. */
export const useColors = () => useAadiMobile().theme.colors;

/** Content style for a scrolling screen: full width on phones, a readable centred column on tablets and in landscape, following the company's content width setting. */
export function useContentStyle() {
  const { config } = useAadiMobile();
  const { width, height } = useWindowDimensions();
  const l = layoutFor(width, height, config.layout?.contentWidth);
  return { padding: l.padding, width: "100%" as const, maxWidth: l.maxWidth, alignSelf: "center" as const, flexGrow: 1 };
}

export function Button({ label, onPress, kind = "primary", busy, disabled }: { label: string; onPress: () => void; kind?: "primary" | "ghost" | "danger"; busy?: boolean; disabled?: boolean }) {
  const props = { label, onPress, busy, disabled, danger: kind === "danger" };
  return kind === "ghost" ? <SecondaryButton {...props} /> : <PrimaryButton {...props} />;
}
export const ErrorText = ({ message }: { message: string }) => <Alert message={message} severity="error" />;
export const Muted = ({ children }: { children: ReactNode }) => <Caption>{children}</Caption>;
export const inr = (x: number) => x.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
export const hhmm = (iso: string | null) => (iso ? new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "");

/** Body text in the theme's ink colour (so it stays readable in dark mode). Pass a style to override. */
export function Text({ style, ...rest }: TextProps) {
  const c = useColors();
  return <RnText {...rest} style={[{ color: c.ink }, style]} />;
}
