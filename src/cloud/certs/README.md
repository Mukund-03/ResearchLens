# Supabase PostgreSQL trust root

`supabase-prod-ca-2021.crt` is the public Supabase Root 2021 CA, downloaded on
2026-11-10 over verified HTTPS from:

https://supabase-downloads.s3-ap-southeast-1.amazonaws.com/prod/ssl/prod-ca-2021.crt

SHA-256 of the downloaded PEM file:
`700723581420dd1ac98fd7e9ac529f0ef210eadcaf87fc868a3ad7d114c2f3b7`.

This is a public certificate, not a private key or credential. The API supplies
it to libpq for hosted Supabase `verify-full` / `verify-ca` connections when no
`sslrootcert` URL option or `PGSSLROOTCERT` environment value was supplied.
Explicit operator configuration always takes precedence; no TLS mode is changed.
Non-Supabase hosts use their existing configuration. Nothing is downloaded at
application startup or in the parser subprocess.

For certificate rotation or a different project CA, download the certificate
from the project's Database Settings → SSL Configuration and set `sslrootcert`
or `PGSSLROOTCERT` to that file on the runtime host. Verify the chain and hostname
with `python -B -m src.cloud.check --live`; keep `sslmode=verify-full`.

Reference: https://supabase.com/docs/guides/platform/ssl-enforcement
