import Constants from "expo-constants";

/** The product's own address. Override with EXPO_PUBLIC_API_BASE (for example http://192.168.1.5:8000 against a developer's computer). */
export const API_BASE: string = process.env.EXPO_PUBLIC_API_BASE || (Constants.expoConfig?.extra?.apiBase as string);
export const REDIRECT_URL = "aadiemployees://auth";
