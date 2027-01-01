# Engineering improvements

- **Data integrity:** source adapters, explicit provenance and coverage,
  canonical units, idempotent imports, atomic transactions and missing-value handling.
- **Historical usability:** session browsing, driver and lap comparisons,
  transparent distance-based delta estimates, export and readable error states.
- **Live ingestion:** independent source/receipt clocks, bounded deduplication,
  reconnect and gap handling, freshness checks and measurable throughput.
- **Streaming:** stable versioned frames, snapshot/resume semantics,
  bounded queues, slow-client protection and measured browser latency.
- **Operations:** isolated staging, secure credentials, database backups,
  health monitoring, dependency updates and repeatable acceptance checklists.
- **Verification:** retain unit, integration, browser and synthetic soak tests;
  add authorized real-data acceptance separately and document its limits.

See [PLAN.md](PLAN.md) for ordering and [ISSUES.md](ISSUES.md) for evidence gates.
