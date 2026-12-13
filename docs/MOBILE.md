# Mobile app: what the owner must provide

The app is finished and bundles for Android and iOS. Three things need accounts only the owner can create, so they are not done:

1. **An Expo account and project** (free). Run `npx eas-cli@latest login` then `npx eas-cli@latest init` inside `mobile/`. This writes the project id into `app.json` (`extra.eas.projectId`). Until then the app runs but **push registration quietly does nothing**.
2. **Push credentials.**
   - Android: a Firebase project; upload its FCM V1 service-account key with `npx eas-cli@latest credentials`.
   - iOS: an Apple Developer account (paid, USD 99 a year); EAS creates the push key when you build.
   Expo's push service needs no other key for notices sent by the API (`backend/app/push.py`). Set `PUSH_ENABLED=0` on the API to switch push off.
3. **Store accounts** (to publish): Google Play (one-time USD 25) and the Apple Developer account.

Build for testers: `npx eas-cli@latest build --profile preview --platform android` gives an installable APK.

## How push works
A phone registers its Expo push token at `POST /api/devices` after sign-in and removes it at sign-out. When a notice is created for a person (leave asked, decided, payslip ready), the API sends a push to that person's phones after the database commit, in a background thread; a failure is logged and never reaches the user. A token Expo reports as no longer valid is deleted.
Notices without a phone registered still appear in the web header and the app's Notices tab.

## Known limits
- Sign-in lasts 7 days, then the person signs in again (no refresh token yet).
- Push is limited to one in-process sender. If the API is ever run in several copies, add a queue.
- Leave dates are typed as YYYY-MM-DD (no native date picker yet).
- Payslips open through the share sheet as a PDF.
