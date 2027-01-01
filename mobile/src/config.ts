import Constants from "expo-constants";

/** The product's own address. Override with EXPO_PUBLIC_API_BASE (for example http://192.168.1.5:8000 against a developer's computer). */
export const API_BASE: string = process.env.EXPO_PUBLIC_API_BASE || (Constants.expoConfig?.extra?.apiBase as string);
/** Aadi Identity: where people sign in. The app posts the email and password to it directly; the product never sees the password. */
export const IDENTITY_URL: string = (process.env.EXPO_PUBLIC_IDENTITY_URL || (Constants.expoConfig?.extra?.identityUrl as string)).replace(/\/$/, "");
/** Identity's sign-in client for this product in the mobile app (a public client: no secret is stored in the app). */
export const CLIENT_ID: string = process.env.EXPO_PUBLIC_CLIENT_ID || "employees-mobile";
export const NATIVE_REDIRECT = "aadi-app://native";
