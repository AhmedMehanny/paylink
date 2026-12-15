# Notifications

PayLink records one notification for each channel when a payment is completed or
fails: SMS, email, and push. Notifications are written in the same database
transaction as the payment outcome. The payment request does not call a delivery
provider, so a provider outage cannot roll back a completed payment or change its
ledger entries.

The `notification-worker` service polls pending messages and handles each channel
independently. Each message gets one initial attempt and up to three retries. A
success changes its status to `Sent`; four failed attempts change it to
`Undelivered`. Every attempt records its time, status, and error. The default
retry interval is 60 seconds and can be changed with
`NOTIFICATION_RETRY_INTERVAL_SECONDS`. The worker's polling interval defaults to
5 seconds and can be changed with `NOTIFICATION_WORKER_POLL_SECONDS`.

## Local mock providers

The current SMS, email, and push senders are mocks. They log successful delivery
and do not contact external services. To simulate a provider outage, set
`NOTIFICATION_MOCK_FAIL_CHANNELS` to a comma-separated list such as `sms` or
`sms,email`; the worker will retry those channels and mark them `Undelivered`
after the configured attempts. Other channels continue independently.

Payment and customer records currently do not identify the selected biller or
store email addresses and push tokens. For now, messages use the configurable
`NOTIFICATION_MOCK_BILLER_NAME` (default `Mock Biller`) and the mock senders use
the customer ID. Replace these placeholders after the team agrees on the data
contract and provider integrations.

Run `alembic upgrade head` before starting the API and notification worker. The
Docker Compose setup runs the migration service before both services start.
