# Deploying Agent Mira on Render

The repository deploys as one Docker web service (`Dockerfile`, `render.yaml`). Render builds the image,
serves it over HTTPS at `https://<service-name>.onrender.com`, and redeploys on every push to the
`deploy-render` branch.

## What the public deployment does differently

| Setting | Value on Render | Why |
| --- | --- | --- |
| `AIML66_COOKIE_SECURE` | `1` | session cookie is sent only over HTTPS |
| `AIML66_SEED_ON_START` | `1` | the free tier's disk is wiped on every deploy; demo data is re-seeded on an empty database |
| `AIML66_ADMIN_PASSWORD` | secret you choose | replaces the published admin password, so the admin account is not open to anyone who reads `DEMO_ACCOUNTS.md` |

Client and expert demo logins from `docs/DEMO_ACCOUNTS.md` keep working so viewers can try the platform.
The sign-in page's quick-fill list stays local-only and never shows the admin when the secret is set.

## Steps

1. Push this repository to GitHub (a private repository works).
2. Sign in at <https://dashboard.render.com> with GitHub.
3. **New > Blueprint**, pick the repository. Render reads `render.yaml`.
4. When asked for `AIML66_ADMIN_PASSWORD`, enter a strong password (12+ characters) and keep it private.
5. **Apply**. The first build takes 3 to 5 minutes. Open the service URL when the status is *Live*.

## Free-tier behaviour

- The service sleeps after about 15 minutes without traffic; the next visit takes about 30 to 60 seconds to wake it.
- Data created on the public site (sign-ups, tasks, approvals) is lost on each redeploy or restart. Demo data returns
  automatically. Attach a Render disk and set `AIML66_DB_PATH` to a path on it if you need persistence.
- Open the site a minute before a live demo so it is awake.

## Optional: Sign in with Google

Add `AIML66_GOOGLE_CLIENT_ID`, `AIML66_GOOGLE_CLIENT_SECRET` and
`AIML66_GOOGLE_REDIRECT_URI=https://<service-name>.onrender.com/api/auth/google/callback` as Render environment
variables, and add the same redirect URI to the OAuth client in Google Cloud Console (see `docs/GOOGLE_SIGN_IN.md`).

## Run the production image locally

```powershell
docker build -t agent-mira .
docker run --rm -p 8000:8000 -e AIML66_SEED_ON_START=1 -e AIML66_ADMIN_PASSWORD=change-me-locally agent-mira
```
