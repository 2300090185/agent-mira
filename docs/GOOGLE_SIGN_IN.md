# Sign in with Google — setup

The **Continue with Google** button on `/signin` and `/signup` is fully built. It stays inactive until the server has a Google OAuth client ID. Only you can create that client, because it belongs to your Google account. It takes about 5 minutes and is free.

## 1. Create the OAuth client (Google Cloud Console)

1. Go to <https://console.cloud.google.com/> and create a project (for example *Agent Mira*), or pick an existing one.
2. **APIs & Services → OAuth consent screen**
   * User type: **External**.
   * App name *Agent Mira*, your support email, developer contact email. Save.
   * Scopes: add `openid`, `.../auth/userinfo.email` and `.../auth/userinfo.profile` (the defaults).
   * **Test users:** add the Google accounts that should be able to sign in while the app is in *Testing* mode (for example your own account and your teammates').
3. **APIs & Services → Credentials → Create credentials → OAuth client ID**
   * Application type: **Web application**.
   * **Authorized redirect URIs:** add exactly
     `http://localhost:8000/api/auth/google/callback`
     (if you open the site on another address or port, add that callback URL too and set it in step 2 below).
   * Create, then copy the **Client ID** and **Client secret**.

## 2. Give them to the server (never commit them)

Put them in the project's `.env` file. `setup.ps1` created it from `.env.example`.

```text
AIML66_GOOGLE_CLIENT_ID=1234567890-abc...apps.googleusercontent.com
AIML66_GOOGLE_CLIENT_SECRET=GOCSPX-...
AIML66_GOOGLE_REDIRECT_URI=http://localhost:8000/api/auth/google/callback
```

`.env` is in `.gitignore`. Do not paste the secret into chat, slides or screenshots.

## 3. Restart and try it

```powershell
powershell -ExecutionPolicy Bypass -File scripts\start_backend.ps1
```

Open **<http://localhost:8000/signin>**. Use `localhost`, matching the redirect URI, not `127.0.0.1`. Then click **Continue with Google**.

* First time: a new **client** account is created from your Google name and verified email.
* If an account with the same email already exists, Google is linked to it (no duplicate).
* Accounts created through Google have no usable password; they always sign in with Google.
* Experts and admins are still assigned by an admin on the **Users** page.

## How it works (for the viva)

* Authorization-code flow with **PKCE (S256)** and a random, single-use, 10-minute **state** stored on the server (CSRF protection).
* The server exchanges the code at `https://oauth2.googleapis.com/token` using the client secret and receives the ID token directly from Google over TLS. It then checks:
  * `iss` is Google;
  * `aud` equals our client ID;
  * `exp` is in the future;
  * `email_verified` is true.
* Return paths are restricted to this site (no open redirects).
* After sign-in, the platform uses its own HttpOnly session cookie, just like email sign-in.
* Tests: `backend/tests/test_google_signin.py` runs the whole flow offline against a fake Google token endpoint. It covers success, account linking, a single-use state, a forged state, a wrong audience or issuer, an expired token, an unverified email, a cancelled sign-in and open-redirect protection.

## Troubleshooting

| Message | Fix |
|---|---|
| *Google sign-in is not set up on this server yet* | `.env` values missing, or the server was not restarted after adding them. |
| Google shows **redirect_uri_mismatch** | The redirect URI in `.env` must exactly match one listed in the Cloud Console (scheme, host, port, path). |
| Google shows **access blocked / app not verified** | While the consent screen is in *Testing*, add the account under **Test users**. |
| *That Google sign-in link was already used* | Normal after pressing Back or reloading the callback. Click the button again. |
| Signed in, but on the wrong host | Open the site on the same host as the redirect URI (`localhost`). |

## Limits

* Verified only with the automated tests (fake Google endpoint). It has not been run against Google's live servers from this build, because that needs your OAuth client.
* For a public deployment: HTTPS, `AIML66_COOKIE_SECURE=1`, a production redirect URI, and publishing the consent screen.
