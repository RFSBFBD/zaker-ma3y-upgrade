# Visual check harness

Renders the built app with mocked `/api` responses so a screen can be looked at without a database.

    cd web && npm i -D puppeteer-core && npx ng build --configuration development
    node tools/visual-check/serve.js &        # static dist/web/browser + mocked /api on :4321
    node tools/visual-check/shots.js          # writes /downloads/kb-*.png at desktop and mobile widths

The mock returns a trial admin and three sample sources (the real CDC and PMC metadata plus a made-up licensed one).
It is a viewing aid only: nothing here touches a real database, and the numbers are not measurements.
