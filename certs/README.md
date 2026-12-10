# Supabase database certificate

`prod-ca-2021.crt` is the public root CA that signs the Supabase connection
pooler certificate. It contains no private key and no project details. Public
certificates are safe to commit; they only let the client check the server.

| | |
|---|---|
| Subject / issuer | `CN=Supabase Root 2021 CA, O=Supabase Inc` (self-signed root) |
| Valid until | 26 April 2031, 10:56:53 UTC |
| SHA-256 fingerprint | `80:70:25:AD:50:D4:ED:21:9D:2C:9C:7D:29:9C:00:4F:82:4E:B0:0C:F7:F6:5A:FE:F6:07:D0:7B:72:E6:CA:FA` |

Source: the certificate download in the Supabase dashboard
(Database Settings -> SSL Configuration). The same file is served at
<https://supabase-downloads.s3-ap-southeast-1.amazonaws.com/prod/ssl/prod-ca-2021.crt>.

`app/db.py` loads this file with the public certificate list, so the pooler
connection is encrypted and checked. If Supabase gives you a new root, download
it from the dashboard and replace this file. To use a file from another path, set
`PG_SSL_CA_BUNDLE` in `.env`.
