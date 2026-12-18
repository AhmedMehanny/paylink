# Settlement reconciliation

## Upload format

Upload one UTF-8 CSV file with this exact header:

```csv
external_reference,amount,transaction_date
payment-reference,350.00,2026-12-16T12:30:00+02:00
```

The amount must be a non-negative decimal with exactly two fractional digits.
The transaction date must be an ISO datetime with a timezone offset. Duplicate
`external_reference` rows, invalid values, or a different header are rejected
with HTTP 422 before anything is saved.

## Rules

- Match file rows to PayLink payments by `external_reference`.
- Compare the file amount with `payment.bill_amount`, using decimal arithmetic.
- `Unknown` + listed with the same bill amount becomes `AUTO_COMPLETED`,
  capturing the existing hold.
- `Unknown` + absent from a complete file, when created on or before the cutoff,
  becomes `AUTO_FAILED` and then `Refunded`; the hold is released once.
- An incomplete file never causes missing-payment actions.
- Payments created after the cutoff are ignored until a later settlement run.
- A `Failed` or `Refunded` payment listed by the biller becomes
  `STATUS_MISMATCH`, regardless of amount. The item remains `OPEN` and its
  discrepancy reason includes the PayLink status, PayLink amount, and file
  amount. Reconciliation does not change the payment, hold, or ledger for this
  case.
- A `Completed` payment absent from a complete file becomes `MISSING` for
  support review only.
- A listed amount difference becomes `AMOUNT_MISMATCH` for support review only.
- A listed reference not found in PayLink becomes `UNMATCHED` for support
  review only.
- `MATCHED` is used only for a listed `Completed` payment whose bill amount
  equals the file amount.
- A second upload for the same biller and settlement date returns HTTP 409;
  it cannot charge or release the same payment again.

If no cutoff is supplied, the upload uses the end of the settlement date in
`Africa/Cairo`. A supplied cutoff must be an ISO datetime with an offset.

## Endpoints

### `POST /reconciliation/settlements`

Multipart form fields:

- `file`: the CSV file
- `biller`: biller label
- `settlement_date`: `YYYY-MM-DD`
- `cutoff`: optional ISO datetime with offset
- `is_complete`: optional boolean, defaults to `true`

Returns HTTP 201 with `settlement_id`, `counts_by_result` (including zero
counts), and `automatic_changes`.

### `GET /reconciliation/settlements/{id}/report`

Returns the report rows with item `id`, external reference, result, expected
amount, file amount, discrepancy reason, and review status. Expected amount is
the PayLink bill amount; it is null when the file reference has no matching
payment. Returns HTTP 404 for an unknown settlement ID.

### `POST /reconciliation/items/{id}/review`

JSON body:

```json
{"reviewer": "support-1", "reason": "Checked against biller records"}
```

Both fields are required and may not be blank. A successful request sets the
item to `REVIEWED` and stores the supplied reviewer and reason with the review
timestamp. Returns HTTP 404 for an unknown item ID.

## Current limitations

The API has no authentication or authorization. The `reviewer` value is
provided by the caller and is not independently verified. A successful review
now appends an `audit_logs` row in the same transaction, including the supplied
reviewer, reason, timestamp, and old/new review status. The actor identity is
therefore recorded but remains caller-asserted until authentication is added.
Payments do not store a biller identity; reconciliation therefore matches by
`external_reference` only, while `biller` is the label provided with the
settlement upload.
