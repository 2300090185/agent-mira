# Demo accounts and demo data

Created by `scripts\seed_demo.ps1` (or **Load demo scenarios** on the Overview page, for experts and admins). They are for **local demos only**.

| Role | Email | Password | Can do |
|---|---|---|---|
| admin | admin@agentmira.example | Admin@2026 | Everything, including Settings and Users (change roles) |
| expert | expert.asha@agentmira.example | Expert@2026 | Expert Desk (handle "talk to an expert" requests), demo seeding, evaluation runs, approvals |
| expert | expert.vikram@agentmira.example | Expert@2026 | Same as above |
| client | client.priya@campus.example | Client@2026 | Run tasks, approve actions, view traces, send and follow own expert requests |
| client | client.arjun@startup.example | Client@2026 | Same as above |

On the sign-in page, opened on the same computer as the server (`localhost`), a **Demo accounts** box offers one-click sign-in. It is hidden for anyone connecting from another machine, and disabled entirely when `AIML66_DEMO_MODE=0`.

People who register on `/signup` always get the **client** role. Only an admin can promote someone to expert or admin (sidebar → **Users**).

## What the seed creates

* **5 accounts** (above), marked `is_demo`.
* **7 "talk to an expert" requests** (REQ-1001 … REQ-1007) from fictional people at fictional organisations, spread across the last week and at every stage: NEW, CONTACTED, SCHEDULED and CLOSED. Some are assigned to experts and have activity notes.
* **22 agent runs.** That is the 13 demo scenarios — normal, two loops, tool-call flood, approved / rejected / edited approvals, one approval left pending, prohibited shell, timeout with recovery, failing tool, token budget, drift — plus 8 extra everyday tasks (summaries, an approved send, an approved setting change, an approved deletion, a second pending approval). Each run is linked to the account that created it.

All of it is demonstration data, labelled `[DEMO]`. It is not experimental evidence: research KPIs come only from `evaluation/results/latest.json`.

## On the public Render deployment

The client and expert logins above work on the public site. The admin password above does **not**: the deployment
sets `AIML66_ADMIN_PASSWORD`, a secret known only to the team (see `docs/DEPLOYMENT.md`).

## Before letting real people in

1. Set `AIML66_DEMO_MODE=0` in `.env`.
2. Delete the demo users and data: stop the server and start with `scripts\start_backend.ps1 -Fresh`, without seeding.
3. Create your own admin: register on `/signup`. Then promote yourself once from PowerShell:

   ```powershell
   python -c "import sqlite3; c=sqlite3.connect('data/aiml66.db'); c.execute(\"UPDATE users SET role='admin' WHERE email='you@yourdomain.com'\"); c.commit()"
   ```

4. Serve the site over HTTPS and set `AIML66_COOKIE_SECURE=1` (see README, *Making the platform reachable from other devices*).
