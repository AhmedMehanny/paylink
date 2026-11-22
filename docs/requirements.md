# Requirements Pack — PayLink Backend

## 1. Domain Glossary

* **Payment States:**
  * `Initiated`: Payment request created; pending fraud and balance checks.
  * `FundsHeld`: Total amount (bill + fee) reserved from available balance to held balance.
  * `Rejected`: Payment denied due to failed fraud checks, limit violations, or insufficient funds (Final state).
  * `SentToBiller`: Payment request dispatched to the external biller.
  * `Completed`: Biller confirmed payment; held funds finalized and fees/commissions recorded (Final state).
  * `Failed`: Biller refused the payment, or reconciliation confirmed the biller never received it.
  * `Unknown`: Biller did not respond within the 10-second timeout; funds remain held pending retries or reconciliation.
  * `Refunded`: Held or charged funds returned to the wallet's available balance after failure/cancellation (Final state).
* **Core Domain Entities:**
  * `Wallet`: Customer or agent EGP account holding `AvailableBalance` and `HeldBalance`.
  * `Ledger`: Append-only list of financial entries; wallet balances are always computed by summing ledger entries.
  * `Hold`: Temporary reservation of funds before biller confirmation.
  * `IdempotencyKey`: Unique client-generated key ensuring duplicate requests execute only once.
  * `SettlementFile`: Daily list of confirmed payments sent by a biller for `Reconciliation`.
* **Billers:** `ElectroCo` (Electricity - REST/JSON), `AquaCo` (Water - SOAP/XML), `TopUpNet` (Mobile Top-up - Async REST + Callback), `NetCo` (Internet - Daily Batch CSV, optional).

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
> * **Story:** As a new customer, I want to register using my Egyptian mobile number and National ID, so that I receive a basic EGP digital wallet.
> * **Acceptance Criteria:**
>   * **Given** a valid 11-digit Egyptian mobile number (`010`, `011`, `012`, or `015`) and a unique 14-digit National ID not yet registered, **When** the customer submits registration, **Then** a new `Wallet` is created at `Basic` tier with `AvailableBalance = 0.00 EGP`, `HeldBalance = 0.00 EGP`, and a daily spending limit of `1,000.00 EGP`.
>   * **Given** a mobile number or National ID that already exists in the system, **When** registration is submitted, **Then** the request is rejected with a duplicate account error and no wallet is created.

> **US-02: Wallet Tier Upgrade via KYC Verification**
> * **Linked Requirement:** FR-2
> * **Priority:** Should
> * **Story:** As a basic-tier customer, I want to upgrade my wallet to `Verified` tier through KYC verification, so that I can make larger daily bill payments.
> * **Acceptance Criteria:**
>   * **Given** an active customer with a `Basic` wallet (`1,000.00 EGP` daily limit), **When** KYC verification succeeds, **Then** the wallet tier is upgraded to `Verified` and the daily spending limit increases to `10,000.00 EGP`.
>   * **Given** a wallet is currently `Blocked`, **When** a tier upgrade is requested, **Then** the request is rejected and the wallet remains `Blocked`.

> **US-03: Wallet Top-Up via Supported Channels**
> * **Linked Requirement:** FR-3
> * **Priority:** Must
> * **Story:** As a customer, I want to top up my wallet via a bank card, instant bank transfer, or an authorized agent, so that I have available funds to pay bills.
> * **Acceptance Criteria:**
>   * **Given** an active customer wallet with `AvailableBalance = 100.00 EGP`, **When** a `250.00 EGP` top-up succeeds via bank card, instant transfer, or agent, **Then** a credit entry of `250.00 EGP` is appended to the `Ledger` and `AvailableBalance` becomes `350.00 EGP`.
>   * **Given** a top-up amount of `0.00 EGP` or a negative value, **When** the top-up is submitted, **Then** the request is rejected and no `Ledger` entry is recorded.

> **US-04: Ledger-Based Balance Inquiry**
> * **Linked Requirement:** FR-4
> * **Priority:** Must
> * **Story:** As a customer, I want to view my current available balance and held balance, so that I know how much money I can spend or have reserved in pending payments.
> * **Acceptance Criteria:**
>   * **Given** a wallet has `Ledger` credit entries totaling `500.00 EGP`, completed debit entries totaling `150.00 EGP`, and active `Hold` entries totaling `80.00 EGP`, **When** the customer queries their balance, **Then** the system computes from the `Ledger` and returns `AvailableBalance = 270.00 EGP` and `HeldBalance = 80.00 EGP`.
>   * **Given** a wallet has no `Ledger` entries, **When** the balance is queried, **Then** the system returns `AvailableBalance = 0.00 EGP` and `HeldBalance = 0.00 EGP`.

> **US-05: Chronological Transaction History**
> * **Linked Requirement:** FR-5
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

### 4.2 Payments and Biller Integration (`US-07` to `US-19`)
<!-- Contributor 1: FR-8, FR-9, FR-10/HC-1, FR-11, FR-12, FR-13/HC-2, FR-14/HC-6, FR-15, FR-18, HC-3, Section 2.5 Unknown/Refund rules, FR-27 -->

### 4.3 Fees, Fraud, and Notifications (`US-31` to `US-39`)
<!-- Contributor 2: FR-16 (fees), FR-16 (promotion), FR-17, FR-19, FR-21, FR-22, FR-23, HC-5, Section 2.6 decimal rule -->

### 4.4 Support, Admin, Audit, and Biller Catalog (`US-40` to `US-48`)
<!-- Contributor 2: FR-6, FR-7, FR-24, FR-20, FR-25, FR-26, HC-7, FR-28, HC-8 -->

---

## 5. Non-Functional Requirements (NFRs)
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

## 6. Priorities Overview (MoSCoW)

| Priority | Functional Requirements & Hard Cases | Rationale |
| :--- | :--- | :--- |
| **Must** | FR-1, FR-3, FR-4, FR-5, FR-6, FR-7, FR-8, FR-9, FR-10, FR-11, FR-12, FR-13, FR-14, FR-15, FR-16, FR-18, FR-20, FR-22, FR-25, and all Hard Cases (HC-1 to HC-8) & State Rules | Core financial integrity, mandatory biller flows, and automated test cases required for Phase 2. |
| **Should** | FR-2, FR-17, FR-19, FR-21, FR-23, FR-24, FR-26 | Important operational controls (KYC upgrade, agent commissions, velocity fraud check, admin config, reconciliation). |
| **Could** | FR-27, FR-28 | Value-added administrative reporting and post-completion manual refund workflows. |

---

## 7. Questions, Ambiguities, and Decisions
<!-- Contributor 2: Fill in ambiguities discovered in the brief and team decisions -->

| # | Question / Ambiguity | Decision | Decided By |
| :--- | :--- | :--- | :--- |
| 1 | | | |