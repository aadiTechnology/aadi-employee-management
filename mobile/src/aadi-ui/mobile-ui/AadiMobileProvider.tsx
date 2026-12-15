import { createContext, useContext, useMemo, type ReactNode } from "react";
import { useColorScheme } from "react-native";
import { fill, type UiConfig } from "@aadi/theme-engine";
import { buildMobileTheme, type MobileTheme } from "./theme";

interface Ctx { config: UiConfig; theme: MobileTheme }
const Context = createContext<Ctx>({ config: fill(undefined), theme: buildMobileTheme(undefined) });

/** The resolved configuration and the theme built from it. */
export function useAadiMobile(): Ctx {
  return useContext(Context);
}

/** Wrap the app once. `config` is the already-resolved configuration (for example the product's /api/ui-config); missing keys use the platform defaults. */
export function AadiMobileProvider({ config, children }: { config?: UiConfig; children: ReactNode }) {
  const scheme = useColorScheme();
  const value = useMemo(() => ({ config: fill(config), theme: buildMobileTheme(config, scheme) }), [config, scheme]);
  return <Context.Provider value={value}>{children}</Context.Provider>;
}
