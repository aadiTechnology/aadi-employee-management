import * as Crypto from "expo-crypto";
import * as WebBrowser from "expo-web-browser";
import { API_BASE, REDIRECT_URL } from "./config";
import { exchangeCode, saveToken, ApiError } from "./api";

const b64url = (b64: string) => b64.replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");

/** Sign in through Aadi Identity in the system browser. The API hands back a one-time code at our own address; only this phone knows the secret that redeems it. */
export async function signIn(): Promise<void> {
  const verifier = Crypto.randomUUID().replace(/-/g, "") + Crypto.randomUUID().replace(/-/g, ""); // 64 random characters
  const challenge = b64url(await Crypto.digestStringAsync(Crypto.CryptoDigestAlgorithm.SHA256, verifier, { encoding: Crypto.CryptoEncoding.BASE64 }));
  const url = `${API_BASE}/auth/login?mobile_redirect=${encodeURIComponent(REDIRECT_URL)}&challenge=${encodeURIComponent(challenge)}`;
  const result = await WebBrowser.openAuthSessionAsync(url, REDIRECT_URL);
  if (result.type !== "success") throw new ApiError("Sign-in was cancelled.", 0);
  const code = new URL(result.url).searchParams.get("code");
  if (!code) throw new ApiError("Sign-in did not finish. Try again.", 0);
  await saveToken(await exchangeCode(code, verifier));
}
