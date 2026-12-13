import Constants from "expo-constants";
import * as Device from "expo-device";
import * as Notifications from "expo-notifications";
import { Platform } from "react-native";
import { api } from "./api";

Notifications.setNotificationHandler({ handleNotification: async () => ({ shouldShowBanner: true, shouldShowList: true, shouldPlaySound: true, shouldSetBadge: false }) });

let current: string | null = null;

/** Ask permission and register this phone for notices. Quietly does nothing on a simulator, when permission is refused, or when the project has no Expo project id yet. */
export async function registerForPush(): Promise<void> {
  try {
    if (!Device.isDevice) return;
    if (Platform.OS === "android") await Notifications.setNotificationChannelAsync("default", { name: "Notices", importance: Notifications.AndroidImportance.DEFAULT });
    let { status } = await Notifications.getPermissionsAsync();
    if (status !== "granted") status = (await Notifications.requestPermissionsAsync()).status;
    if (status !== "granted") return;
    const projectId = (Constants.expoConfig?.extra?.eas as { projectId?: string } | undefined)?.projectId ?? Constants.easConfig?.projectId;
    if (!projectId) return;
    current = (await Notifications.getExpoPushTokenAsync({ projectId })).data;
    await api.registerDevice(current, Platform.OS);
  } catch { /* notices are optional: never block the app */ }
}

export async function unregisterPush(): Promise<void> {
  if (!current) return;
  try { await api.unregisterDevice(current); } catch { /* signed out anyway */ }
  current = null;
}
