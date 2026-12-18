# PayLink final demo script (8 minutes)

The course brief requires an 8-minute video showing a bill paid through a mock
biller, a failed payment refunded, and the pipeline deploying. Record these
flows against the final merged commit. Do not narrate an expected state as a
result: show the actual API response, ledger/balance evidence, and Actions
status from the recording.

## Prepare before recording

- Start the final commit's Compose stack and wait until the app health endpoint
  and required mock services are healthy.
- Use a synthetic customer with a funded wallet. Record that customer's actual
  ID and confirm the balance can cover both payments. Do not put real personal
  data in the recording.
- Open Swagger at `http://localhost:8000/docs` and the Actions page for the
  final commit in separate tabs.
- Have a screen showing the repository commit SHA and the current final tag,
  if the tag has been created by the owner.
- Keep the API key header and payment payload visible in Swagger. Use a new
  idempotency key for each payment.

## Run of show

| Time | Screen and action | Narration / evidence |
| --- | --- | --- |
| 0:00-0:35 | Show repository and final commit SHA. | Introduce PayLink as a wallet bill-payment backend and state that this recording uses a synthetic customer and local mock biller services. |
| 0:35-1:15 | Show Compose services and `GET /health` response. | Point out the API, database, broker and mock billers. Show the health response actually returned by the final stack. |
| 1:15-2:00 | Show Swagger's `POST /payments` schema and the customer balance endpoint. | Explain that the payment request includes customer, biller, subscriber number and bill amount, and the idempotency header protects repeats. Use the prepared customer ID; do not display credentials. |
| 2:00-3:15 | Set ElectroCo mock to success, then submit the successful payment. | In PowerShell, configure the mock: `curl.exe -X POST http://localhost:9001/control -H "Content-Type: application/json" -d '{"mode":"ok","delay":0}'`. Submit a payment for the prepared customer with biller `ElectroCo`, subscriber `10001`, and bill amount `350.00`. Use a fresh idempotency key. Show the actual status, fee, total, and payment ID from the response. |
| 3:15-4:05 | Open `GET /payments/{payment_id}/events` and `GET /accounts/{customer_id}/balance`. | Show the recorded lifecycle and resulting balance. Do not claim a ledger amount that is not visible in the response or database evidence. |
| 4:05-4:35 | Set ElectroCo mock to refusal. | Run `curl.exe -X POST http://localhost:9001/control -H "Content-Type: application/json" -d '{"mode":"refuse","delay":0}'`. Show the mock control response. |
| 4:35-5:45 | Submit a second payment for the same synthetic customer with a new idempotency key. | Use biller `ElectroCo`, subscriber `10001`, and bill amount `100.00`. Show the actual API response, then fetch its payment events and balance. The expected behavior from the integration test is `Refunded`; state this as demonstrated only if the live response confirms it. |
| 5:45-6:10 | Reset the mock to success. | Run the same control command with `mode` set to `ok`, so the local mock is left in its normal mode. |
| 6:10-7:40 | Show GitHub Actions for the final commit. | Show the real lint/test/build result and, on a push to `main`, the self-hosted deployment job if it ran. Open deployment logs and the health-check result. The deploy job is configured only for pushes to `main`; if no deployment run exists, disclose that instead of implying one ran. |
| 7:40-8:00 | Return to the project and summarize. | State the verified demo outcomes and any targets still unmet, including the recorded load result if discussing performance. |

## Live values to fill from the recording

- Final commit SHA: `TO FILL BY AUTHOR`
- Customer ID and starting balance: `TO FILL BY AUTHOR`
- Successful payment ID, response status, fee and total: `TO FILL BY AUTHOR`
- Refused/refunded payment ID, final status and resulting balance: `TO FILL BY AUTHOR`
- Actions run URL/status and deployment health response: `TO FILL BY AUTHOR`

Do not publish the video until all author fields are replaced with values
visible in the recording. If any step fails, retain the real failure in the
report and record a new take only after the cause is understood.
