# Reconciliation

## Result values

`STATUS_MISMATCH` identifies a payment that PayLink marks `Failed` or
`Refunded` even though its external reference appears in the settlement file.
The item remains `OPEN` for support review, and `discrepancy_reason` records the
PayLink status, PayLink bill amount, and file amount. This applies whether the
two amounts are equal or different. The reconciliation process does not change
the payment status, hold, or ledger entries for this case.
