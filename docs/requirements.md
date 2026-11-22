# Requirements Pack — PayLink Backend

## 0. Document Conventions & Unified Glossary

### 0.1 Unified Glossary
To ensure consistency across requirements, UML/Mermaid diagrams, and code, all contributors must use the exact terms below:

* **Payment States (Section 2.5):**
  * `Initiated`: Payment request created; pending fraud and balance checks.[cite: 4]
  * `FundsHeld`: Total amount (bill + fee) reserved from available balance to held balance.[cite: 2, 4]
  * `Rejected`: Payment denied due to failed fraud checks, limit violations, or insufficient funds (Final state).[cite: 4, 5]
  * `SentToBiller`: Payment request dispatched to the external biller.[cite: 4]
  * `Completed`: Biller confirmed payment; held funds finalized and fees/commissions recorded (Final state).[cite: 2, 4, 5]
  * `Failed`: Biller refused the payment, or reconciliation confirmed the biller never received it.[cite: 4]
  * `Unknown`: Biller did not respond within the 10-second timeout; funds remain held pending retries or reconciliation.[cite: 4, 5]
  * `Refunded`: Held or charged funds returned to the wallet's available balance after failure/cancellation (Final state).[cite: 3, 4, 5]
* **Core Domain Entities:**
  * `Wallet`: Customer or agent EGP account holding `AvailableBalance` and `HeldBalance`.[cite: 3]
  * `Ledger`: Append-only list of financial entries; wallet balances are always computed by summing ledger entries.[cite: 3]
  * `Hold`: Temporary reservation of funds before biller confirmation.[cite: 2, 3]
  * `IdempotencyKey`: Unique client-generated key ensuring duplicate requests execute only once.[cite: 3, 6]
  * `SettlementFile`: Daily list of confirmed payments sent by a biller for `Reconciliation`.[cite: 3]
* **Billers:** `ElectroCo` (Electricity - REST/JSON), `AquaCo` (Water - SOAP/XML), `TopUpNet` (Mobile Top-up - Async REST + Callback), `NetCo` (Internet - Daily Batch CSV, optional).[cite: 3, 4, 8]



---

## 1. Problem Summary
<!-- Contributor 1: Write 2 paragraphs in our own words summarizing PayLink's business goal, financial accuracy constraints, and multi-biller integration challenge. -->

---

## 2. Stakeholders
<!-- Contributor 1: Add a table covering Customer, Agent, Support Employee, System Admin, Billers, and Management. -->

| Stakeholder | Role & Interest in PayLink |
| :--- | :--- |
| | |

---

## 3. User Stories

### 3.1 Accounts and Wallet (`US-01` to `US-06`)

### 3.2 Payments and Biller Integration (`US-07` to `US-19`)
> **US-07: Bill Inquiry Across Supported Billers**
> * **Linked Requirement:** FR-8
> * **Priority:** Must
> * **Story:** As a customer or agent, I want to run a bill inquiry by selecting a biller and entering a subscriber account number, so that I can verify the exact amount due before paying.
> * **Acceptance Criteria:**
>   * **Given** an active biller (`ElectroCo`, `AquaCo`, or `TopUpNet`) and a valid subscriber number, **When** a bill inquiry is requested, **Then** the system queries the biller and returns the subscriber name, due amount in EGP (to 2 decimal places), service fee, and total payable amount.
>   * **Given** an invalid or non-existent subscriber number, **When** a bill inquiry is requested, **Then** the system returns a clear subscriber-not-found error without creating a payment record.

> **US-08: Payment Initiation and Two-Step Funds Reservation**
> * **Linked Requirement:** FR-9
> * **Priority:** Must
> * **Story:** As a customer, I want to pay a utility bill from my wallet so that the required total is reserved first before contacting the external biller.
> * **Acceptance Criteria:**
>   * **Given** an active `Verified` wallet with `AvailableBalance = 500.00 EGP` and a `200.00 EGP` electricity bill with a `5.00 EGP` fee, **When** the customer initiates payment, **Then** the payment transitions from `Initiated` to `FundsHeld` (`AvailableBalance = 295.00 EGP`, `HeldBalance = 205.00 EGP`) before dispatching to `ElectroCo`.
>   * **Given** a wallet with `AvailableBalance = 150.00 EGP` for a `205.00 EGP` total payment, **When** payment is initiated, **Then** the payment transitions directly to `Rejected` and balances remain unchanged.

> **US-09: Synchronous Bill Payment via ElectroCo (REST/JSON)**
> * **Linked Requirement:** FR-10 / HC-1
> * **Priority:** Must
> * **Story:** As a customer, I want to pay my `ElectroCo` electricity bill via its synchronous REST/JSON API, so that my payment is confirmed immediately.
> * **Acceptance Criteria:**
>   * **Given** a payment is in `FundsHeld` (`205.00 EGP`) for `ElectroCo`, **When** the system sends the JSON request and `ElectroCo` returns HTTP `200` confirmed within 10 seconds, **Then** the state transitions through `SentToBiller` to `Completed`, `HeldBalance` decreases by `205.00 EGP`, and a finalized debit entry is appended to the `Ledger`.
>   * **Given** `ElectroCo` explicitly rejects the subscriber or bill reference, **When** the error response is received, **Then** the state transitions to `Failed` and automatically to `Refunded`, releasing `205.00 EGP` back to `AvailableBalance`.

> **US-10: Synchronous Bill Payment via AquaCo (SOAP/XML)**
> * **Linked Requirement:** FR-11
> * **Priority:** Must
> * **Story:** As a customer, I want to pay my `AquaCo` water bill via its SOAP/XML adapter, so that water bills follow the exact same financial lifecycle as other billers.
> * **Acceptance Criteria:**
>   * **Given** a payment is in `FundsHeld` for `AquaCo`, **When** the `AquaCo` adapter translates the request to SOAP/XML and receives a confirmed XML response within 10 seconds, **Then** the payment transitions to `Completed` and the held funds are finalized in the `Ledger`.
>   * **Given** `AquaCo` returns a SOAP fault indicating payment refusal, **When** the response is parsed, **Then** the payment transitions to `Failed` and `Refunded`, restoring the full held amount to `AvailableBalance`.

> **US-11: Asynchronous Mobile Top-Up via TopUpNet (Async REST + Callback)**
> * **Linked Requirement:** FR-12
> * **Priority:** Must
> * **Story:** As a customer, I want to recharge my mobile balance via `TopUpNet`, so that my payment remains safely held until the provider sends its asynchronous callback.
> * **Acceptance Criteria:**
>   * **Given** a `50.00 EGP` top-up (`52.00 EGP` total with fee) is in `FundsHeld`, **When** `TopUpNet` acknowledges receipt asynchronously, **Then** the payment transitions to `SentToBiller` while keeping `52.00 EGP` in `HeldBalance`.
>   * **Given** a payment is in `SentToBiller` for `TopUpNet`, **When** a valid success callback arrives, **Then** the payment transitions to `Completed` and finalizes the `52.00 EGP` charge in the `Ledger`.

> **US-12: Duplicate Asynchronous Callback Protection**
> * **Linked Requirement:** FR-13 / HC-2
> * **Priority:** Must
> * **Story:** As the PayLink backend system, I want to ignore duplicate callbacks for the same payment reference, so that a customer is never charged twice or refunded twice if a biller retries its webhook.
> * **Acceptance Criteria:**
>   * **Given** a `TopUpNet` payment has already reached `Completed` from an initial callback, **When** an identical duplicate success callback arrives for the same payment ID, **Then** the system acknowledges HTTP `200` idempotently without modifying `AvailableBalance`, `HeldBalance`, or creating duplicate `Ledger` entries.
>   * **Given** a payment has already transitioned to `Refunded` after a failure callback, **When** a duplicate failure callback arrives, **Then** no additional refund credit is added to the `Ledger`.

> **US-13: Biller Timeout Handling (`Unknown` State) and Safe Retries**
> * **Linked Requirement:** FR-14 / HC-6 / Section 2.5
> * **Priority:** Must
> * **Story:** As the PayLink backend system, I want to mark timed-out biller calls as `Unknown` and retry safely using the original payment reference, so that slow responses never result in double payments or premature refunds.
> * **Acceptance Criteria:**
>   * **Given** a payment is in `SentToBiller` (`205.00 EGP` held), **When** the external biller fails to respond within `10 seconds`, **Then** the payment transitions to `Unknown` and the `205.00 EGP` remains locked in `HeldBalance`.
>   * **Given** a payment is in `Unknown`, **When** the background retry worker re-queries or retries using the same external reference ID and receives confirmation, **Then** the payment transitions to `Completed` without charging the wallet again.

> **US-14: Automatic Release of Held Funds on Confirmed Failure**
> * **Linked Requirement:** FR-15 / Section 2.5
> * **Priority:** Must
> * **Story:** As a customer, I want any held funds to be automatically released back to my available balance if a payment fails, so that my money is never stuck indefinitely.
> * **Acceptance Criteria:**
>   * **Given** a payment with `103.00 EGP` in `HeldBalance` transitions to `Failed` (either by biller refusal or confirmed absence in daily reconciliation), **When** the failure handler executes, **Then** the payment transitions to `Refunded` (final state), `HeldBalance` decreases by `103.00 EGP`, and `AvailableBalance` increases by `103.00 EGP` with a corresponding `Ledger` release entry.
>   * **Given** a payment is already in `Refunded`, **When** any subsequent state transition is attempted, **Then** the transition is rejected because `Refunded` is a terminal state.

> **US-15: Agent-Assisted Bill Payment and Commission Calculation**
> * **Linked Requirement:** FR-18
> * **Priority:** Must
> * **Story:** As an authorized retail agent, I want to pay a customer's bill using my agent wallet and earn a 40% commission from the service fee, so that I am compensated for facilitating cash-to-digital payments.
> * **Acceptance Criteria:**
>   * **Given** an agent initiates a `200.00 EGP` bill payment with a `5.00 EGP` service fee (`205.00 EGP` total), **When** the biller confirms `Completed`, **Then** `205.00 EGP` is debited from the agent's wallet and a `2.00 EGP` commission (`40%` of `5.00 EGP`, rounded to 2 decimal places) is credited to the agent's `Ledger`.
>   * **Given** an agent-initiated payment transitions to `Failed` and `Refunded`, **When** settlement completes, **Then** the full `205.00 EGP` is refunded to the agent and `0.00 EGP` commission is awarded.

> **US-16: Payment Request Idempotency via `IdempotencyKey`**
> * **Linked Requirement:** HC-3
> * **Priority:** Must
> * **Story:** As a client application, I want to send a unique `IdempotencyKey` with every payment request, so that retrying after a network drop returns the original payment result instead of creating a second charge.
> * **Acceptance Criteria:**
>   * **Given** a payment request with `IdempotencyKey = "req-991"` has already been processed, **When** a second identical request with `IdempotencyKey = "req-991"` arrives, **Then** the system returns the existing payment record and current status without creating a new `Hold` or calling the biller again.
>   * **Given** a request arrives with `IdempotencyKey = "req-991"` but a different bill amount or subscriber number than the original request, **When** validated, **Then** the system rejects the request with an idempotency payload mismatch error.

> **US-17: Strict Payment State Machine Enforcement**
> * **Linked Requirement:** Section 2.5
> * **Priority:** Must
> * **Story:** As the PayLink backend system, I want to enforce valid state transitions across all payment operations, so that terminal states (`Rejected`, `Completed`, `Refunded`) can never be overwritten or reversed illegally.
> * **Acceptance Criteria:**
>   * **Given** a payment is in `Completed`, **When** a late failure notification or retry attempts to transition it to `Failed`, **Then** the state machine blocks the transition and logs an invalid-transition warning.
>   * **Given** a payment is in `Initiated`, **When** an attempt is made to jump directly to `Completed` without passing through `FundsHeld` and `SentToBiller`, **Then** the transition is rejected.

> **US-18: Optional Batch Biller Integration (`NetCo` Daily CSV)**
> * **Linked Requirement:** Optional Biller (`NetCo`)
> * **Priority:** Could
> * **Story:** As a customer, I want to pay my `NetCo` internet bill so that my payment is queued for the daily CSV batch export and reconciled upon settlement.
> * **Acceptance Criteria:**
>   * **Given** a `NetCo` internet payment is in `FundsHeld`, **When** included in the daily batch CSV sent to `NetCo`, **Then** the payment transitions to `SentToBiller` with funds remaining in `HeldBalance` until `NetCo`'s confirmation file is processed.
>   * **Given** `NetCo`'s return batch confirms the payment, **When** processed, **Then** the payment transitions to `Completed` and finalizes the held funds.

> **US-19: Post-Completion Refund Workflow by Support**
> * **Linked Requirement:** FR-27
> * **Priority:** Could
> * **Story:** As a support employee, I want to initiate and approve a manual refund for a `Completed` payment when a verified dispute occurs, so that a customer can be reimbursed with a full audit trail.
> * **Acceptance Criteria:**
>   * **Given** a payment is in `Completed` for `100.00 EGP` and a support employee submits an approved refund reason, **When** the manual refund executes, **Then** a compensating credit entry of `100.00 EGP` is appended to the customer's `Ledger` and an audit record capturing the support employee ID, timestamp, and reason is saved.
>   * **Given** a `Completed` payment has already been manually refunded, **When** a second manual refund is attempted on the same payment, **Then** the request is rejected to prevent double reimbursement.

### 3.3 Fees, Fraud, and Notifications (`US-31` to `US-39`)
<!-- Contributor 2: FR-16 (fees), FR-16 (promotion), FR-17, FR-19, FR-21, FR-22, FR-23, HC-5, Section 2.6 decimal rule -->

### 3.4 Support, Admin, Audit, and Biller Catalog (`US-40` to `US-48`)
<!-- Contributor 2: FR-6, FR-7, FR-24, FR-20, FR-25, FR-26, HC-7, FR-28, HC-8 -->

---

## 4. Non-Functional Requirements (NFRs)
<!-- Contributor 2: Fill in at least 6 measurable NFRs from Section 3.3 -->

| ID | Quality Attribute | Target Metric | Measurement Method |
| :--- | :--- | :--- | :--- |
| NFR-1 | Correctness | | |
| NFR-2 | Performance | | |
| NFR-3 | Resilience | | |
| NFR-4 | Modifiability | | |
| NFR-5 | Auditability | | |
| NFR-6 | Testability | | |

---

## 5. Priorities Overview (MoSCoW)

| Priority | Functional Requirements & Hard Cases | Rationale |
| :--- | :--- | :--- |
| **Must** | FR-1, FR-3, FR-4, FR-5, FR-6, FR-7, FR-8, FR-9, FR-10, FR-11, FR-12, FR-13, FR-14, FR-15, FR-16, FR-18, FR-20, FR-22, FR-25, and all Hard Cases (HC-1 to HC-8) & State Rules | Core financial integrity, mandatory biller flows, and automated test cases required for Phase 2.[cite: 6, 7, 8, 9, 21, 22] |
| **Should** | FR-2, FR-17, FR-19, FR-21, FR-23, FR-24, FR-26 | Important operational controls (KYC upgrade, agent commissions, velocity fraud check, admin config, reconciliation).[cite: 8, 9, 22] |
| **Could** | FR-27, FR-28 | Value-added administrative reporting and post-completion manual refund workflows.[cite: 9, 22] |

---

## 6. Questions, Ambiguities, and Decisions
<!-- Contributor 2: Fill in ambiguities discovered in the brief and team decisions -->

| # | Question / Ambiguity | Decision | Decided By |
| :--- | :--- | :--- | :--- |
| 1 | | | |
