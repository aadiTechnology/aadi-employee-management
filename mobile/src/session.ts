import * as Crypto from "expo-crypto";
import * as SecureStore from "expo-secure-store";
import { CLIENT_ID, IDENTITY_URL, NATIVE_REDIRECT } from "./config";
import { ApiError } from "./errors";

/** The person's sign-in on this phone: a short-lived access token that every call carries, and a refresh token that renews it quietly.
 *  Both live in the device's secure storage. Signing out cancels the refresh token at Identity, so it stops working at once. */
const K = { access: "aadi.access", refresh: "aadi.refresh", exp: "aadi.exp" };
let access: string | null = null;
let refreshToken: string | null = null;
let expiresAt = 0;
let onEnded: (() => void) | null = null;
let inFlight: Promise<boolean> | null = null;

export function whenSignedOut(fn: () => void) { onEnded = fn; }
export const authHeader = () => ({ Authorization: `Bearer ${access}` });
export const hasSession = () => !!refreshToken;

const b64url = (b64: string) => b64.replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const form = (o: Record<string, string>) => Object.entries(o).map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(v)}`).join("&");

async function save(t: { access_token: string; refresh_token: string; expires_in: number }) {
  access = t.access_token; refreshToken = t.refresh_token; expiresAt = Date.now() + t.expires_in * 1000;
  await Promise.all([SecureStore.setItemAsync(K.access, access), SecureStore.setItemAsync(K.refresh, refreshToken), SecureStore.setItemAsync(K.exp, String(expiresAt))]);
}
async function wipe() {
  access = refreshToken = null; expiresAt = 0;
  await Promise.all(Object.values(K).map((k) => SecureStore.deleteItemAsync(k)));
}

export async function loadSession(): Promise<boolean> {
  [access, refreshToken] = await Promise.all([SecureStore.getItemAsync(K.access), SecureStore.getItemAsync(K.refresh)]);
  expiresAt = Number(await SecureStore.getItemAsync(K.exp)) || 0;
  return !!refreshToken;
}

async function post(path: string, init: { json?: unknown; form?: Record<string, string> }): Promise<Response> {
  try {
    return await fetch(`${IDENTITY_URL}${path}`, {
      method: "POST", headers: { "Content-Type": init.json ? "application/json" : "application/x-www-form-urlencoded" },
      body: init.json ? JSON.stringify(init.json) : form(init.form ?? {}),
    });
  } catch {
    throw new ApiError("Cannot reach the server. Check your internet connection.", 0);
  }
}

export type LoginResult = { done: true } | { done: false; choose: { tenant_id: string; name: string }[] };

/** Checks the password at Identity, trades the one-time code for tokens (PKCE: only this phone knows the secret), and keeps them. */
export async function signIn(email: string, password: string, tenantId = ""): Promise<LoginResult> {
  const verifier = Crypto.randomUUID().replace(/-/g, "") + Crypto.randomUUID().replace(/-/g, "");
  const challenge = b64url(await Crypto.digestStringAsync(Crypto.CryptoDigestAlgorithm.SHA256, verifier, { encoding: Crypto.CryptoEncoding.BASE64 }));
  const r = await post("/api/v1/mobile/login", { json: { email: email.trim(), password, client_id: CLIENT_ID, code_challenge: challenge, tenant_id: tenantId } });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new ApiError(typeof d.message === "string" ? d.message : "Sign-in failed. Try again.", r.status);
  if (d.choose) return { done: false, choose: d.choose };
  const t = await post("/token", { form: { grant_type: "authorization_code", code: d.code, redirect_uri: NATIVE_REDIRECT, client_id: CLIENT_ID, code_verifier: verifier } });
  if (!t.ok) throw new ApiError("Sign-in did not finish. Try again.", t.status);
  await save(await t.json());
  return { done: true };
}

/** Renews the access token. False (and signed out) when Identity no longer accepts the refresh token. One renewal at a time. */
export function refresh(): Promise<boolean> {
  if (!refreshToken) return Promise.resolve(false);
  inFlight ??= (async () => {
    try {
      const r = await post("/token", { form: { grant_type: "refresh_token", refresh_token: refreshToken!, client_id: CLIENT_ID } });
      if (r.ok) { await save(await r.json()); return true; }
      if (r.status === 400 || r.status === 401) { await wipe(); onEnded?.(); }  // refused: signed out elsewhere, or no longer allowed
      return false;
    } catch { return false; }  // offline: keep the session and try again later
    finally { inFlight = null; }
  })();
  return inFlight;
}

/** A valid access token for the next call: renewed first when it is about to run out. */
export async function ensureFresh(): Promise<void> {
  if (refreshToken && (!access || Date.now() > expiresAt - 60_000)) await refresh();
}

export async function signOut(): Promise<void> {
  const rt = refreshToken;
  await wipe();
  if (rt) { try { await post("/api/v1/mobile/logout", { json: { refresh_token: rt, client_id: CLIENT_ID } }); } catch { /* signed out on this phone anyway */ } }
}
