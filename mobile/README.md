# Aadi Employees (mobile)

An Expo (React Native) app for people who work at a company using Employee Management: check in and out, ask for and approve leave, read payslips, see notices.
It has no screens for managing employees, salaries or settings: those stay on the web.

## How it signs in
The app opens Aadi Identity in the system browser at `{API}/auth/login?mobile_redirect=aadiemployees://auth&challenge=...`. The challenge is the SHA-256 of a random secret that never leaves the phone.
After sign-in the API redirects to `aadiemployees://auth?code=...`; the app posts the code and the secret to `/auth/mobile/exchange` and gets a bearer token (valid 7 days), kept in the device's secure storage.
A code works once, for two minutes, and only with the matching secret. Every API call then carries `Authorization: Bearer ...`; there are no cookies. No Identity change is needed.

## Run it
```powershell
cd mobile
npm install
npx expo start            # scan the QR code with Expo Go; or press a / i for an emulator
```
Expo Go signs in too (its `exp://` return address is accepted outside production only). To use a backend on your computer: `$env:EXPO_PUBLIC_API_BASE = "http://<your-ip>:8000"` before `expo start`, with the backend running with `AUTH_MODE=dev` or a development Identity.

## Checks
```powershell
npx tsc --noEmit
npx expo-doctor
npx expo export --platform android --platform ios --output-dir dist   # proves it bundles; delete dist afterwards
```

## Push notices and store builds (need the owner's accounts)
See `../docs/MOBILE.md`. Nothing in this folder contains a secret.
