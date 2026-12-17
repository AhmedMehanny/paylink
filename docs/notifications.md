# Notifications

PayLink queues a notification when a payment reaches `Completed`, `Failed`, or
`Unknown`. An `Unknown` message says the payment is still being processed and
that its amount remains held. Re-entering the same outcome does not create a
second notification for the same payment and channel.

Payment notifications use SMS and Push by default. The `NOTIFICATION_ENABLED_CHANNELS`
setting accepts a comma-separated list of `sms`, `push`, and `email`; for
example, `sms,email,push` enables all three mock channels. Email stays disabled
by default because customer registration does not collect email addresses.
SMS uses `customer.mobile_number`; Push uses the customer ID. Email remains a
mock channel and also uses the customer ID until an email address is collected.
Each channel is handled independently, so a provider failure does not stop the
other channels.

Notifications are persisted with the payment outcome. Provider delivery runs in
the separate `notification-worker` and cannot change payment state, wallet
balances, or ledger entries. Each notification gets one initial attempt and up
to three retries. After four failed attempts its status becomes `Undelivered`.
The retry interval defaults to 60 seconds and is configured with
`NOTIFICATION_RETRY_INTERVAL_SECONDS`. The worker polls every 5 seconds by
default; set `NOTIFICATION_WORKER_POLL_SECONDS` to change that interval.

The SMS, email, and Push providers are mocks. They do not contact external
services. Set `NOTIFICATION_MOCK_FAIL_CHANNELS` to a comma-separated list such
as `sms` or `sms,email` to simulate provider failures. Failed deliveries are
retried independently and every attempt is recorded.

Messages include the payment total and external reference. They use neutral
wording such as “your bill payment” when the biller name is not available; the
message helper accepts an optional `biller_name` for a later biller integration.
Customer-facing text never includes a mock provider name.

Run `alembic upgrade head` before starting the API and notification worker. The
Docker Compose setup runs the migration service before both services start.
