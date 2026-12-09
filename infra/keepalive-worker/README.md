# nibras-keepalive — Cloudflare Worker

Keeps the Render free web service awake and asks it to run any waiting job.

## Why not the GitHub Actions cron

`.github/workflows/keepalive.yml` sits on the default branch (`main`), its state is `active`, and its schedule is
`*/10 * * * *`. GitHub fired it **once** (a manual `workflow_dispatch` at 11:47 UTC on 8 Dec 2026) and **zero**
scheduled runs in the 97 minutes after it landed. The service therefore spun down after 15 idle minutes, and the
first student after that paid a 50s+ cold start. A Worker cron runs on Cloudflare's scheduler, so the keep-alive no
longer depends on GitHub's cron.

## Deploy

Pushing a change under `infra/keepalive-worker/**` to `main` or `deploy/render-cloudflare` runs
`.github/workflows/keepalive-worker.yml`, which deploys with `CLOUDFLARE_WORKERS_TOKEN` (a token with
**Workers Scripts: Edit**) and `CLOUDFLARE_ACCOUNT_ID`. The existing `CLOUDFLARE_API_TOKEN` is Pages-scoped: deploying
a Worker with it fails with `No access to the specified resource`, which is why a dedicated token is used. The same workflow stores `NIBRAS_INTERNAL_KEY` as a Worker
secret so the tick call is authenticated; if that secret is missing the Worker only pings `/api/health`.

Manual deploy, from `infra/keepalive-worker`:

```sh
npx wrangler deploy
npx wrangler secret put NIBRAS_INTERNAL_KEY   # paste the value of the API's MSP_INTERNAL_KEY / tombstone secret
```

## Check it

```sh
curl https://nibras-keepalive.<account-subdomain>.workers.dev      # runs one ping now and prints the result
npx wrangler tail                                                   # live log of the cron runs
```

Expected output of one ping: `health 200 · tick 200`.

## Turn it off

`npx wrangler delete` (or delete the Worker in the Cloudflare dashboard). Nothing else in the platform depends on it;
without it the service simply spins down when idle again.

<!-- probe 2026-12-08: token can read workers scripts; testing deploy capability -->
