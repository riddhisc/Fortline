# Decisions

## Why rules instead of a model for detection

A wrong exception is a false alarm to a supplier. The eight rules are pure functions with unit tests. Changing a threshold changes the outcome in a way you can explain. A model can still write the email. It cannot decide that the row is an exception.

## Why the model does not write SQL

Investigation tools are typed functions with a 200-row cap and a 90-day window. The planner may only name those tools. That keeps a prompt-injection string in a supplier name from becoming a query.

## Why every confirmed number has to appear in a row

The verifier drops a confirmed claim when a number in the sentence is not in the cited rows, and it downgrades a claim whose evidence ref does not exist. Hypotheses are allowed to be unproven, and they are labeled that way.

## Why Postgres, with SQLite for local tests

Postgres is the production engine, in Docker and in CI when `DATABASE_URL` points at it. Local tests use a temporary SQLite file so the suite runs without a database server. JSON columns are used instead of Postgres-only JSONB so both engines work.

## Why CSV parsing does not use pandas

The cleaning rules are small: day-first dates, currency symbols, and partial success. The Python `csv` module does that without a native extension. Pandas wheels were blocked by application control on the machine this was built on.

## Why the carrier sync calls the simulator in-process

The flaky carrier API is a route in the same FastAPI app, so a sync request can curl it. Calling that route over HTTP from the same worker can deadlock a single process. Sync therefore calls the simulator function the route uses, with the same timeout and error contract, and records every attempt. The HTTP route is still there to hit by hand.

## Why thresholds are rows, not settings.py constants

A customer will say "flag delays after seven days, not five." `rule_settings` is that change. The form writes an audit row with the old and new value. The rules already took the numbers as parameters.

## Why dashboard, PDF, and Playwright came back

Spec (1) restored them after the four-day core was green. The dashboard is KPI + Recharts only. PDF extraction uses pdfplumber with a pypdf fallback and only for invoices and packing lists. Playwright covers upload → ask → approve; local Windows Application Control can block Chromium, so CI is the reliable runner.

## Why Break it is a process flag

The carrier simulator is in-process. Toggle state is memory on the API worker, audited when changed, and good enough for a demo. A real customer would put connector config in the database.
