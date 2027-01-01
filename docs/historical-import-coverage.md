# P21.1 — Imported historical coverage inventory

On a private local instance with `ENABLE_PRIVATE_WEEKEND_HISTORY=true`, open
`/weekend.html`. The coverage section summarizes all matching imported records,
not just the loaded catalog page. Use the season, exact event name and session
type filters, then **Load sessions**. Expand the event inventory to inspect
imported session scopes. To inspect large inventories, narrow the filters.

The read-only endpoint `GET /api/v1/weekend-history/coverage` accepts optional
`season`, `event` and `session` filters. The existing paginated
`/api/v1/weekend-history/sessions` list accepts the same filters; its previous
season-only and unfiltered queries retain their behavior. Filters are exact
matches, and session names must be recognized source session types.

The coverage service reads only stored session summaries, ordered by season
and event, without selecting lap/weather payloads. Totals report imported
seasons, season/event scopes, sessions, lap records, timed records, missing
times, source-reported accurate (not deleted/generated) timed laps, and
weather records. Repeated imports do not inflate counts. For safety, at most
2,000 matching session summaries are aggregated per request; broader queries
fail explicitly rather than return misleading partial totals. The browser
shows at most the first 100 event scopes at once, with full totals and a notice
to narrow the filters for additional events.

This is an inventory of **stored processed data**, not an external race
calendar, a declaration that every race weekend is complete, a count of
unique drivers across sessions, or proof that raw high-frequency telemetry
is present. The API is opt-in private/development only with no-store
responses. It does not make upstream requests or change stored records.

The tests use original fictional imported sessions across two seasons.
No migration is required. Existing data and raw replay/source contracts
remain unchanged.
