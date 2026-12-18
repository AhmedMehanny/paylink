# ElectroCo API v2 change report

## Adapter change evidence

The initial ElectroCo adapter commit is `767f71abe54741d2c6894713530f4fc689b8d25b`.
The real output of `git diff --name-only 767f71a^ 767f71a` is:

```text
src/billers/electroco.py
tests/test_electroco_adapter.py
```

This narrow adapter commit changed no Accounts, Payments, Fees, or Notifications
files. It is the evidence for the isolated adapter addition.

## End-to-end integration scope

The later integration/hardening commit is `4a8586e7b7f1f284d4aa7cab8a21a7a7e752d6f3`.
The real output of `git diff --name-only 4a8586e^ 4a8586e` is:

```text
Dockerfile
docker-compose.yml
mock_billers/aquaco.py
src/billers/electroco.py
src/billers/registry.py
src/billers/topupnet.py
src/payments/gateways.py
tests/test_biller_payment_integration.py
tests/test_electroco_adapter.py
```

This broader integration changed `src/payments/gateways.py`. Therefore, the
isolated adapter addition satisfies the zero-protected-module criterion, but
the full wiring change does not satisfy a strict interpretation that the
end-to-end ElectroCo v2 change touch no Payments files. This distinction must
remain explicit in the final report.

The code path registers ElectroCo in `src/billers/registry.py:9` and resolves
it from `src/payments/router.py:28` through the payment service. The adapter
implements the `BillerGateway` contract in `src/billers/electroco.py:25`.
The mock is included in Compose. These are implementation facts; this report
does not claim a fresh integration run.

## HC-8 and automated evidence

The brief's HC-8 requires adding a new biller using only a new integration and
configuration, with existing modules unchanged. Related tests currently found
by source search are:

- `tests/test_biller_payment_integration.py:77` checks that the default
  resolver selects the real adapters.
- `tests/test_biller_payment_integration.py:85` covers an ElectroCo v2
  successful payment with fees and agent commission.
- `tests/test_biller_payment_integration.py:128` covers refusal/refund.
- `tests/test_biller_payment_integration.py:165` covers a timeout retaining
  funds in Unknown.

`tests/test_hc8_dynamic_biller.py::test_test_only_biller_uses_existing_payment_lifecycle`
registers a test-only gateway and supplies its fee rule through
`PAYLINK_FEE_RULES_JSON`. The API payment reaches `Completed`, records the
expected state sequence, captures its hold, and creates exactly one debit;
the existing ElectroCo, AquaCo, and TopUpNet default fees are also asserted.
For deployment configuration, a new rule can be supplied as JSON, for example
`PAYLINK_FEE_RULES_JSON={"TestUtility":{"type":"fixed","amount":"2.50"}}`;
the gateway factory is registered through `register_gateway` in the biller
integration layer.
`test_hc8_dummy_biller_change_diff_is_test_only` creates a temporary Git
repository, adds the synthetic adapter and fee configuration under
`tests/fixtures/hc8/`, runs `git diff --name-only HEAD^ HEAD`, and asserts the
change contains no files under Accounts, Payments, or Fees. This isolates the
dummy-biller acceptance change from the generic extension-point code in this
branch. The branch itself separately changes only the three approved
registration/configuration files in those modules.

This is automated evidence that the existing payment lifecycle accepts a new
gateway and that a test-only biller fixture is isolated. It does not claim a
new production provider adapter was added or that the earlier end-to-end
ElectroCo v2 change avoided Payments; the broader integration diff above still
contains `src/payments/gateways.py`. Verification on this branch: `ruff check .`
reported `All checks passed!`; the full pytest run reported `266 passed, 3
skipped` and `81.48%` coverage.

## Protocol and implementation summary

The ElectroCo adapter is a REST/JSON `BillerGateway`. The implementation sends
API version 2, signs the request method, path, and exact body using
HMAC-SHA256, converts EGP decimal amounts to integer piasters, and maps
responses to success, definite refusal, or inconclusive status. The mock
validates the signature and version and stores payment references in memory.
References: `src/billers/electroco.py`, `src/billers/gateway.py`,
`mock_billers/electroco.py`, and `tests/test_electroco_adapter.py`.

## Limitations

- The adapter's development secret must not be used for production; production
  deployment needs managed secret injection and rotation.
- The adapter contract has send/status operations; bill inquiry exposed by the
  mock is not shown as a typed payment-gateway operation.
- The mock's in-memory paid-reference store is not durable provider-side
  idempotency.
- A previous ElectroCo load profile sent meter `1001`, which the payment
  schema rejects because it requires at least five digits. Its 6,000 HTTP 422
  responses created no payments and are not throughput evidence.
- Real-provider interoperability and a fresh controlled ElectroCo v2 change
  experiment remain unverified.
