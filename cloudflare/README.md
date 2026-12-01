# Kyber Player & Server Tracker (Cloudflare Free Tier)

Serverless deployment of the Kyber Battlefront II tracker using **Cloudflare Workers + D1 (SQLite) + Cron Triggers + Static Assets** — designed to run entirely within Cloudflare's free tier.

## Free-Tier Footprint
- **Workers**: 100,000 requests/day & Cron Triggers (`*/5 * * * *` = 288 runs/day).
- **D1 (SQLite)**: 5 GB storage, 5M row reads/day, 100,000 row writes/day (~15,800 writes/day at 5-minute intervals with ~50 active servers).
- **Static Assets**: `public/index.html` is served directly at the edge.

## Deploy Steps

1. Install dependencies:
   ```bash
   cd cloudflare
   npm install
   ```

2. Authenticate with Cloudflare:
   ```bash
   npx wrangler login
   ```

3. Create the free D1 database and copy the returned `database_id` into `wrangler.jsonc`:
   ```bash
   npx wrangler d1 create kyber-tracker
   ```

4. Apply the SQLite schema migration and (optionally) transfer your local `kyber_tracker.db` snapshots:
   ```bash
   # Export local SQLite data -> seed_local_data.sql
   python ../export_to_d1.py

   # Local test DB:
   npm run db:migrate:local
   npx wrangler d1 execute kyber-tracker --local --file=seed_local_data.sql

   # Production D1 DB:
   npm run db:migrate:remote
   npx wrangler d1 execute kyber-tracker --remote --file=seed_local_data.sql
   ```

5. Deploy:
   ```bash
   npm run deploy
   ```

6. Trigger an initial snapshot (or wait up to 5 minutes for the first cron tick):
   ```bash
   curl -X POST https://<your-worker>.workers.dev/api/refresh
   ```

## Local Development

```bash
cd cloudflare
npm run db:migrate:local
npm run dev
```

To simulate a cron tick locally with `wrangler dev --test-scheduled`:
```bash
curl "http://127.0.0.1:8787/__scheduled?cron=*%2F5+*+*+*+*"
```

## Optional: Protect `POST /api/refresh`
If you publish your dashboard publicly and want to restrict manual refreshes:
```bash
npx wrangler secret put REFRESH_TOKEN
```
When set, `POST /api/refresh` requires `Authorization: Bearer <token>`.
