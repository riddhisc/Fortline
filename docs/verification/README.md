# Verification evidence

Scripts and raw logs from the local verification runs described in `MARITERA_FINAL_FUNCTIONAL_AUDIT.md`.

- The scripts contain absolute sandbox paths and are a **reference**, not a turnkey runner.
- Values such as `E2e-admin-pass-123` and `fortline-client-api-key-0123456789` are **throwaway test values** used only against disposable local databases and
  local processes. They are not real credentials and protect nothing. Never reuse them.
- Everything here was run on a local machine. None of it is verification of a real S3 provider, ClamAV signature database, LLM provider, Render, or Portline staging.
- Logs from earlier code revisions are kept as run; the audit states which revision each belongs to.
