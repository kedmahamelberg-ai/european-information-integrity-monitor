# Moldova official-source certificate chain

On 7 December 2026 the `gov.md` handshake supplied its `*.gov.md` leaf
and Certum Trusted Root CA, but omitted **Certum DV TLS G2 R39 CA**.
Both Python and verified curl failed with unable-to-get-local-issuer errors.

The reviewed public intermediate is bundled in
`config/certificates/certum-dv-tls-g2-r39.pem`. Its DER SHA256 is
`83c0a5a76844c840dfaf820ffd02adf6573a26823ef6af758a3384a0ac044083`,
published in the [CA's official certificate list](https://www.certum.eu/en/cert_expertise_root_certificates/).
The [issuer repository](https://certumdvtlsg2r39ca.repository.certum.pl/certumdvtlsg2r39ca.cer)
served matching bytes over normally verified HTTPS.

Only HTTPS requests to `gov.md` and `www.gov.md` load that intermediate.
The context retains system roots, certificate/hostname/expiry verification,
and explicitly disables partial-chain acceptance. No root or server leaf is
added as a trust exception. A changed intermediate hash fails closed. Other
source hosts use their original transport. No runtime CA download is needed.

Offline crypto regressions use the captured public leaf and independently
fingerprint-matched public root as test fixtures. They prove that the missing
intermediate is necessary, the completed chain validates, a wrong hostname
and expired leaf fail, and the intermediate alone is insufficient as a root.
The fixture time does not change production expiry validation.

Local verified HTTP access then returned403. A read-only probe on the existing
GitHub runner independently returned403 for three exact saved official URLs,
with zero model calls. This proves the TLS stage is repaired, not that the
source is accessible or collection is current. The native bodies and possible
index.php alias remain unverified; no record, alias or collection cutoff is
changed. The experimental probe does not become a recurring workflow.

HTTP403 remains a genuine source-access failure, with independent verification
required. The regression explicitly checks that it is not retried through an
insecure path or treated as a successful read. Keep collection held until an
approved official route returns the complete original. Do not equate TLS
validation with source availability or retry a model from a certificate-only result.
