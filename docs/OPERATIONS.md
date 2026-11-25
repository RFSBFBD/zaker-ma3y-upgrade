# Operations notes

## GitHub Actions safety pause
- Original setting: Actions ENABLED (GitHub default). The workflow .github/workflows/ci.yml ran twice (one failed on packaging, one passed) and one run was cancelled before starting.
- On 2026-11-25 18:57 (Cairo) Actions was DISABLED for this repo through the API (`PUT /repos/RFSBFBD/med-study-platform/actions/permissions {"enabled": false}`) so no push can consume GitHub-hosted runner minutes while billing status is unverified (the account's payment method and budgets could not be read with the available token).
- To restore, after the owner decides: Repo Settings > Actions > General > "Allow all actions", or `PUT .../actions/permissions {"enabled": true}`. Then check the account's billing budgets first.
- Until then: run tests locally (`cd backend && pytest`) and the container smoke test on a machine with Docker (`./scripts/smoke.sh`).
