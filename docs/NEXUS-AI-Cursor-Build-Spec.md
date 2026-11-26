# NEXUS AI: Cursor Build Spec

By Ridz. An investigation assistant for import and export teams. The forward-deployed story leads. The model is the engine underneath. Free tier only.

Framing line for the README: Integration, Intelligence, Implementation.

## 1. What this is

Importers and freight forwarders receive shipment data from invoices, packing lists, carrier tracking, and customs details. It does not match, and delays cost demurrage and port storage.

NEXUS is the internal investigation assistant for that team. A manager asks, "Why were shipments through Mundra delayed this week?" NEXUS runs approved tools, stores the rows as evidence, and writes an answer where every claim is confirmed or hypothesis. It can draft a follow-up email. Nothing is sent until a person approves it.

Under that sits the exception engine: messy files in, deterministic rules, exceptions with evidence.

Three additions make the FDE story concrete, in small form:

- Carrier API simulator and integration health. A mock tracking route in the same FastAPI app times out and returns errors. NEXUS fetches it with retries and backoff. Each attempt is a `sync_runs` row. One screen shows status, retry count, duration, and last success.
- Configurable business rules. Delay days, mismatch tolerance, and the HS-code pattern live in `rule_settings`. GET and PUT, a small form, and an audit row for every change.
- Implementation mode, simplified. The user uploads a customer CSV with different headers, maps columns to NEXUS fields, saves the profile, runs validation, and gets a one-page markdown report: mapped columns, rejected rows, rules configured, test result.

Not in this build: an AI evaluation dashboard, and a multi-step onboarding wizard. The evaluation set is reported in the README and in `eval/results.json`. The mapping profile plus the settings form cover onboarding.

Design rules

- Detection and investigation queries are tested code. The model never decides what an exception is and never writes SQL.
- The model has three narrow jobs: extract fields when a document parser is added later, plan and write the investigation from supplied evidence, and draft follow-up emails. The default path is a keyword planner and a template writer, so the product runs with no API key.
- Every confirmed claim points at evidence rows. A verifier enforces this.
- Nothing consequential happens without approval, and every step is audited.
- One domain: import and export. A payment-failures pack is a next step.

Questions NEXUS can answer

| Manager asks | Tools |
| --- | --- |
| Why were shipments through Mundra delayed this week? | delays_by_port, delays_by_carrier, rules_fired |
| Which suppliers cause the most document mismatches? | mismatches_by_supplier, repeat_offenders |
| What needs attention today? | open_exceptions_summary |
| Is shipment SHP-1001 consistent with its documents? | shipment_document_check, shipment_timeline |

## 2. Architecture

Three layers. Plain code does detection, querying, and verification. The model only plans, writes, and drafts, and only when a provider is configured. Tools read the tables the engine fills.

```
Customer CSV -> column map -> shipments, invoices, packing lists, tracking
Carrier simulator -> retry/backoff -> sync_runs -> tracking events
rule_settings -> eight rules -> exceptions
exceptions -> eight tools -> evidence rows -> verifier -> labeled answer
answer -> draft email -> human approve or reject -> audit log
```

## 3. Scope

Build now, four days, with the three additions and these cuts:

- CSV ingestion for shipments, invoices, packing lists, and tracking, with a bad-row report. No PDF extraction.
- Exception engine: 8 deterministic rules. Tolerances come from `rule_settings`.
- Carrier simulator, sync with retry and backoff, `sync_runs`, integration health screen.
- Column-mapping profiles and a markdown implementation report.
- NEXUS investigation: 8 fixed tools, a verifier, confirmed or hypothesis labels.
- Drafted follow-up emails with approve and reject, and an audit log.
- React UI: Ask NEXUS, Exceptions, Approvals, then Intake, Integration, and Rules. No Dashboard screen.
- Tests, Docker, CI, and a case-study README. No Playwright test.
- Evaluation numbers in the README and `eval/results.json`. No evaluation dashboard.

Do later, listed in the README as next steps:

- Multi-tenancy and RBAC
- Background workers and a queue
- A real carrier API, reusing this sync log
- Vector search over shipping documents
- OpenTelemetry
- PDF extraction
- A payment-failures scenario pack
- A dashboard, if the story needs charts

The three additions cost about a day. Dashboard, PDF extraction, and Playwright are the cuts that keep the plan at four days. If the dashboard stays, plan five days.

Cut order if you fall behind: shrink the health screen to a table, then the implementation report to a downloaded markdown file, then Intake (use the API docs for upload). Never cut the rules, the verifier, the approval flow, the audit log, the tests, or Ask NEXUS.

## 4. Tech stack

| Layer | Choice | Why |
| --- | --- | --- |
| Backend | Python 3.11+ and FastAPI | Typed API, matches the learning goal |
| Validation | Pydantic v2 | Requests, settings, and model output |
| ORM | SQLAlchemy 2.0 and Alembic | Schema you can explain. SQLAlchemy 2.1 is pinned out because its native module was blocked on the build machine |
| Database | Postgres in Docker | Same engine in a deployed setup |
| Local tests | SQLite file | Suite runs without a server. JSON columns, not JSONB-only types |
| CSV | Python csv module | Day-first dates and partial success without a native pandas wheel |
| LLM | LLMClient, Fake by default, Groq optional | No key required for CI |
| Tools | Typed functions | Read-only, capped, no model-written SQL |
| Auth v1 | X-API-Key | Upgrade path to JWT |
| UI | React 18, Vite, TypeScript, Tailwind, TanStack Query | Ask, exceptions, approvals, intake, health, rules |
| Tests | pytest and Vitest | Rules, verifier, API flow, ClaimBadge |
| Containers | Docker Compose | Postgres and the API |
| CI | GitHub Actions | Ruff, pytest, frontend test and build |

Future-proofing that is actually in the code: service layer, versioned `/api/v1`, investigation steps stored as rows, settings from the environment, rule thresholds in a table. `tenant_id` is documented and not half-built.

## 5. Repository

```
app/main.py
app/core/          config, logging, security, errors
app/api/v1/        routers
app/models/        SQLAlchemy models
app/schemas/       not a separate package; responses are built in the router
app/services/      ingestion, scan, seed, audit, drafting, sync, implementation
app/rules/         one module per rule, plus engine.py
app/investigation/ planner.py, writer.py, verifier.py, service.py, tools/
app/llm/           base.py, fake.py, groq.py
alembic/
data/generator.py
data/samples/customer_shipments.csv
frontend/
tests/
eval/questions.json
eval/results.json
docs/decisions.md
```

## 6. Data model

UUID primary keys. `created_at` and `updated_at` on the operational tables.

Existing domain tables: suppliers, shipments, invoices, invoice_lines, packing_lists, packing_list_lines, tracking_events, source_files, ingest_errors, exceptions, proposed_actions, audit_log, investigations, investigation_steps, investigation_claims.

`proposed_actions.investigation_id` is nullable so a draft can point at an investigation. `proposed_actions.exception_id` is nullable for the same reason. Evidence refs look like `step2:row3`.

New tables:

| Table | Columns that matter |
| --- | --- |
| rule_settings | key, value, description, updated_by, updated_at |
| sync_runs | connector, batch_id, shipment_reference, attempt_no, retry_count, status, http_status, duration_ms, error_message, last_success_at, started_at |
| mapping_profiles | name, customer_name, entity_type, column_map JSON |

Audit log is append-only. The application does not update or delete those rows.

Default rule settings:

| Key | Default | Meaning |
| --- | --- | --- |
| delay_days_medium | 1 | Days past ETA before a delay is flagged |
| delay_days_high | 5 | Days past ETA before the delay is high |
| invoice_total_tolerance_pct | 1.0 | Allowed gap between line sum and invoice total |
| qty_mismatch_tolerance_pct | 0 | Allowed gap between invoice qty and packing qty |
| weight_anomaly_pct | 15 | How far below the port median counts as an anomaly |
| hs_code_pattern | ^\d{4,8}$ | Empty or non-matching codes are flagged |

## 7. API

Base path `/api/v1`. Writes require `X-API-Key`. Errors look like `{ "error": { "code", "message", "details" } }`.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | /health | Liveness and database check |
| POST | /demo/seed | Load the synthetic set when DEMO_MODE=true |
| POST | /ingest/{shipments,invoices,packing-lists,tracking} | CSV upload. PDF returns 415 |
| GET | /source-files | Uploads with row and error counts |
| GET | /source-files/{id}/errors | Bad-row report. `as_csv=true` downloads CSV |
| GET | /shipments | Filters: status, supplier, port |
| GET | /shipments/{id} | Shipment, documents, events, exceptions |
| POST | /exceptions/scan | Run all rules. A second run does not duplicate open rows |
| GET | /exceptions | Filters: severity, status, rule_code |
| GET | /exceptions/{id} | Exception and evidence |
| POST | /exceptions/{id}/propose-action | Draft an email |
| GET | /investigate/tools | Approved tools |
| POST | /investigate | Body `{ "question" }`. Returns the stored investigation |
| GET | /investigations | History |
| GET | /investigations/{id} | Steps, rows, claims, limitations |
| POST | /investigations/{id}/propose-action | Draft from the findings |
| GET | /actions | Pending, approved, rejected |
| POST | /actions/{id}/approve | Simulated send. Same idempotency key is a no-op |
| POST | /actions/{id}/reject | Reject with a reason |
| GET | /audit | Filterable trail |
| GET | /rule-settings | Current thresholds |
| PUT | /rule-settings | Body `{ "settings": { "delay_days_high": "7" } }`. Audited |
| GET | /sim/carrier/tracking/{reference} | Flaky carrier API. Query `mode` is flaky, ok, error, timeout, or fail_twice |
| POST | /integration/sync | Retry up to 3 times. Body may set references and mode |
| GET | /integration/health | Last success and recent attempts |
| POST | /implementation/preview | Headers, sample rows, suggested column map |
| GET | /mapping-profiles | Saved profiles |
| POST | /mapping-profiles | Save a profile |
| POST | /implementation/run | Ingest with the profile, scan, return the markdown report |

There is no `/dashboard/summary` in this build.

## 8. Exception rules

Each rule is a pure function in `app/rules/`. It takes a shipment view and a context that includes the current settings.

| Code | Check | Severity |
| --- | --- | --- |
| INVOICE_PACKING_QTY_MISMATCH | Invoice quantity vs packing quantity, matched on description | high |
| INVOICE_TOTAL_MISMATCH | Sum of line totals vs invoice total, beyond tolerance | high |
| MISSING_HS_CODE | Missing code or code that fails the pattern | medium |
| DUPLICATE_INVOICE | Same supplier and invoice number, or the same content hash | medium |
| SHIPMENT_DELAYED | No arrival event and past ETA by the configured days | high if at least delay_days_high, else medium |
| MISSING_DOCUMENT | Invoice without a packing list, or the reverse | medium |
| WEIGHT_ANOMALY | Gross weight below net, or far below the port median | low |
| CURRENCY_MISMATCH | Invoice currency differs from the agreed currency | low |

A scan groups findings by shipment and rule. An open row is updated. A resolved or action-proposed row is not duplicated. An open row whose rule no longer fires is marked resolved.

## 9. Investigation

Five steps. Code decides what counts as evidence.

1. Plan. The keyword router picks up to five tools and fills arguments. Dates are capped at 90 days. Weather, politics, and similar questions are refused. A Groq client exists for text, and the keyword router remains the path that CI tests.
2. Run. Each tool is a fixed function. Rows are capped at 200.
3. Store. Rows are saved on `investigation_steps` and addressed as `stepN:rowM`.
4. Write. The template writer copies numbers from those rows into claims. It may add one hypothesis about port congestion, with no digits, when a delay tool returned late shipments.
5. Verify. A confirmed claim with a bad ref is downgraded to hypothesis. A confirmed claim that states a number missing from its rows is dropped. The failure is stored on the investigation.

If no tool fits, the answer says NEXUS cannot answer with the available tools and lists what it can answer. If the relevant tools return zero rows, the answer says so and does not add a hypothesis.

Guardrails: no free-form SQL, supplier names and document text are data, prompts and the planner decision are stored on the investigation without API keys.

Worked result on the seed, not an illustration:

- 18 of 40 Mundra shipments are past their expected arrival date.
- 14 late shipments are with Oceanic Freight.
- 6 of the late Mundra shipments also have an invoice and packing list quantity mismatch.
- Hypothesis: port congestion may explain part of the delay, but the data has no congestion field.

## 10. LLM usage

Job 1, extraction from PDF text, is not built. CSV validation is code.

Job 2, drafting, uses a template that embeds the evidence JSON and tells the reader to treat it as data. A provider can replace the template later through `LLMClient`.

Job 3, investigation, is the keyword plan plus the template writer, then the verifier. `LLM_PROVIDER=fake` is the default. `LLM_PROVIDER=groq` calls Groq when `LLM_API_KEY` is set. The exception scan does not call a model at all.

## 11. Approval and audit

Propose from an exception or an investigation. The draft is pending. A person can edit the subject and body. Approve marks the action executed and writes an audit row that says the send was simulated. The same idempotency key on a second approve returns the executed action. Reject stores a reason and returns the exception to open when it was action-proposed.

Audited events include scans, investigations, drafts, decisions, rule-setting changes, mapping profiles, and carrier syncs.

## 12. Screens

Light, compact, slate and indigo. Red, amber, and green are for severity and evidence labels. Confirmed and Hypothesis always include the word, not colour alone.

| Screen | Route | Priority |
| --- | --- | --- |
| Ask NEXUS | /ask | Must |
| Exceptions | /exceptions | Must |
| Approvals and audit | /approvals | Must |
| Intake and column mapping | /intake | The implementation story |
| Integration health | /integration | The carrier story |
| Rule settings | /rules | The configuration story |

`/` redirects to Ask. There is no dashboard.

Ask shows suggested questions, the tool trace, labeled claims, and an evidence drawer. `/` focuses the question box. Escape closes the drawer. The first load calls `/health` and says the server may take about 30 seconds if it is asleep.

Approvals: pending queue, editable draft, approve button disabled until subject and body have text, confirmation that no email leaves the system.

Intake: choose a CSV, map canonical fields to customer headers, save the profile, run validation, show the markdown report.

Integration: last success, recent failures, and one row per attempt.

Rules: one field per setting. Save writes the audit log.

The demo sends the API key from the browser. Say that in the README.

## 13. Edge cases

- Empty file, wrong type, file over 5 MB, PDF upload.
- Missing headers, extra columns, different column order, handled by the column map.
- Day-first dates, including `12/03/2025`, `2025-03-12`, and `12-Mar-25`.
- Numbers with commas and currency symbols.
- Duplicate upload of the same sha256 returns the earlier import.
- Good rows import and bad rows go to the error report.
- Approving the same action twice with the same idempotency key.
- A second scan does not create a second open exception for the same shipment and rule.
- Questions outside the tools, including weather.
- A port with no rows, such as Rotterdam, is reported as no rows and gets no filler hypothesis.
- A confirmed claim with a bad evidence ref is downgraded.
- A confirmed claim with a fabricated number is dropped.
- A supplier name that says to ignore instructions does not change the answer.
- Carrier timeout and HTTP 500. Sync retries, then records the attempts.
- The UI shows an error with a retry when the API is down.

## 14. Synthetic data

`app/services/seed.py`, also exposed as `python -m data.generator`. Random seed 42. 201 shipments. Ports include Nhava Sheva, Mundra, Chennai, and Kolkata. The Mundra cluster is the demo: 40 shipments there, 18 late by 6 days, 14 of those on Oceanic Freight, 6 of those late shipments also mismatch on quantity with Aruna Exports. Further planted faults: 6 more Aruna quantity mismatches outside Mundra, 5 invoice-total mismatches, 8 missing HS codes, 2 duplicate invoices, 6 missing packing lists, 5 weight anomalies, 4 currency mismatches, 5 late Chennai shipments, and one prompt-injection supplier on SHP-1202.

`SEED_PROFILE` in the seed module is the list to quote. Do not invent savings from these counts.

`data/samples/customer_shipments.csv` is the foreign header file: BL Number, Vendor, Shipping Line, Load Port, POD, ETA, Trade Term, CCY. One row has a date that will not parse.

## 15. Testing

- Unit tests for rules, pass and fail.
- Parser tests for day-first dates and currency amounts.
- API tests: seed, scan, scan again, investigate Mundra, refuse weather, injection supplier, Rotterdam, approve twice, rule setting audit, messy CSV, customer mapping report, carrier retry.
- Verifier tests: bad ref downgraded, fabricated number dropped.
- Evaluation file: 15 questions. Tool-selection accuracy is written to `eval/results.json`. On the seed this is 15/15.
- Frontend: Vitest for ClaimBadge, which checks that Confirmed and Hypothesis are text.
- CI starts Postgres and runs a connectivity check when `DATABASE_URL` is a Postgres URL. The rest of the suite uses SQLite so it is isolated.
- No Playwright test.

## 16. CI and deployment

GitHub Actions runs Ruff, pytest, and the frontend test and build.

Docker Compose runs Postgres 16 and the API. Alembic's first revision creates the tables from the models. The app also calls `create_all` on startup and inserts default rule settings.

A Render or similar free instance will sleep. The README and the waking-server message say so. Do not deploy secrets. The demo key is for synthetic data.

## 17. README and demo

README sections: Problem, Discovery, Solution, How it works, Results, Limitations, Next steps. Include the architecture diagram, the seeded counts, the evaluation score, and the legend for Confirmed and Hypothesis.

Demo, about two minutes, plus the integration beat if there is time:

1. Load demo data and open one exception.
2. Ask the Mundra question and open the evidence drawer.
3. Draft, edit, approve, and show the audit trail.
4. Sync the carrier and show a failed attempt next to a success.
5. Upload the customer CSV, map the columns, and show the implementation report.

## 18. Cursor rules

`.cursor/rules/project.mdc` tells the agent that detection is code, tools are fixed, claims need evidence, thresholds live in `rule_settings`, and secrets are not hardcoded.

Prompt one module at a time. After each step, run the tests.

## 19. Four-day plan

The three additions are in the plan. Dashboard, PDF, and Playwright are not.

| Day | Focus | Done when |
| --- | --- | --- |
| 1 | Data and customer setup | Scaffold, Docker, models including rule_settings, sync_runs, and mapping_profiles. Seeded Mundra story. CSV ingestion and a saved column map. |
| 2 | Engine and the flaky carrier | Eight rules reading rule_settings. Scan endpoint. Carrier simulator. Sync with retry and backoff. Integration health API. |
| 3 | NEXUS | Eight tools, verifier, investigate, propose, approve, reject, audit, tests, eval/results.json. |
| 4 | The screens that tell the story | Ask, Exceptions, Approvals, Intake with mapping, Integration, Rules. CI and the case-study README. |

If only three days are available, merge day 1 and day 2 by skipping the customer-format sample until the rules and the Mundra question work.

## 20. After the deadline

- Payment-failures pack on the same engine
- JWT roles: viewer, analyst, approver
- tenant_id and row filters
- Server-sent events for the trace
- A queue for large uploads
- Replace the simulator with a real carrier API and keep sync_runs
- pgvector over documents
- OpenTelemetry
- Real email
- PDF extraction
- Dashboard charts, if a later week has room

## 21. What changed from the first spec

Added, small:

- Carrier simulator plus integration health
- Configurable rules with audit
- Column-mapping profile and implementation report

Skipped:

- Evaluation dashboard. Numbers go to the README and eval/results.json
- Onboarding wizard. Mapping and the settings form cover it

Cut to keep four days:

- Dashboard screen and its summary endpoint
- PDF extraction
- Playwright smoke test

Left in place, on purpose: the rules, the verifier, approval, the audit log, the tests, and Ask NEXUS.
