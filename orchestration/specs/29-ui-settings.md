Project: <repo> (Beacon uptime monitor). FIRST read AGENTS.md. Obey its hard rules (other agents edit this checkout in parallel).

Your feature: **Settings UI**. You own ONLY: web/settings.html, web/settings.js
This is a UI page: plain HTML + ES module JS, no frameworks, no CDN, no build. Use /app.css (you may add a <style> block in your page for page-specific styles), <nav class="top"></nav> + <script src="/nav.js" defer></script>, and import { api, esc } from "/api.js". ALWAYS esc() any API data inserted as HTML. Read the backend modules you call in api/beacon/features/*.py to get exact request/response shapes (do not edit them). Handle loading, empty and error states. Make it look polished: dark theme from app.css, clear hierarchy, status colors via .pill.up/.down/.unknown. Verify every JS file parses as a module: `cp web/FILE.js /tmp/x.mjs && node --check /tmp/x.mjs` (also inline <script type=module> code); optionally serve with `python3 -m http.server -d web 8765` and `curl` the page.
Sections (each hides itself gracefully if its endpoint 404s):
1. API key: input to save/clear the key in localStorage "beacon_api_key" (used by /api.js). Manage keys via GET/POST/DELETE /api/api-keys; show a newly created key once with copy button.
2. Notification channels: list/create/delete/enable-toggle via /api/channels (type webhook: url+secret; slack: webhook_url; email: to), "Send test" (POST /api/channels/{id}/test, show result), last deliveries (GET /api/channels/{id}/deliveries) expandable.
3. Maintenance windows: list/create/delete via /api/maintenance (monitor select or "all monitors", datetime-local inputs converted to UTC ISO).
4. Config as code: "Export YAML" (download GET /api/config/export), import textarea + "Dry run" and "Apply" buttons (POST /api/config/import?dry_run=..., body is raw YAML text with Content-Type application/x-yaml; call fetch directly or pass a string body to api()), show the created/updated/deleted result.
5. Retention: show GET /api/retention, "Run now" button.
Deliverable: files + final report.
Placement: this machine (local), the user named it.
