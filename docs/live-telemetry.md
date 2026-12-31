# Phase 2 — Live ingestion (KAN-5)

## P2.1 / KAN-10: provider decision (2026-12-31)

- OpenF1 [documentation](https://openf1.org/docs/) distinguishes free historical
  and subscription-backed real-time data. [Authentication and MQTT/WSS](https://openf1.org/auth.html)
  are documented. [Provider usage](https://openf1.org/) distinguishes personal
  educational access from other licensing needs. No subscription, credentials,
  data retention permission or public redistribution permission has been verified.
- Build and test using original synthetic fixtures first. Replay of real records
  needs approved access and retention/display where applicable. The historical
  ENABLE_PUBLIC_OPENF1 flag never authorizes the live path.
- Provider-neutral ingress and isolated persistence; no live network call or
  automatic background ingestion in deployed FastAPI. A real provider adapter
  must fail closed until access and use are documented, use backend-only secrets,
  respect provider budgets, use encrypted transport, and be tested privately.
- The existing case study (Silverstone) and historical REST routes remain unchanged.

Open questions before a real-provider run: subscription and terms evidence,
allowed audiences, storage/retention, provider credentials, retry/rate policy,
source timestamp/position units and a supported session to validate. The test
fixture implementation does not represent real F1 data.
