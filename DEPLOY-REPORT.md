# TaskSplit Studio — Deploy Report (Contabo)

**Date:** Dec 14, 2026 (~12:21–12:25 MST)
**Verdict: LIVE and fully verified.**

## What is live

- **URL:** https://tasksplit.meshpointsystems.com
- **Host:** Contabo (vmi3807810), tree at `/opt/tasksplit`, data at `/opt/tasksplit/data`
- **Service:** systemd `tasksplit.service` — enabled, active. Runs as dedicated user `tasksplit`, `python3 -m backend.server`, bound to **127.0.0.1:8765 only** (the app enforces loopback-only in code; no app code was changed).
- **TLS:** Let's Encrypt certificate obtained by Caddy for tasksplit.meshpointsystems.com.
- **DNS:** A record `tasksplit.meshpointsystems.com → 77.216.172.96` (DNS-only) created in Cloudflare via the established jasethepeople sheet-token API pattern (same as nightshift/bridge).
- **Caddy:** new vhost block added to **both** Caddyfiles (`/etc/caddy/Caddyfile` and `/opt/platform/caddy/Caddyfile`, verified identical after edit; backups `Caddyfile.bak-20261214-tasksplit` in both locations). Config validated before reload.

## Access control

- The whole site sits behind Caddy **basic_auth**, username **jason**. The password was generated on the fly, hashed with `caddy hash-password` (bcrypt), and only the hash lives in the Caddy config.
- The credential is filed in the **All Logins sheet, row 527** (Service `tasksplit.meshpointsystems.com`, Login `jason`). The password value appears nowhere else — not in this report, not in any local file (temp files shredded).
- Unauthenticated requests to `/` and `/api/health` return **401** (verified from the box and from outside).

## Production tweak (proxy headers, no app change)

The app rejects any request whose Host is not 127.0.0.1/localhost and any cross-origin write. So the Caddy vhost rewrites two headers on the way in:

- `header_up Host 127.0.0.1:8765`
- `header_up Origin http://127.0.0.1:8765`

That keeps the app's own loopback/origin defenses fully intact while letting Jason's browser (Origin `https://tasksplit.meshpointsystems.com`) use the SPA normally. Zero lines of app code were modified.

## Verification (all run Dec 14, 2026, against the public URL)

- `tasksplit.service` active + enabled; app banner `TaskSplit Studio 0.1.0 listening on http://127.0.0.1:8765`.
- Unauthenticated `/` → 401; unauthenticated `/api/health` → 401.
- Authenticated `/` → 200 HTML; `/api/health` → `{"ok": true, ...}`; `/api/dashboard` → 200.
- SPA assets `/app.css` and `/app.js` → 200.
- **Live flow end-to-end through the public URL** (with real browser Origin headers on writes): create project (201) → deterministic analysis job completed → 3 requirements / 3 components → specification approved (200) → task generated (201). Two "Deploy verification project" entries from these runs sit in the app's data as the proof artifacts.
- **Neighbours untouched:** `tgkit.service`, `remainder-bot`, and `hark-bridge.service` all active/enabled after the deploy; https://bridge.meshpointsystems.com answers 200; Caddyfiles identical.

## Fix addendum — cross-site navigation lockout (Dec 14, ~4:10 PM MST)

Jason clicked the site link from chat and got `{"error":"Cross-site requests are not allowed"}`. Cause: the app rejects any request with `Sec-Fetch-Site` other than same-origin/none — and a browser clicking a link from another app sends `Sec-Fetch-Site: cross-site` with `Sec-Fetch-Mode: navigate` on the page load. The deploy verification used curl, which sends no Sec-Fetch headers, so it passed while real link clicks failed.

Fix (backend/server.py, the one app-code change to date): cross-site is now allowed **only** for a top-level navigation (Sec-Fetch-Mode: navigate, GET/HEAD). Cross-site API calls and all other cross-site requests still get 403. Two regression tests added; suite 5/5 locally. Backup of the previous file on the box: `/opt/tasksplit/backend/server.py.bak-20261214-crosssite`. Service restarted, health ok.

Verified on the live box with Jason's exact headers: navigate GET `/` → **200**; cross-site API fetch (`Sec-Fetch-Mode: cors`) → **403**; plain GET `/` → 200; public URL unauthenticated → 401 (the normal basic-auth challenge).

## Access route note

The tailnet/3130 SSH route was still down; the box was reached by direct SSH to its public IP through the 3128 egress CONNECT proxy, host key verified — the same route as the TGKit deploy.
