# Canonical telemetry observations

Phase 1 introduces a versioned Pydantic contract for historical and live
observations. The existing CSV importer, trace API, and explorer still use
their previous contracts. Adopting the new model at those boundaries is a
separate change after selecting the historical data source.

- Session, driver, and lap IDs are RacePulse IDs. Confirm that the referenced
  entities agree when writing observations. The intended deduplication key
  is session ID, source, and source record ID.
- Use elapsed milliseconds for time, metres for lap distance and position,
  km/h for speed, and 0–100 for analog control percentages. Binary brake
  state is independent of analog brake pressure or application.
- Missing readings are null. A sample requires a measured channel and either
  session time or an identified lap with elapsed time or distance.
- Retain each source record's original alignment when separate car and
  position channels arrive independently. Align or interpolate later in
  derived outputs with the processing version and coverage available.
- Timing events, ingestion receipt timestamps, source manifests, and
  derived analytics will have separate contracts as each boundary is built.

Run from the backend folder after installing the project's dependencies
and configuring its unit-test settings:

```sh
python -m pytest tests/unit/test_canonical_telemetry.py -q
```
