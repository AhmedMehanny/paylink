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

### 0.2 User Story ID Ranges
* **Contributor 1 (Yara):** `US-01` to `US-30` (Problem Summary, Stakeholders, Accounts & Wallet, Payments & Billers)[cite: 21, 22]
* **Contributor 2:** `US-31` to `US-60` (Fees, Fraud, Notifications, Support, Admin, Catalog, NFRs, Decisions)[cite: 21, 23, 24, 25]

### 0.3 User Story Template
Every user story must follow this exact format:
> **US-XX: [Short Title]**
> * **Linked Requirement:** FR-XX / HC-X[cite: 21]
> * **Priority:** Must / Should / Could[cite: 21]
> * **Story:** As a [role], I want [action], so that [benefit].[cite: 21]
> * **Acceptance Criteria:**
>   * **Given** [initial context with exact numbers from Section 2.6], **When** [event], **Then** [expected outcome].[cite: 5, 21, 26]
>   * **Given** [failure/edge context], **When** [event], **Then** [expected outcome].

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

### 3.2 Payments and Biller Integration (`US-07` to `US-19`)
<!-- Contributor 1: FR-8, FR-9, FR-10/HC-1, FR-11, FR-12, FR-13/HC-2, FR-14/HC-6, FR-15, FR-18, HC-3, Section 2.5 Unknown/Refund rules, FR-27 -->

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