# Production document storage (S3-compatible)

Status: the application code is tested against a **simulated** S3 server (moto) only. Nothing in this
document has been verified against a real provider. See `MARITERA_FINAL_FUNCTIONAL_AUDIT.md`.

## 1. Bucket
- Create a **private** bucket (block all public access) in the same region as the API.
- Enable **versioning**. Versioning is the second layer of recovery behind the app's soft delete: an object
  that is purged or overwritten by mistake can still be restored from its previous version.
- Enable **default encryption** (SSE-S3 `AES256`, or SSE-KMS). The app also sends
  `ServerSideEncryption` on every upload (`DOCUMENT_STORAGE_SSE`, default `AES256`; `aws:kms` for KMS;
  `none` only for providers that reject the header, such as some R2/B2 endpoints).
- Apply `docs/storage/bucket-policy.json` (TLS only, no unencrypted uploads) and
  `docs/storage/lifecycle.json` (noncurrent versions expire after 90 days; adjust to your retention policy).

## 2. Credentials (least privilege)
Create a dedicated IAM user or access key for the API with only `docs/storage/iam-policy-app.json`
(`PutObject`/`GetObject`/`DeleteObject` on the key prefix, `ListBucket` on the bucket). It must **not** have
`s3:PutBucketPolicy`, `s3:DeleteBucket`, `s3:PutLifecycleConfiguration`, `s3:DeleteObjectVersion` or any other
administrative action. Use a separate, rarely used admin identity for bucket configuration.
If you store objects under a prefix other than `documents/`, change the `Resource` accordingly.
Rotate the key by creating a second key, updating `DOCUMENT_STORAGE_ACCESS_KEY` / `_SECRET_KEY` in Render,
redeploying, verifying uploads, then deleting the old key.

## 3. Application settings
| Variable | Value |
|---|---|
| `DOCUMENT_STORAGE_BACKEND` | `s3` |
| `DOCUMENT_STORAGE_BUCKET` | `maritera-documents-production` |
| `DOCUMENT_STORAGE_ENDPOINT` | provider endpoint (blank for AWS) |
| `DOCUMENT_STORAGE_REGION` | provider region (`auto` for R2) |
| `DOCUMENT_STORAGE_ACCESS_KEY` / `DOCUMENT_STORAGE_SECRET_KEY` | the key from section 2 |
| `DOCUMENT_STORAGE_SSE` | `AES256` |

`APP_ENV=production` refuses to start with local-disk storage. `/health` and `/ready` report
`storage.status`; an unreachable bucket makes downloads return 503 (not 500) and does not corrupt data.

## 4. Delete, recovery and retention
- `DELETE /api/v1/documents/{id}` (admin) is a **soft delete**: the row is hidden (`deleted_at`) and the object is
  kept. `POST /api/v1/documents/{id}/restore` undoes it.
- `DELETE /api/v1/documents/{id}?purge=true` removes the row and then the object (the object is deleted only after
  the database commit succeeds, so a failed commit never leaves a row without bytes).
- Re-uploading identical bytes for a soft-deleted document replaces the deleted copy.
- Soft-deleted documents are kept until purged. Purge old ones on a schedule:
  `python scripts/reconcile_storage.py --purge-deleted 30` (30 days; choose your policy).

## 5. Consistency and orphans
A failed upload can leave an object without a row (the object is written before the row commits; a rollback
removes it, a crash between the two cannot). `python scripts/reconcile_storage.py` lists
orphaned objects (older than 1 hour, so in-flight uploads are never touched) and rows whose bytes are missing
(exit code 1). Add `--delete-orphans` to remove orphans. Run it weekly as a Render cron job and after any restore.

## 6. Backup and restore
1. Database: Neon/managed point-in-time recovery, plus a nightly `pg_dump -Fc`.
2. Objects: versioning plus cross-region or second-provider replication for disaster recovery.
3. Restore drill (do this before go-live and quarterly): restore the database dump to a new database, restore or
   point at the versioned bucket, start the API, run `python scripts/reconcile_storage.py`, download one document
   of each type and compare its SHA-256 with `documents.sha256`.
