import * as SplashScreen from "expo-splash-screen";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { AccessibilityInfo, Animated, Easing, Image, StyleSheet, Text, View } from "react-native";
import { useColors } from "./ui";

// Keep the phone's own splash up until the animated one below has drawn, so there is no blank flash between them.
SplashScreen.preventAutoHideAsync().catch(() => undefined);

const LOGO = require("../assets/aadi-technology-logo.png");
const SHOW_MS = 1700;  // the shortest time the animated splash stays, so it is seen, not flashed
const OUT_MS = 350;

/** The opening screen: the logo grows in, the tagline follows, a slim bar sweeps under it. It leaves with a fade once the app is ready. */
export function SplashOverlay({ ready }: { ready: boolean }) {
  const c = useColors();
  const logo = useRef(new Animated.Value(0)).current;
  const tag = useRef(new Animated.Value(0)).current;
  const bar = useRef(new Animated.Value(0)).current;
  const out = useRef(new Animated.Value(1)).current;
  const [minDone, setMinDone] = useState(false);
  const [gone, setGone] = useState(false);
  const [calm, setCalm] = useState(false);  // the phone asks for less motion

  useEffect(() => { AccessibilityInfo.isReduceMotionEnabled().then(setCalm).catch(() => undefined); }, []);
  useEffect(() => {
    Animated.sequence([
      Animated.timing(logo, { toValue: 1, duration: calm ? 1 : 650, easing: Easing.out(Easing.cubic), useNativeDriver: true }),
      Animated.timing(tag, { toValue: 1, duration: calm ? 1 : 450, useNativeDriver: true }),
    ]).start();
    const loop = Animated.loop(Animated.timing(bar, { toValue: 1, duration: 1100, easing: Easing.inOut(Easing.quad), useNativeDriver: true }));
    if (!calm) loop.start();
    const t = setTimeout(() => setMinDone(true), SHOW_MS);
    return () => { clearTimeout(t); loop.stop(); };
  }, [calm]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (ready && minDone) Animated.timing(out, { toValue: 0, duration: OUT_MS, useNativeDriver: true }).start(() => setGone(true));
  }, [ready, minDone, out]);
  if (gone) return null;
  const scale = logo.interpolate({ inputRange: [0, 1], outputRange: [0.82, 1] });
  const slide = bar.interpolate({ inputRange: [0, 1], outputRange: [-70, 150] });
  return (
    <Animated.View pointerEvents="auto" style={[StyleSheet.absoluteFill, { backgroundColor: "#ffffff", opacity: out, alignItems: "center", justifyContent: "center" }]}
      onLayout={() => { SplashScreen.hideAsync().catch(() => undefined); }} accessibilityLabel="Aadi is starting">
      <View style={{ position: "absolute", top: -120, right: -100, width: 320, height: 320, borderRadius: 160, backgroundColor: c.primary, opacity: 0.07 }} />
      <View style={{ position: "absolute", bottom: -140, left: -110, width: 360, height: 360, borderRadius: 180, backgroundColor: c.primary, opacity: 0.05 }} />
      <Animated.View style={{ opacity: logo, transform: [{ scale }], alignItems: "center" }}>
        <Image source={LOGO} resizeMode="contain" style={{ width: 220, height: 139 }} />
      </Animated.View>
      <Animated.View style={{ opacity: tag, marginTop: 18, alignItems: "center" }}>
        <Text style={{ fontSize: 18, fontWeight: "700", color: c.ink }}>Aadi</Text>
        <Text style={{ fontSize: 14, color: c.muted, marginTop: 2 }}>Your work, in one place.</Text>
      </Animated.View>
      <View style={{ marginTop: 36, width: 80, height: 4, borderRadius: 2, backgroundColor: c.line, overflow: "hidden" }}>
        <Animated.View style={{ width: 40, height: 4, borderRadius: 2, backgroundColor: c.primary, transform: [{ translateX: slide }] }} />
      </View>
    </Animated.View>
  );
}

/** A screen that arrives with a short slide and fade: from the right when going deeper or forward, from the left when going back. Remounted per screen by its key. */
export function AnimatedScreen({ screenKey, dir, children }: { screenKey: string; dir: number; children: ReactNode }) {
  const t = useRef(new Animated.Value(0)).current;
  const [calm, setCalm] = useState(false);
  useEffect(() => { AccessibilityInfo.isReduceMotionEnabled().then(setCalm).catch(() => undefined); }, []);
  useEffect(() => {
    t.setValue(calm ? 1 : 0);
    if (!calm) Animated.timing(t, { toValue: 1, duration: 260, easing: Easing.out(Easing.cubic), useNativeDriver: true }).start();
  }, [screenKey, calm]); // eslint-disable-line react-hooks/exhaustive-deps
  const x = t.interpolate({ inputRange: [0, 1], outputRange: [dir >= 0 ? 36 : -36, 0] });
  return <Animated.View style={{ flex: 1, opacity: t, transform: [{ translateX: x }] }}>{children}</Animated.View>;
}

/** The bar under the active bottom tab: it slides to the next tab instead of jumping. `index` is -1 on screens that are not a tab. */
export function TabIndicator({ index, count, width }: { index: number; count: number; width: number }) {
  const c = useColors();
  const x = useRef(new Animated.Value(0)).current;
  const o = useRef(new Animated.Value(0)).current;
  const w = count ? width / count : 0;
  useEffect(() => {
    if (index >= 0) Animated.spring(x, { toValue: index * w, useNativeDriver: true, friction: 9, tension: 90 }).start();
    Animated.timing(o, { toValue: index >= 0 ? 1 : 0, duration: 180, useNativeDriver: true }).start();
  }, [index, w]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!w) return null;
  return <Animated.View pointerEvents="none" style={{ position: "absolute", top: 0, left: 0, width: w, height: 3, opacity: o, transform: [{ translateX: x }], alignItems: "center" }}>
    <View style={{ width: Math.min(44, w * 0.5), height: 3, borderRadius: 2, backgroundColor: c.primary }} />
  </Animated.View>;
}
