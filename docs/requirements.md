# Requirements Pack — PayLink Backend

## 0. Conventions & ID Ranges

- **User Story IDs:**
  - `US-01` to `US-30`: Accounts, Wallet, Payments, and Biller Integrations.
  - `US-31` to `US-60`: Fees, Fraud Controls, Notifications, Support, Admin, Audit, and Catalog.
- **User Story Template:** Every user story follows `As a <role>, I want <capability>, so that <benefit>` with a linked `FR` or `HC` ID, MoSCoW priority, and testable `Given / When / Then` acceptance criteria containing exact numeric thresholds.

---

## 1. Domain Glossary

- **Payment States:**
  - `Initiated`: Payment request created; pending fraud, limit, and balance checks.
  - `FundsHeld`: Total amount (bill + fee) reserved from available balance to held balance.
  - `Rejected`: Payment denied due to failed fraud checks, limit violations, or insufficient funds (Final state).
  - `SentToBiller`: Payment request dispatched to the external biller.
  - `Completed`: Biller confirmed payment; held funds finalized and fees/commissions recorded (Final state).
  - `Failed`: Biller refused the payment, or reconciliation confirmed the biller never received it.
  - `Unknown`: Biller did not respond within the 10-second timeout; funds remain held pending retries or reconciliation.
  - `Refunded`: Held funds returned to the wallet's available balance after `Failed` (Final state).
- **Wallet Tiers & Account Statuses:**
  - `Basic`: Default customer wallet tier upon registration (`5,000.00 EGP` daily spending limit; `10,000.00 EGP` single-payment limit).
  - `Verified`: KYC-upgraded customer wallet tier (`30,000.00 EGP` daily spending limit; `10,000.00 EGP` single-payment limit).
  - `Blocked`: Suspended wallet status preventing bill payments until unblocked by support or until the 10-minute velocity block expires.
- **Core Domain Entities:**
  - `Wallet`: Customer or agent EGP account holding `AvailableBalance` and `HeldBalance`.
  - `Ledger`: Append-only list of financial entries; wallet balances are always computed by summing ledger entries.
  - `Hold`: Temporary reservation of funds before biller confirmation.
  - `IdempotencyKey`: Unique client-generated key ensuring duplicate requests execute only once.
  - `SettlementFile`: Daily list of confirmed payments sent by a biller for `Reconciliation`.
  - `Velocity`: Fraud-control rule blocking an account for 10 minutes if more than 5 payments occur within 60 seconds.
  - `Undelivered`: Notification terminal status after 3 failed delivery retry attempts.
- **Billers:** `ElectroCo` (Electricity - REST/JSON), `AquaCo` (Water - SOAP/XML), `TopUpNet` (Mobile Top-up - Async REST + Callback), `NetCo` (Internet - Daily Batch CSV, optional).

---

## 2. Problem Summary

PayLink is an electronic bill-payment and digital wallet platform operating in Egypt that enables individuals to settle utility bills—including electricity, water, mobile top-ups, and internet services—either directly through a mobile application or via authorized retail agents. By digitizing routine payments, PayLink eliminates the inconvenience of physical queues for customers while ensuring utility providers (billers) receive fast, verified, and accurate settlements. The platform generates revenue through transaction service fees while sharing a portion as commission with participating agents.

Because PayLink holds customer funds in digital wallets, strict financial integrity and high reliability are critical. The backend system must guarantee zero duplicate charges, prevent negative wallet balances under concurrent requests, and safely handle real-world integration failures such as slow responses, asynchronous callbacks, and daily batch reconciliations. Furthermore, the architecture must remain modular and extensible so new billers or updated provider APIs can be integrated with minimal changes to the core domain logic.

---

## 3. Stakeholders

| Stakeholder | Role & Interest in PayLink |
| :--- | :--- |
| **Customer** | Registers an account, tops up their EGP digital wallet, runs bill inquiries, pays utility bills, tracks transaction history, and receives payment notifications. |
| **Agent** | Operates a PayLink terminal at a retail shop to top up customer wallets or pay bills on their behalf, earning a 40% commission from the service fee on completed payments. |
| **Billers (Utility Providers)** | External companies (`ElectroCo`, `AquaCo`, `TopUpNet`, `NetCo`) that provide bill details, process incoming payment requests across different protocols, and send daily settlement files. |
| **Support Employee** | Investigates payment statuses by reference ID, reviews nightly reconciliation discrepancies, approves post-completion refund requests, and blocks/unblocks suspicious accounts. |
| **System Admin** | Manages the biller catalog (adding, editing, or disabling services), updates fee structures, limits, and promotional periods without redeployment, and monitors daily financial totals. |
| **PayLink Management** | Oversees platform profitability (service fees vs. agent commissions), regulatory compliance, auditability, and system resilience during peak monthly billing periods. |

---

## 4. User Stories

### 4.1 Accounts and Wallet (`US-01` to `US-06`)
> **US-01: Customer Registration and Basic Wallet Creation**
> * **Linked Requirement:** FR-1
> * **Priority:** Must
> * **Story:** As a new customer, I want to register using my full name, Egyptian mobile number, and National ID, so that I receive a basic EGP digital wallet.
> * **Acceptance Criteria:**
>   * **Given** a valid full name, an 11-digit Egyptian mobile number (`010`, `011`, `012`, or `015`), and a unique 14-digit National ID not yet registered, **When** the customer submits registration, **Then** a new `Wallet` is created at `Basic` tier with `AvailableBalance = 0.00 EGP`, `HeldBalance = 0.00 EGP`, a single-payment limit of `10,000.00 EGP`, and a daily spending limit of `5,000.00 EGP`.
>   * **Given** a mobile number or National ID that already exists in the system, or an invalid format (e.g., National ID not equal to 14 digits), **When** registration is submitted, **Then** the request is rejected with a validation/duplicate account error and no wallet is created.

> **US-02: Wallet Tier Upgrade via KYC Verification**
> * **Linked Requirement:** FR-2
> * **Priority:** Should
> * **Story:** As a basic-tier customer, I want to upgrade my wallet to `Verified` tier through KYC verification, so that I can make larger daily bill payments.
> * **Acceptance Criteria:**
>   * **Given** an active customer with a `Basic` wallet (`5,000.00 EGP` daily limit), **When** KYC verification succeeds, **Then** the wallet tier is upgraded to `Verified` and the daily spending limit increases to `30,000.00 EGP`.
>   * **Given** a wallet is currently `Blocked`, **When** a tier upgrade is requested, **Then** the request is rejected and the wallet remains `Blocked`.

> **US-03: Wallet Top-Up via Supported Channels**
> * **Linked Requirement:** FR-4
> * **Priority:** Must
> * **Story:** As a customer, I want to top up my wallet via a simulated bank card or an authorized agent's cash deposit, so that I have available funds to pay bills.
> * **Acceptance Criteria:**
>   * **Given** an active customer wallet with `AvailableBalance = 100.00 EGP`, **When** a `250.00 EGP` top-up succeeds via `simulated card`, **Then** a credit entry of `250.00 EGP` is appended to the `Ledger` and `AvailableBalance` becomes `350.00 EGP`.
>   * **Given** an active customer wallet with `AvailableBalance = 100.00 EGP`, **When** an authorized agent completes a `250.00 EGP` `agent cash` deposit for the customer, **Then** a credit entry of `250.00 EGP` is appended to the `Ledger` and `AvailableBalance` becomes `350.00 EGP`.
>   * **Given** a top-up amount of `0.00 EGP` or a negative value, **When** the top-up is submitted, **Then** the request is rejected and no `Ledger` entry is recorded.

> **US-04: Ledger-Based Balance Inquiry**
> * **Linked Requirement:** FR-3 / FR-5
> * **Priority:** Must
> * **Story:** As a customer, I want to view my current available balance and held balance, so that I know how much money I can spend or have reserved in pending payments.
> * **Acceptance Criteria:**
>   * **Given** a wallet has `Ledger` credit entries totaling `500.00 EGP`, completed debit entries totaling `150.00 EGP`, and active `Hold` entries totaling `80.00 EGP`, **When** the customer queries their balance, **Then** the system computes from the `Ledger` and returns `AvailableBalance = 270.00 EGP` and `HeldBalance = 80.00 EGP`.
>   * **Given** a wallet has no `Ledger` entries, **When** the balance is queried, **Then** the system returns `AvailableBalance = 0.00 EGP` and `HeldBalance = 0.00 EGP`.

> **US-05: Chronological Transaction History**
> * **Linked Requirement:** FR-3
> * **Priority:** Must
> * **Story:** As a customer, I want to view my past wallet transactions in chronological order, so that I can track my top-ups, payments, fees, and refunds.
> * **Acceptance Criteria:**
>   * **Given** a wallet has multiple top-ups, bill payments, and refunds recorded in the `Ledger`, **When** the customer requests their transaction history, **Then** the system returns all entries ordered chronologically with timestamps, transaction types, amounts (to 2 decimal places), and current payment statuses.
>   * **Given** a wallet has no transactions yet, **When** the history is requested, **Then** an empty list is returned without error.

> **US-06: Concurrent Payment Prevention (No Negative Balance)**
> * **Linked Requirement:** HC-4
> * **Priority:** Must
> * **Story:** As the PayLink backend system, I want to serialize concurrent balance reservations on the same wallet, so that two simultaneous payment requests can never drive the wallet balance below zero.
> * **Acceptance Criteria:**
>   * **Given** a wallet has `AvailableBalance = 100.00 EGP`, **When** two concurrent payment requests each requiring `80.00 EGP` (bill + fee) arrive at the exact same millisecond, **Then** one request transitions to `FundsHeld` (`AvailableBalance = 20.00 EGP`, `HeldBalance = 80.00 EGP`) and the second request is `Rejected` due to insufficient funds.
>   * **Given** the second request is `Rejected`, **When** the `Ledger` is audited, **Then** zero debit or `Hold` entries exist for the rejected request and `AvailableBalance` never drops below `0.00 EGP`.

### 4.2 Payments and Biller Integration (`US-07` to `US-20`)
> **US-07: Bill Inquiry Across Supported Billers**
> * **Linked Requirement:** FR-8
> * **Priority:** Must
> * **Story:** As a customer or agent, I want to run a bill inquiry by selecting a biller and entering a subscriber account number, so that I can verify the exact amount due before paying.
> * **Acceptance Criteria:**
>   * **Given** an active biller (`ElectroCo`, `AquaCo`, or `TopUpNet`) and a valid subscriber number, **When** a bill inquiry is requested, **Then** the system queries the biller and returns the subscriber name, due amount in EGP (to 2 decimal places), service fee (`2.50 EGP` for `ElectroCo`/`AquaCo`, or `1.5%` with `1.00 EGP` minimum for `TopUpNet`), and total payable amount.
>   * **Given** an invalid or non-existent subscriber number, **When** a bill inquiry is requested, **Then** the system returns a clear subscriber-not-found error without creating a payment record.

> **US-08: Payment Initiation and Two-Step Funds Reservation**
> * **Linked Requirement:** FR-9
> * **Priority:** Must
> * **Story:** As a customer, I want to pay a utility bill from my wallet so that the required total is reserved first before contacting the external biller.
> * **Acceptance Criteria:**
>   * **Given** an active `Verified` wallet with `AvailableBalance = 500.00 EGP` and a `200.00 EGP` `ElectroCo` electricity bill with a `2.50 EGP` fee (`202.50 EGP` total), **When** the customer initiates payment, **Then** the payment transitions from `Initiated` to `FundsHeld` (`AvailableBalance = 297.50 EGP`, `HeldBalance = 202.50 EGP`) before dispatching to `ElectroCo`.
>   * **Given** a wallet with `AvailableBalance = 150.00 EGP` for a `202.50 EGP` total payment, **When** payment is initiated, **Then** the payment transitions directly to `Rejected` and balances remain unchanged.

> **US-09: Synchronous Bill Payment via ElectroCo (REST/JSON)**
> * **Linked Requirement:** FR-15
> * **Priority:** Must
> * **Story:** As a customer, I want to pay my `ElectroCo` electricity bill via its synchronous REST/JSON API, so that my payment is confirmed immediately.
> * **Acceptance Criteria:**
>   * **Given** a payment is in `FundsHeld` (`202.50 EGP`) for `ElectroCo`, **When** the system sends the JSON request and `ElectroCo` returns HTTP `200` confirmed within `10 seconds`, **Then** the state transitions through `SentToBiller` to `Completed`, `HeldBalance` decreases by `202.50 EGP`, and a finalized debit entry is appended to the `Ledger`.
>   * **Given** `ElectroCo` returns an error response rejecting the bill reference, **When** received, **Then** the state transitions to `Failed` and automatically to `Refunded`.

> **US-10: Synchronous Bill Payment via AquaCo (SOAP/XML) and Rejection Handling**
> * **Linked Requirement:** FR-15 / HC-3
> * **Priority:** Must
> * **Story:** As a customer, I want to pay my `AquaCo` water bill via its SOAP/XML adapter, and receive an immediate refund and SMS notification if `AquaCo` rejects the bill.
> * **Acceptance Criteria:**
>   * **Given** a payment is in `FundsHeld` (`202.50 EGP`) for `AquaCo`, **When** the `AquaCo` adapter translates the request to SOAP/XML and receives a confirmed XML response within `10 seconds`, **Then** the payment transitions to `Completed` and the held funds are finalized in the `Ledger`.
>   * **Given** `AquaCo` returns a SOAP fault/error code refusing the payment, **When** parsed, **Then** the payment transitions to `Failed` and `Refunded`, releasing `202.50 EGP` back to `AvailableBalance` and sending an `SMS` notification with a clear failure reason.

> **US-11: Asynchronous Mobile Top-Up via TopUpNet (Async REST + Callback)**
> * **Linked Requirement:** FR-15
> * **Priority:** Must
> * **Story:** As a customer, I want to recharge my mobile balance via `TopUpNet`, so that my payment remains safely held until the provider sends its asynchronous success or failure callback.
> * **Acceptance Criteria:**
>   * **Given** a `50.00 EGP` mobile top-up (`51.00 EGP` total including the `1.00 EGP` minimum fee, since `1.5%` of `50.00` is `0.75 EGP`) is in `FundsHeld`, **When** PayLink sends the request and `TopUpNet` replies accepted, **Then** the payment transitions to `SentToBiller` and `51.00 EGP` stays in `HeldBalance` until the callback arrives.
>   * **Given** a `TopUpNet` payment is in `SentToBiller` (`51.00 EGP` held), **When** `TopUpNet` sends a valid success callback, **Then** the payment transitions to `Completed` and finalizes `51.00 EGP` in the `Ledger`.
>   * **Given** a `TopUpNet` payment is in `SentToBiller` (`51.00 EGP` held), **When** `TopUpNet` sends a valid failure callback, **Then** the payment transitions to `Failed` and `Refunded`, releasing `51.00 EGP` back to `AvailableBalance`.

> **US-12: Duplicate Asynchronous Callback Protection**
> * **Linked Requirement:** FR-14 / HC-6
> * **Priority:** Must
> * **Story:** As the PayLink backend system, I want to ignore and log duplicate callbacks for the same payment reference, so that a customer is never charged twice or refunded twice if a biller retries its webhook.
> * **Acceptance Criteria:**
>   * **Given** a `TopUpNet` payment has already reached `Completed` from an initial callback, **When** an identical duplicate success callback arrives for the same payment ID, **Then** the system ignores the duplicate, logs the duplicate callback event, and acknowledges HTTP `200` idempotently without modifying `AvailableBalance`, `HeldBalance`, or creating duplicate `Ledger` entries.
>   * **Given** a payment has already transitioned to `Refunded` after a failure callback, **When** a duplicate failure callback arrives, **Then** it is ignored and logged with no additional refund credit added to the `Ledger`.

> **US-13: Biller Timeout Handling (`Unknown` State) and Scheduled Retries**
> * **Linked Requirement:** FR-13 / HC-2
> * **Priority:** Must
> * **Story:** As the PayLink backend system, I want to mark timed-out biller calls (`10 seconds`) as `Unknown`, notify the customer that the payment is in progress, and retry safely at scheduled intervals (`1, 5, 15 minutes`).
> * **Acceptance Criteria:**
>   * **Given** a payment is in `SentToBiller` (`202.50 EGP` held), **When** `ElectroCo` fails to respond within `10 seconds` (e.g., responding after `12 seconds`), **Then** the payment transitions to `Unknown`, the customer is notified that the payment is still processing, and background status/retry checks are scheduled at `1 minute`, `5 minutes`, and `15 minutes` using the original external reference ID.
>   * **Given** a payment is in `Unknown` and a scheduled retry receives confirmation from the biller, **When** processed, **Then** the payment transitions to `Completed` and finalizes `202.50 EGP` without charging the wallet again.
>   * **Given** all 3 scheduled retries (`1, 5, 15 minutes`) complete without a definitive answer from the biller, **When** the final retry finishes, **Then** the payment remains in `Unknown` awaiting daily `Reconciliation`.

> **US-14: Automatic Release of Held Funds on Confirmed Failure**
> * **Linked Requirement:** FR-12 / Section 2.5
> * **Priority:** Must
> * **Story:** As a customer, I want any held funds to be automatically released back to my available balance if a payment fails, so that my money is never stuck indefinitely.
> * **Acceptance Criteria:**
>   * **Given** a payment with `102.50 EGP` (`100.00 EGP` bill + `2.50 EGP` fee) in `HeldBalance` transitions to `Failed` (either by explicit biller refusal or confirmed absence in daily reconciliation), **When** the failure handler executes, **Then** the payment transitions to `Refunded` (final state), `HeldBalance` decreases by `102.50 EGP`, and `AvailableBalance` increases by `102.50 EGP` with a corresponding `Ledger` release entry.
>   * **Given** a payment is already in `Refunded`, **When** any subsequent state transition is attempted, **Then** the transition is rejected because `Refunded` is a terminal state.

> **US-15: Single-Payment and Daily Wallet Limit Enforcement**
> * **Linked Requirement:** FR-18
> * **Priority:** Must
> * **Story:** As the PayLink backend system, I want to reject any payment that violates minimum, single-transaction, or tier-based daily spending limits, so that regulatory and risk thresholds are strictly enforced.
> * **Acceptance Criteria:**
>   * **Given** a `Basic` wallet (`5,000.00 EGP` daily limit) has already spent `4,200.00 EGP` today, **When** the customer initiates a `900.00 EGP` payment, **Then** the payment is `Rejected` with a daily-limit-exceeded reason and no `Hold` is created.
>   * **Given** any customer wallet (`Basic` or `Verified`, both subject to the `5.00 EGP` minimum and `10,000.00 EGP` single-payment limit), **When** a customer initiates a payment below `5.00 EGP` or above `10,000.00 EGP`, **Then** the payment is `Rejected` with a single-transaction-limit violation error.

> **US-16: Payment Request Idempotency via `IdempotencyKey`**
> * **Linked Requirement:** FR-10 / HC-1
> * **Priority:** Must
> * **Story:** As a client application, I want to send a unique `IdempotencyKey` with every payment request, so that retrying after a network drop returns the original payment result instead of creating a second charge.
> * **Acceptance Criteria:**
>   * **Given** a payment request with `IdempotencyKey = "req-991"` has already been processed, **When** a second identical request with `IdempotencyKey = "req-991"` arrives, **Then** the system returns the existing payment record and current status without creating a new `Hold` or calling the biller again.
>   * **Given** a request arrives with `IdempotencyKey = "req-991"` but a different bill amount or subscriber number than the original request, **When** validated, **Then** the system rejects the request with an idempotency payload mismatch error.

> **US-17: Strict Payment State Machine Enforcement**
> * **Linked Requirement:** FR-11 / Section 2.5
> * **Priority:** Must
> * **Story:** As the PayLink backend system, I want to enforce valid state transitions across all payment operations, so that terminal states (`Rejected`, `Completed`, `Refunded`) can never be overwritten or reversed illegally.
> * **Acceptance Criteria:**
>   * **Given** a payment is in `Completed`, **When** a late failure notification or retry attempts to transition it to `Failed`, **Then** the state machine blocks the transition and logs an invalid-transition warning.
>   * **Given** a payment is in `Initiated`, **When** an attempt is made to jump directly to `Completed` without passing through `FundsHeld` and `SentToBiller`, **Then** the transition is rejected.

> **US-18: No Automatic Refund While Payment is `Unknown`**
> * **Linked Requirement:** Section 2.5
> * **Priority:** Must
> * **Story:** As the PayLink backend system, I want to keep funds locked in `HeldBalance` while a payment is in `Unknown`, so that a customer is never prematurely refunded before we confirm the biller did not receive the payment.
> * **Acceptance Criteria:**
>   * **Given** a payment of `202.50 EGP` enters `Unknown` after a biller timeout, **When** retries are still pending or daily reconciliation has not yet confirmed non-receipt, **Then** `202.50 EGP` remains strictly in `HeldBalance` and no `Refunded` transition or credit entry is permitted.
>   * **Given** a payment is in `Unknown` and a subsequent callback or daily `Reconciliation` confirms the biller never received it, **When** marked `Failed`, **Then** the payment transitions to `Refunded` and releases `202.50 EGP` back to `AvailableBalance`.

> **US-19: Customer-Initiated Post-Completion Refund Workflow**
> * **Linked Requirement:** FR-27 (Decision #8)
> * **Priority:** Could
> * **Story:** As a customer, I want to request a refund for a `Completed` payment when a verified dispute occurs, so that a support employee can review and approve reimbursement with a full audit trail.
> * **Acceptance Criteria:**
>   * **Given** a payment is in `Completed` for `100.00 EGP` and the customer submits a refund dispute request, **When** a support employee reviews and approves the refund (per Decision #8), **Then** a compensating credit entry of `100.00 EGP` is appended to the customer's `Ledger` and an audit record capturing the support employee ID, timestamp, and reason is saved.
>   * **Given** a `Completed` payment has already been manually refunded, **When** a second refund request or approval is attempted on the same payment, **Then** the request is rejected to prevent double reimbursement.

> **US-20: Optional Internet Bill Payment via `NetCo` Daily Batch CSV**
> * **Linked Requirement:** Optional Biller (`NetCo` — Decision #9)
> * **Priority:** Could
> * **Story:** As a customer, I want to pay my `NetCo` internet bill through PayLink's daily batch CSV settlement (if enabled per Decision #9), so that my internet subscription is settled automatically.
> * **Acceptance Criteria:**
>   * **Given** `NetCo` batch billing is enabled (Decision #9) and a `NetCo` payment is in `FundsHeld`, **When** included in the daily batch CSV export, **Then** the payment transitions to `SentToBiller` and finalizes to `Completed` upon `NetCo`'s return confirmation file.
>   * **Given** `NetCo`'s return confirmation file rejects a subscriber record in the batch, **When** processed, **Then** the payment transitions to `Failed` and `Refunded`, releasing the held funds back to `AvailableBalance`.

### 4.3 Fees, Fraud, and Notifications (`US-31` to `US-39`)
> **US-31: Service Fee Calculation (Fixed, Percentage, Tiered)**
> * **Linked Requirement:** FR-16
> * **Priority:** Must
> * **Story:** As a customer, I want the service fee to be calculated by clear rules per biller type, so that I see the exact fee and total before I pay.
> * **Acceptance Criteria:**
>   * **Given** an `ElectroCo` or `AquaCo` bill of `350.00 EGP`, **When** the fee is calculated, **Then** the fee is a fixed `2.50 EGP` and the total is `352.50 EGP`.
>   * **Given** a `TopUpNet` top-up of `100.00 EGP`, **When** the fee is calculated, **Then** the fee is `1.5%` = `1.50 EGP` and the total is `101.50 EGP`.
>   * **Given** a `TopUpNet` top-up of `50.00 EGP` (`1.5%` = `0.75 EGP`), **When** the fee is calculated, **Then** the fee is `1.00 EGP` (minimum fee) and the total is `51.00 EGP`.
>   * **Given** an internet bill (tiered fee, `NetCo`) of `200.00 EGP`, **When** the fee is calculated, **Then** the fee is `2.00 EGP`.
>   * **Given** an internet bill (tiered fee, `NetCo`) of `200.01 EGP`, **When** the fee is calculated, **Then** the fee is `4.00 EGP`.

> **US-32: Promotion Period (Zero Fee for One Biller)**
> * **Linked Requirement:** FR-16 (Decision #6)
> * **Priority:** Must
> * **Story:** As a system admin, I want to set one promotion with a start date and an end date for one biller, so that customers pay a fee of `0.00 EGP` for that biller during the campaign.
> * **Acceptance Criteria:**
>   * **Given** a promotion for `AquaCo` from `2026-12-01` to `2026-12-07` (both dates inclusive, Africa/Cairo time), **When** a customer pays a `200.00 EGP` `AquaCo` bill on `2026-12-01`, `2026-12-03`, or `2026-12-07`, **Then** the fee is `0.00 EGP` and the total is `200.00 EGP`.
>   * **Given** the same promotion, **When** a customer pays an `AquaCo` bill on `2026-11-30` or `2026-12-08`, or an `ElectroCo` bill on `2026-12-03`, **Then** the normal fee of `2.50 EGP` applies.
>   * **Given** the promotion is stored as one record (one biller, one start date, one end date), **When** an admin saves a promotion with an end date earlier than the start date (e.g., start `2026-12-01`, end `2026-11-30`), **Then** the system rejects it; **And** a one-day promotion (start = end) is accepted.

> **US-33: Agent Payment and 40% Commission**
> * **Linked Requirement:** FR-17 (Decisions #7, #10, #15)
> * **Priority:** Should
> * **Story:** As an agent, I want to pay a bill on behalf of a customer from the customer's wallet and earn a commission, so that I am paid for serving customers at my terminal.
> * **Acceptance Criteria:**
>   * **Given** an agent pays a `350.00 EGP` `ElectroCo` bill (fee `2.50 EGP`) for a customer, **When** the payment reaches `Completed`, **Then** a commission of `40%` × `2.50` = `1.00 EGP` is credited to the agent's `Wallet` through a `Ledger` entry.
>   * **Given** an agent pays a `111.33 EGP` `TopUpNet` top-up (fee `1.67 EGP` after rounding), **When** the payment reaches `Completed`, **Then** the commission is `0.668` rounded half-up to `0.67 EGP`.
>   * **Given** an agent payment is in `SentToBiller`, `Unknown`, `Failed`, `Rejected`, or `Refunded`, **When** the commission is checked, **Then** no commission is credited (only `Completed` pays commission).
>   * **Given** a promotion makes the fee `0.00 EGP`, **When** an agent payment completes, **Then** the commission is `0.00 EGP` (40% of the fee actually charged).

> **US-34: Velocity Rule (More Than 5 Payments in 60 Seconds)**
> * **Linked Requirement:** FR-19 (Decisions #3, #4)
> * **Priority:** Should
> * **Story:** As PayLink management, I want an account that makes more than 5 payments in 60 seconds to be blocked for 10 minutes, so that bots and abuse cannot drain a wallet quickly.
> * **Acceptance Criteria:**
>   * **Given** an account made `5` payment attempts within `60 seconds` and all `5` were processed normally, **When** it makes a 6th attempt inside the same window, **Then** the 6th attempt is `Rejected` with the reason "too many payments" and the account is blocked for `10 minutes`.
>   * **Given** an account blocked by the velocity rule at `12:00:00`, **When** it tries to pay at `12:05:00`, **Then** the payment is `Rejected` with the reason "account blocked" and the block is not extended; **And When** it tries at `12:10:01`, **Then** the payment is accepted for normal processing.
>   * **Given** attempts counted for the velocity rule, **When** an attempt was `Rejected` (e.g., insufficient funds or single-payment limit), **Then** it still counts; **And** a repeated request with the same `IdempotencyKey`, or an attempt rejected only because the account is already blocked, is not counted.
>   * **Given** the fraud checks run as a chain, **When** a payment arrives, **Then** the order is: account blocked, single-payment limit (`5.00` to `10,000.00 EGP`), velocity, daily limit; the chain stops at the first failing rule and returns one clear reason.

> **US-35: Support Blocks and Unblocks an Account**
> * **Linked Requirement:** FR-21 (Decisions #12, #14)
> * **Priority:** Should
> * **Story:** As a support employee, I want to block and unblock a customer account, so that I can stop suspicious activity or restore a legitimate customer.
> * **Acceptance Criteria:**
>   * **Given** an active account, **When** support blocks it and enters a reason, **Then** the wallet status becomes `Blocked` and every new payment is `Rejected` with the reason "account blocked", while existing payments are not changed; **And** a block without a reason is refused.
>   * **Given** a `Blocked` account (blocked by support, or by the velocity rule less than `10 minutes` ago), **When** support unblocks it, **Then** the next `50.00 EGP` payment is accepted for normal processing immediately.
>   * **Given** any block or unblock action, **When** it is saved, **Then** an audit record stores the support employee ID, timestamp, and reason; **And** a user without the support role is refused and the status does not change.

> **US-36: SMS and Push Notification on Completion and Failure**
> * **Linked Requirement:** FR-22
> * **Priority:** Must
> * **Story:** As a customer, I want an SMS and a push message when my payment completes or fails, so that I always know what happened to my money.
> * **Acceptance Criteria:**
>   * **Given** a `350.00 EGP` `ElectroCo` payment (total `352.50 EGP`) reaches `Completed`, **When** the notification step runs, **Then** the customer receives one SMS and one push message containing the biller name, the total `352.50 EGP`, and the payment reference.
>   * **Given** an `AquaCo` payment reaches `Failed` after the biller returns an error code, **When** the notification step runs, **Then** the customer receives an SMS and a push message with a clear failure reason and a note that the held amount was released.
>   * **Given** a notification is sent or fails, **When** the payment state and `Ledger` are checked, **Then** the notification outcome never changes the payment state or any `Ledger` entry.

> **US-37: Notification Retry and `Undelivered` Status**
> * **Linked Requirement:** FR-23 (Decision #13)
> * **Priority:** Should
> * **Story:** As a support employee, I want failed SMS and email notifications to be retried 3 times and then marked `Undelivered`, so that temporary provider problems do not lose messages and permanent ones are visible.
> * **Acceptance Criteria:**
>   * **Given** the first SMS attempt fails and the 2nd attempt succeeds, **When** delivery is confirmed, **Then** the notification is marked `Sent` and no further attempts are made.
>   * **Given** the first attempt and all `3` retries fail (`4` attempts in total), **When** the last retry ends, **Then** the notification is marked `Undelivered`, no further attempt is made, and support sees each attempt with its time and the final `Undelivered` status in the payment history.
>   * **Given** the retry interval, **When** the system is configured, **Then** the interval is a configuration value and is not hard-coded.

> **US-38: SMS Provider Outage Does Not Affect Payment Completion**
> * **Linked Requirement:** HC-5
> * **Priority:** Must
> * **Story:** As a customer, I want my payment to complete even if the SMS provider is down, so that a notification problem never blocks or reverses my payment.
> * **Acceptance Criteria:**
>   * **Given** the SMS provider is down and `ElectroCo` confirms a `350.00 EGP` payment (total `352.50 EGP`), **When** the payment is processed, **Then** the payment reaches `Completed`, the `Hold` becomes a final charge in the `Ledger`, and the fee (and any commission) is recorded.
>   * **Given** the SMS provider stays down, **When** the `3` retries are used, **Then** the SMS is marked `Undelivered` while the payment stays `Completed`.
>   * **Given** the SMS fails and the push service works, **When** the notification step runs, **Then** the push message is still delivered (each channel is independent).

> **US-39: Exact Decimal Money and Rounding Rule**
> * **Linked Requirement:** Section 2.6 (Rounding) (Decision #10)
> * **Priority:** Must
> * **Story:** As PayLink management, I want all money to use exact decimal arithmetic with one rounding rule, so that no fee, commission, or balance has a floating-point error.
> * **Acceptance Criteria:**
>   * **Given** any money value (amount, fee, commission, balance, `Ledger` entry), **When** it is stored, calculated, or returned, **Then** it is an exact decimal with `2` decimal places, never floating point; **And** `0.10 + 0.20` equals exactly `0.30`, and the sum of `1,000` `Ledger` entries of `0.10 EGP` is exactly `100.00 EGP`.
>   * **Given** a `TopUpNet` top-up of `103.00 EGP`, **When** the fee is calculated (`1.5%` = `1.545`), **Then** it is rounded half-up once, at the end, to `1.55 EGP` (not `1.54`) and the total is `104.55 EGP`.
>   * **Given** a `TopUpNet` top-up of `33.33 EGP`, **When** the fee is calculated (`1.5%` = `0.49995`), **Then** it is rounded to `0.50 EGP` first and then the minimum fee applies, so the fee is `1.00 EGP`.

### 4.4 Support, Admin, Audit, and Biller Catalog (`US-40` to `US-48`)
> **US-40: Admin Manages Billers and Services**
> * **Linked Requirement:** FR-6
> * **Priority:** Must
> * **Story:** As a system admin, I want to add, edit, and disable billers and their services, so that the catalog always shows the companies PayLink can currently pay.
> * **Acceptance Criteria:**
>   * **Given** an admin adds the biller `ElectroCo` with the service "Electricity bill", the required input field "meter number", a minimum amount of `5.00 EGP`, and a maximum amount of `10,000.00 EGP`, **When** the admin saves it, **Then** the biller is created as active and appears in the catalog.
>   * **Given** an admin enters a minimum amount of `20.00 EGP` and a maximum amount of `10.00 EGP`, or a maximum above `10,000.00 EGP`, **When** the admin saves it, **Then** the request is rejected with a clear validation error and nothing is saved.
>   * **Given** an active biller, **When** an admin disables it, **Then** every new payment to that biller is `Rejected` with the reason "biller disabled", while payments already in `FundsHeld`, `SentToBiller`, or `Unknown` continue their normal life cycle.
>   * **Given** a user without the admin role, **When** they try to add, edit, or disable a biller, **Then** the request is refused and the catalog does not change.

> **US-41: Customer Views Billers and Required Input Fields**
> * **Linked Requirement:** FR-7 (Decision #16)
> * **Priority:** Must
> * **Story:** As a customer, I want to see the list of available billers and the input fields each one requires, so that I know what to enter before I run a bill inquiry.
> * **Acceptance Criteria:**
>   * **Given** `ElectroCo`, `AquaCo`, and `TopUpNet` are active, **When** the customer requests the biller list, **Then** the response contains the three billers, and each one shows its required input field (for example "meter number" for `ElectroCo` and "phone number" for `TopUpNet`) and its minimum and maximum amounts.
>   * **Given** `AquaCo` is disabled, **When** the customer requests the biller list, **Then** `AquaCo` is not in the list.
>   * **Given** a customer runs a bill inquiry for `ElectroCo` without the meter number, **When** the request is validated, **Then** it is refused with an error naming the missing field, no biller is called, and no payment record is created.

> **US-42: Admin Edits Fees and Limits Without Redeploy**
> * **Linked Requirement:** FR-24
> * **Priority:** Should
> * **Story:** As a system admin, I want to change fee and limit values without redeploying the system, so that business rules can change without a code release.
> * **Acceptance Criteria:**
>   * **Given** the `ElectroCo` fixed fee is `2.50 EGP`, **When** the admin changes it to `3.00 EGP`, **Then** the next inquiry for a `350.00 EGP` bill shows a fee of `3.00 EGP` and a total of `353.00 EGP`, with no restart or redeploy.
>   * **Given** the `Basic` daily limit is `5,000.00 EGP`, **When** the admin changes it to `6,000.00 EGP`, **Then** the next `Basic` payment is checked against `6,000.00 EGP`.
>   * **Given** a payment is already in `FundsHeld` with a fee of `2.50 EGP`, **When** the admin changes the fee to `3.00 EGP`, **Then** that payment keeps `2.50 EGP`; only new payments use `3.00 EGP`.
>   * **Given** an admin enters a negative fee, or a minimum payment above the maximum payment, **When** the admin saves it, **Then** the change is rejected and the old value stays active.

> **US-43: Support Searches a Payment by Reference**
> * **Linked Requirement:** FR-20
> * **Priority:** Must
> * **Story:** As a support employee, I want to search a payment by its reference and see its full history, so that I can answer a customer who asks what happened to a payment.
> * **Acceptance Criteria:**
>   * **Given** a `Completed` `ElectroCo` payment of `350.00 EGP` with a fee of `2.50 EGP`, **When** support searches by its reference, **Then** the result shows the biller, amount, fee, total `352.50 EGP`, the current state, and every state change with its timestamp (`Initiated`, `FundsHeld`, `SentToBiller`, `Completed`).
>   * **Given** the same payment, **When** support opens its history, **Then** it also shows the notification attempts and their final status (`Sent` or `Undelivered`).
>   * **Given** a reference that does not exist, **When** support searches, **Then** the system returns a clear "payment not found" message.
>   * **Given** a user without the support role, **When** they search by reference, **Then** the request is refused.

> **US-44: Audit Log for Money Movements and Admin Actions**
> * **Linked Requirement:** FR-25
> * **Priority:** Must
> * **Story:** As PayLink management, I want every money movement and every admin action to be written to an audit log with who, when, and why, so that any change can be traced and explained.
> * **Acceptance Criteria:**
>   * **Given** any money movement (top-up, hold, final charge, hold release, refund, commission), **When** its `Ledger` entry is saved, **Then** an audit record with the actor, timestamp, and reason is saved in the same transaction; if the audit record cannot be saved, the money movement is not saved either.
>   * **Given** an admin or support action (disabling a biller, changing a fee from `2.50 EGP` to `3.00 EGP`, blocking an account), **When** it completes, **Then** an audit record stores the user ID, timestamp, reason, and the old and new values.
>   * **Given** an existing audit record, **When** anyone tries to edit or delete it, **Then** the request is refused (the log is append-only).
>   * **Given** `100` `Ledger` entries created in a test run, **When** the audit log is compared with the `Ledger`, **Then** there are exactly `100` matching audit records (`100%` coverage).

> **US-45: Daily Reconciliation Report from the Settlement File**
> * **Linked Requirement:** FR-26 (Decisions #2, #5)
> * **Priority:** Should
> * **Story:** As a support employee, I want a daily report that compares PayLink's payments with the biller's settlement file, so that I can find and review differences.
> * **Acceptance Criteria:**
>   * **Given** an `ElectroCo` settlement file for `2026-12-03` (Africa/Cairo day) listing `120` payments, and PayLink has the same `120` payments as `Completed` with the same references and bill amounts, **When** the report runs, **Then** all `120` are matched and the number of differences is `0`.
>   * **Given** a payment is `Unknown` in PayLink and the file lists it, **When** the report runs, **Then** the payment becomes `Completed` and the report shows this change.
>   * **Given** a payment is `Unknown`, was created before the file cutoff, and is not in the (complete) file, **When** the report runs, **Then** it becomes `Failed` and then `Refunded` automatically, and the report shows this change.
>   * **Given** a payment was created after the file cutoff and is not in the file, **When** the report runs, **Then** it is not treated as missing and is checked in the next day's report.

> **US-46: Reconciliation Differences Flagged for Support Review**
> * **Linked Requirement:** HC-7 (Decision #5)
> * **Priority:** Must
> * **Story:** As a support employee, I want any difference between the settlement file and PayLink's records to be flagged in the report without an automatic change, so that I can review cases where money may have left PayLink.
> * **Acceptance Criteria:**
>   * **Given** the settlement file lists a `200.00 EGP` payment that PayLink has as `Failed` (or `Refunded` after its `Hold` was released), **When** the report runs, **Then** the difference is flagged for support review, and the payment state and the `Ledger` are not changed automatically.
>   * **Given** PayLink has a payment as `Completed` and the file (cutoff after the payment time) does not list it, **When** the report runs, **Then** it is flagged for support review with no automatic change.
>   * **Given** the file lists a bill amount of `150.00 EGP` while PayLink has `200.00 EGP` for the same reference, **When** the report runs, **Then** the difference is flagged as an amount mismatch showing both values.
>   * **Given** a flagged difference, **When** support marks it as reviewed with a reason, **Then** its status changes to reviewed and an audit record stores the support employee ID, timestamp, and reason.

> **US-47: Admin Views Daily Totals**
> * **Linked Requirement:** FR-28 (Decision #2)
> * **Priority:** Could
> * **Story:** As a system admin, I want to see the daily totals of payments, fees earned, commissions paid, and failures per biller, so that I can follow the platform's daily performance.
> * **Acceptance Criteria:**
>   * **Given** on `2026-12-03` (Africa/Cairo day) there are `3` `Completed` `ElectroCo` payments of `350.00 EGP` each (fee `2.50 EGP` each, one made by an agent) and `1` `Failed` `AquaCo` payment, **When** the admin opens the daily totals, **Then** the totals show `3` payments worth `1,050.00 EGP`, fees earned `7.50 EGP`, commissions paid `1.00 EGP`, and failures per biller `ElectroCo = 0` and `AquaCo = 1`.
>   * **Given** a day with no payments, **When** the admin opens the totals, **Then** all values are `0` or `0.00 EGP`, with no error.
>   * **Given** payments in `Rejected`, `Unknown`, or `SentToBiller`, **When** the totals are calculated, **Then** they are not counted in payments value, fees earned, or commissions paid.
>   * **Given** a user without the admin role, **When** they request the daily totals, **Then** the request is refused.

> **US-48: Add a New Biller Without Changing Existing Modules**
> * **Linked Requirement:** HC-8 / NFR-4 (Decision #9)
> * **Priority:** Must
> * **Story:** As PayLink management, I want a new biller to be added only through a new integration and configuration, so that existing modules stay unchanged and the risk of breaking money logic is low.
> * **Acceptance Criteria:**
>   * **Given** a new biller (for example `NetCo`, the documented extension) is added with one new adapter, its configuration (fee rule, limits, required fields), and its tests, **When** the change is reviewed, **Then** the diff contains only the Biller Integration module, configuration files, and new tests; no file in the Accounts, Payments, Fees, or Notifications modules is changed.
>   * **Given** the new biller is configured as active, **When** a customer requests the biller list, **Then** it appears with its required fields, and a payment to it follows the same life cycle (section 2.5) using its configured fee rule.
>   * **Given** the existing automated tests, **When** they run after the new biller is added, **Then** all of them pass without any change.

---

## 5. Non-Functional Requirements (NFRs)
## 5. Non-Functional Requirements (NFRs)

| ID | Quality Attribute | Target Metric | Measurement Method |
| :--- | :--- | :--- | :--- |
| NFR-1 | Correctness | `0` double charges and `0` negative balances. Every payment has exactly `1` final-charge `Ledger` entry, and `AvailableBalance` never drops below `0.00 EGP`. | Automated concurrency and duplicate tests run in CI: two concurrent payments on a wallet that covers only one (HC-4); `50` repeats of the same `IdempotencyKey` (HC-1); duplicate `TopUpNet` callbacks (HC-6). After each test, count final-charge `Ledger` entries per payment and check the minimum balance. |
| NFR-2 | Performance | `100` payments per second sustained for `60 seconds` (`6,000` payments) against the mock billers, with `0` server errors (HTTP 5xx) and with NFR-1 still holding after the run. | Load-test script (for example k6 or Locust) against the mock billers. The report states the measured rate, the number of errors, and the result of the balance check on all test wallets. |
| NFR-3 | Resilience | When one biller is down, payments to the other billers continue: `100%` of `AquaCo` and `TopUpNet` test payments reach their expected state within their normal response time (`AquaCo` `2` to `4` seconds). Payments to the failed biller become `Unknown` after `10 seconds` and their funds stay held. | Automated integration test: stop (or make unresponsive) the `ElectroCo` mock, then send `50` `AquaCo` and `50` `TopUpNet` payments plus `5` `ElectroCo` payments. Check the final states and the timings. |
| NFR-4 | Modifiability | Adding a biller (or applying the `ElectroCo` v2 change) changes `0` files in the Accounts, Payments, Fees, and Notifications modules. Only the Biller Integration module, configuration, and new tests change. | `git diff --name-only` between the commit before and after the change, checked against the module folders. The list of changed files is attached to the report (see US-48). |
| NFR-5 | Auditability | `100%` of money movements have an audit record with who, when, and why. | Automated test: create `100` `Ledger` entries (top-ups, holds, charges, releases, refunds, commissions), then compare the `Ledger` with the audit log. Expect exactly `100` matching records (see US-44). |
| NFR-6 | Testability | At least `70%` line coverage on domain logic, and at least `1` automated test for each of the `8` hard cases (HC-1 to HC-8). | Coverage report produced by the CI pipeline on every push. The pipeline fails below `70%`. The hard-case tests are listed by name in the report. |

**Traceability:** NFR-1 ↔ US-06, US-12, US-16; NFR-3 ↔ US-13, US-38; NFR-4 ↔ US-48; NFR-5 ↔ US-44; NFR-6 ↔ HC-1 to HC-8.

---

## 6. Priorities Overview (MoSCoW)

| Priority | Functional Requirements & Hard Cases | Rationale |
| :--- | :--- | :--- |
| **Must** | FR-1, FR-3, FR-4, FR-5, FR-6, FR-7, FR-8, FR-9, FR-10, FR-11, FR-12, FR-13, FR-14, FR-15, FR-16, FR-18, FR-20, FR-22, FR-25, and all Hard Cases (HC-1 to HC-8) & State Rules | Core financial integrity, mandatory biller flows, and automated test cases required for Phase 2. |
| **Should** | FR-2, FR-17, FR-19, FR-21, FR-23, FR-24, FR-26 | Important operational controls (KYC upgrade, agent commissions, velocity fraud check, admin config, reconciliation). |
| **Could** | FR-27, FR-28 | Value-added administrative reporting and post-completion manual refund workflows. |

---

## 7. Questions, Ambiguities, and Decisions


| # / D-ID | Question / Ambiguity | Decision | Decided By |
| :--- | :--- | :--- | :--- |
| 1 / D1 | Does the daily limit count the bill amount alone, or the amount plus the fee? | Bill amount only (without the fee), consistent with the single-payment limit. It sums `amount` of the day's payments in `FundsHeld`, `SentToBiller`, `Unknown`, and `Completed`, and excludes `Failed`, `Rejected`, and `Refunded`. | Contributor 2 |
| 2 / D2 | Does "day" start at 00:00 Cairo time, or is it the last 24 hours? | Calendar day in `Africa/Cairo` starting at `00:00`. Timestamps are stored in UTC and the timezone is a configuration value (no fixed `+2` offset). | Contributor 2 |
| 3 / D3 | Do `Rejected` payments count in the velocity rule? | Yes, every attempt counts, except (a) a repeat of an earlier `IdempotencyKey` and (b) an attempt rejected only because the account is already blocked (it does not extend the block). | Contributor 2 |
| 4 / D4 | Which check runs first: velocity or the daily limit? | Chain order: account blocked, single-payment limit (`5.00` to `10,000.00 EGP`), velocity, daily limit. The chain stops at the first failing rule. The order is a configuration value. | Contributor 2 |
| 5 / D5 | If reconciliation moves a payment from `Unknown` to `Failed`, is the `Hold` released automatically? | Yes, but only when the payment is `Unknown`, was created before the settlement file cutoff, and is missing from a complete file: it becomes `Failed` then `Refunded` and appears in the report. Any other difference (for example PayLink has `Failed` but the biller has the payment, or PayLink has `Completed` but the biller does not) is flagged for support with no automatic action (HC-7). | Contributor 2 |
| 6 / D6 | What if a promotion is set on more than one biller by mistake? | Impossible by design: the promotion is a single record (one biller, one start date, one end date). Validation: start date is not after end date, so a one-day promotion is allowed. | Contributor 2 |
| 7 / D7 | If the fee is `0.00 EGP` because of a promotion, is the agent commission `0.00 EGP`? | Yes. Commission is `40%` of the fee actually charged. | Contributor 2 |
| 8 / D8 | Does a refund of a `Completed` payment (`FR-27` / `US-19`) also recover funds from the biller, or reimburse from PayLink's settlement wallet only? | PayLink's side only: the customer is reimbursed by PayLink, and contacting the biller is out of scope (the biller contracts have no reversal API). The refund is a separate `Refund` record linked to the payment (`Completed` stays final), with reversing `Ledger` entries, support approval, and an audit record. Only the bill amount is refunded, not the fee (configurable). | Team |
| 9 | Will PayLink implement the optional `NetCo` daily batch CSV biller (`US-20`) in Phase 2? | No. `NetCo` is documented as a possible extension only, and may serve as the new-biller example for HC-8. | Team |
| 10 | How are percentage fees rounded (for example `1.5%` for mobile)? | `ROUND_HALF_UP` to `2` decimal places, once at the end, then the `1.00 EGP` minimum fee applies. The same rule applies to the agent commission. Example: `103.00 EGP` gives `1.545`, rounded to `1.55`. | Contributor 2 |
| 11 | What exact input validation rules apply to Egyptian mobile numbers (`010/011/012/015`, 11 digits) and National IDs (14 digits) in `US-01`? | Accepted: 11-digit Egyptian mobile starting with `010`, `011`, `012`, or `015`, and 14-digit numeric National ID. | Contributor 1 |
| 12 | When an account is `Blocked` (by support or by the 10-minute `Velocity` rule), does the block stop only bill payments, or also top-ups and tier upgrades? | **Proposed, needs team approval:** the block stops bill payments only (as written in US-34 and US-35). If approved, criterion 2 of `US-02` (upgrade rejected while `Blocked`) must be changed or removed. | Pending (Team) |
| 13 | What is the interval between notification retries? (The brief gives only the count: `3` retries.) | A configuration value. The team picks the default. | Contributor 2 |
| 14 | Can support unblock an account blocked by the velocity rule before the `10 minutes` end? | Yes, and the action is written to the audit log. | Contributor 2 |
| 15 | For an agent payment (`US-33`), which wallet is charged? | **Proposed, needs team approval:** the customer's wallet pays the bill and the fee. The agent only earns the commission. The brief does not say. | Pending (Team) |
| 16 | What are the required input field names for each biller? (The brief names only meter number and phone number.) | Fields are defined in the configuration of each biller (for example "meter number" for `ElectroCo` and "phone number" for `TopUpNet`). The team chooses the field for `AquaCo`. | Contributor 2 |
| 17 | If an admin changes a fee or limit, are payments already in `FundsHeld` affected? | No. The fee is fixed when the `Hold` is created. New values apply to new payments only. | Contributor 2 |
| 18 | Does the single-payment limit (`5.00` to `10,000.00 EGP`) apply to the bill amount or to the total with the fee? | **Proposed, needs team approval:** the bill amount, consistent with decision #1. | Pending (Team) |
