import { tokens } from "@aadi/design-tokens";
import { fill, type UiConfig } from "@aadi/theme-engine";

export interface MobileTheme {
  mode: "light" | "dark";
  colors: { primary: string; secondary: string; ink: string; muted: string; line: string; background: string; surface: string; danger: string; ok: string; warn: string; onPrimary: string };
  radius: number;
  button: { minHeight: number; radius: number };
  spacing: typeof tokens.spacing;
}

const BUTTON_HEIGHT = { small: 44, medium: 48, large: 56 } as const; // never below the 44pt minimum touch target
const BUTTON_RADIUS = { rounded: 10, square: 0, pill: 999 } as const;

/** Pure: the same configuration and colour scheme always give the same theme. `scheme` is the device setting, used when the configuration says "system". */
export function buildMobileTheme(config: UiConfig | undefined, scheme: "light" | "dark" | null | undefined = "light"): MobileTheme {
  const c = fill(config);
  const mode = c.theme?.mode === "system" ? (scheme === "dark" ? "dark" : "light") : (c.theme?.mode as "light" | "dark") ?? "light";
  const dark = mode === "dark";
  return {
    mode,
    colors: {
      primary: c.theme?.primaryColor ?? tokens.colors.primary, secondary: c.theme?.secondaryColor ?? tokens.colors.secondary,
      ink: dark ? "#f1f5f9" : "#0f172a", muted: dark ? "#94a3b8" : "#64748b", line: dark ? "#334155" : "#e2e8f0",
      background: dark ? "#0b1220" : "#f8fafc", surface: dark ? "#111c2e" : "#ffffff",
      danger: dark ? "#f87171" : "#b91c1c", ok: dark ? "#4ade80" : "#15803d", warn: dark ? "#fbbf24" : "#b45309", onPrimary: "#ffffff",
    },
    radius: c.theme?.borderRadius ?? tokens.radii.md,
    button: { minHeight: BUTTON_HEIGHT[c.components?.Button?.size ?? "medium"], radius: BUTTON_RADIUS[c.components?.Button?.shape ?? "rounded"] },
    spacing: tokens.spacing,
  };
}

/** Layout rules for the window: phones use the full width, tablets and landscape phones keep content to a readable column. */
export function layoutFor(width: number, height: number, contentWidth: "standard" | "wide" | "full" = "standard") {
  const landscape = width > height;
  const tablet = Math.min(width, height) >= 600;
  const max = contentWidth === "full" ? Infinity : contentWidth === "wide" ? 960 : 720;
  return { landscape, tablet, maxWidth: tablet || landscape ? max : Infinity, padding: tablet ? 24 : landscape ? 16 : 12 };
}
