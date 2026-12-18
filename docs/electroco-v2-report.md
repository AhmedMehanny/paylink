# ElectroCo v2 change report

## Result

ElectroCo v2 is implemented as a REST/JSON `BillerGateway` adapter. The adapter sends `X-API-Version: 2`, signs the HTTP method, path, and exact request body with HMAC-SHA256, and converts EGP decimal amounts to integer piasters. It maps successful payment/status responses to `SUCCESS`, definite 4xx payment refusal to `FAILED`, and transport errors, 408/409/429, or server errors to an inconclusive result so a timeout does not release held funds prematurely.

The adapter is registered through the biller resolver and configured by `ELECTROCO_BASE_URL` and `ELECTROCO_API_SECRET`. Compose points it at the ElectroCo mock. The mock validates the version/signature, exposes bill inquiry and payment routes, and keeps payment references idempotent in memory.

## Change scope and modifiability evidence

| Change set | Paths changed | Protected domain files (Accounts, Payments, Fees, Notifications) | What this demonstrates |
| --- | --- | ---: | --- |
| Initial ElectroCo adapter, commit `767f71a` | `src/billers/electroco.py`, `tests/test_electroco_adapter.py` | 0 | The provider-specific adapter was introduced without editing those modules. |
| Follow-up adapter and integration work, commits `528261b` and `4a8586e` | Adapter/mock hardening, `src/billers/registry.py`, Compose/Docker, generic payment gateway and route/service/repository wiring, integration tests | Payments files were changed | End-to-end provider selection and callback integration needed generic Payments wiring. This broader integration does not meet a strict zero-Protected-File criterion. |

Therefore, the narrow adapter addition meets the zero-file criterion; the full end-to-end v2 delivery does not if all adjacent payment wiring is counted in the ElectroCo change set. A reproducible acceptance check should report both scopes and use `git diff --name-only <baseline>..<candidate>` with a protected-path filter. The historical commit comparison is evidence of the implementation path, not a new controlled change experiment.

## Existing verification coverage

`tests/test_electroco_adapter.py` contains cases for the v2 version header and HMAC signature, piaster conversion, invalid decimal precision/type, 422 error mapping, inconclusive status codes, transport timeout, and payment-status mapping. `tests/test_biller_payment_integration.py` covers API-to-adapter behavior. This report does not claim a fresh test run; run the suite locally before delivery.

## Limits and follow-up

- The adapter default secret is a development value. Production must inject a managed secret and rotate it; never deploy the mock credential.
- The payment adapter contract has `send` and `get_status`, but no typed bill-inquiry operation, although the mock exposes `/bills/{meter}`. Customer bill inquiry is not demonstrated by this adapter contract.
- The mock stores paid references in process memory, so it is suitable for local integration exercises, not durable biller-side idempotency.
- The load diagnosis' ElectroCo-only profile used meter `1001`; Payments rejected its four-character input because the schema requires at least five characters. All 6,000 requests returned 422 and created no payments. That run is invalid as throughput evidence; correct the profile and rerun.
- Real-provider interoperability, secret management, retries against a live ElectroCo endpoint, and throughput remain unverified.

## Sources

Code: `src/billers/electroco.py`, `src/billers/gateway.py`, `src/billers/registry.py`, `mock_billers/electroco.py`, `docker-compose.yml`. Tests: `tests/test_electroco_adapter.py` and `tests/test_biller_payment_integration.py`. Change history: `767f71a`, `528261b`, and `4a8586e`. Load evidence: `docs/nfr-results.md`.
