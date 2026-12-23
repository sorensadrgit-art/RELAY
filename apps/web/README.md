# RELAY web (Plan 1 slice)

Next.js app router client for the FIND slice: composer, live progress, receipt.

```sh
npm ci
npm run gen        # types from ../../packages/contracts/openapi.json (committed; CI checks drift)
npm run dev        # http://localhost:3000, API at NEXT_PUBLIC_RELAY_API_URL (default http://localhost:8000)
npm test           # Vitest + Testing Library + jest-axe
npx playwright test e2e/screens.spec.ts   # mocked API; writes docs/evidence/plan1/*.png
E2E_TOKEN=<jwt> npx playwright test       # real API + worker, see the e2e job in .github/workflows/ci.yml
```

Auth in Plan 1 is a dev token kept in `localStorage` under `relay.token`
(`uv run python scripts/dev_token.py` prints one with its public key). Nothing
secret is compiled into the bundle.
