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

PayLink is an electronic bill-payment and digital wallet platform operating in Egypt that enables individuals to settle utility bills—including electricity, water, mobile top-ups, and internet services—either directly through a mobile application or via authorized retail agents. By digitizing routine payments, PayLink eliminates the inconvenience of physical queues for customers while ensuring utility providers (billers) receive fast, verified, and accurate settlements. The platform generates revenue through transaction service fees while sharing a portion as commission with participating agents.

Because PayLink holds customer funds in digital wallets, strict financial integrity and high reliability are critical. The backend system must guarantee zero duplicate charges, prevent negative wallet balances under concurrent requests, and safely handle real-world integration failures such as slow responses, asynchronous callbacks, and daily batch reconciliations. Furthermore, the architecture must remain modular and extensible so new billers or updated provider APIs can be integrated with minimal changes to the core domain logic.

---

## 2. Stakeholders

| Stakeholder | Role & Interest in PayLink |
| :--- | :--- |
| **Customer** | Registers an account, tops up their EGP digital wallet, runs bill inquiries, pays utility bills, tracks transaction history, and receives payment notifications. |
| **Agent** | Operates a PayLink terminal at a retail shop to top up customer wallets or pay bills on their behalf, earning a 40% commission from the service fee on completed payments. |
| **Billers (Utility Providers)** | External companies (`ElectroCo`, `AquaCo`, `TopUpNet`, `NetCo`) that provide bill details, process incoming payment requests across different protocols, and send daily settlement files. |
| **Support Employee** | Investigates payment statuses by reference ID, reviews nightly reconciliation discrepancies, approves post-completion refund requests, and blocks/unblocks suspicious accounts. |
| **System Admin** | Manages the biller catalog (adding, editing, or disabling services), updates fee structures, limits, and promotional periods without redeployment, and monitors daily financial totals. |
| **PayLink Management** | Oversees platform profitability (service fees vs. agent commissions), regulatory compliance, auditability, and system resilience during peak monthly billing periods. |

---

## 3. User Stories

### 3.1 Accounts and Wallet (`US-01` to `US-06`)
<!-- Contributor 1: FR-1, FR-2, FR-3, FR-4, FR-5, HC-4 -->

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