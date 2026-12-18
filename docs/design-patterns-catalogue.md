# Design patterns catalogue

The course brief asks for at least five patterns applied to real problems. The
catalogue below identifies five patterns visible in the current `main` source
tree. The before-code excerpts, original AI prompts/answers, and the author's
critique must come from the real work history; they are marked for the author
where that evidence is not present in the repository. Do not reconstruct or
invent it.

## Adapter

- **Problem:** ElectroCo, AquaCo, and TopUpNet use different wire protocols and
  response semantics, while payment orchestration needs one send/status
  contract.
- **Code before the change:** `TO FILL BY AUTHOR` - recover the actual
  pre-adapter implementation from the relevant Git commit. Do not paraphrase
  an imagined version.
- **AI refactoring prompt and answer:** `TO FILL BY AUTHOR` - paste the real
  prompt and a two-line summary from the prompt history.
- **Author critique:** `TO FILL BY AUTHOR` - explain which suggestion was
  rejected or changed, and why.
- **Final code:** `src/billers/gateway.py:25` defines `BillerGateway`;
  `src/billers/electroco.py:25` implements it for ElectroCo. The resolver is
  `src/billers/registry.py:6`.
- **Code review observation:** The abstraction localizes provider contracts,
  but adapter calls are synchronous in the payment request path.

## Strategy

- **Problem:** Fee rules differ by biller and must support fixed, percentage,
  and tiered calculations without embedding each formula in payment
  orchestration.
- **Code before the change:** `TO FILL BY AUTHOR` - recover the actual earlier
  fee implementation from Git history.
- **AI refactoring prompt and answer:** `TO FILL BY AUTHOR` - paste the real
  prompt and response summary.
- **Author critique:** `TO FILL BY AUTHOR` - describe the concrete review and
  the final decision.
- **Final code:** `src/fees/rules.py:18` (`FixedFee`), `:25`
  (`PercentageFee`), and `:34` (`TieredFee`) implement alternative rules;
  `src/fees/calculator.py:35` selects and applies a configured rule.
- **Code review observation:** Decimal-safe money helpers are important at
  strategy boundaries; rule configuration must be validated before use.

## Simple factory

- **Problem:** Configuration needs to select a fee-rule implementation in one
  place so callers do not construct rule classes themselves.
- **Code before the change:** `TO FILL BY AUTHOR` - recover the actual
  pre-factory code from Git history.
- **AI refactoring prompt and answer:** `TO FILL BY AUTHOR` - enter the exact
  author prompt and a faithful short answer summary.
- **Author critique:** `TO FILL BY AUTHOR` - record the author's critique of
  that answer; this is not inferred from the final code.
- **Final code:** `src/fees/rules.py:58` contains `rule_from_config`, a simple
  factory function. It is not a separate GoF Factory Method class hierarchy.
- **Code review observation:** Keeping validation and construction together
  avoids silently accepting unknown rule types; callers still need to handle
  invalid configuration errors.

## Chain of Responsibility

- **Problem:** Fraud checks are independent rejection rules and should run in
  an explicit order against a shared payment context.
- **Code before the change:** `TO FILL BY AUTHOR` - recover the real earlier
  check flow from the repository history.
- **AI refactoring prompt and answer:** `TO FILL BY AUTHOR` - include the real
  prompt and response summary.
- **Author critique:** `TO FILL BY AUTHOR` - state the real critique and any
  correction made after review.
- **Final code:** `src/payments/service.py:84` defines `FraudCheck`;
  `src/payments/service.py:172` builds and links the default chain.
- **Code review observation:** The checks short-circuit on rejection, so the
  configured order affects behavior. Verify the final chain order against the
  team's recorded decision before submission.

## Observer (SQLAlchemy persistence events)

- **Problem:** Every supported ledger/hold insertion needs an audit record
  written in the same transaction without scattering audit calls across each
  caller.
- **Code before the change:** `TO FILL BY AUTHOR` - recover the actual earlier
  write path from Git history.
- **AI refactoring prompt and answer:** `TO FILL BY AUTHOR` - paste the actual
  prompt and a short, faithful summary of its answer.
- **Author critique:** `TO FILL BY AUTHOR` - explain what the author accepted,
  rejected, or changed and why.
- **Final code:** `src/audit/listeners.py:63` listens for ledger inserts;
  `:109` for agent-ledger inserts; and `:147` for hold inserts.
- **Code review observation:** The listener keeps the audit insert in the same
  transaction. It only observes writes through the registered SQLAlchemy
  events; other write paths need separate coverage. Actor attribution also
  depends on request context and is not authenticated by this API.

## Repository folder mapping

| Pattern | Repository folders / files |
| --- | --- |
| Adapter | `src/billers/`, `src/payments/gateways.py` |
| Strategy | `src/fees/rules.py`, `src/fees/calculator.py` |
| Simple factory | `src/fees/rules.py` |
| Chain of Responsibility | `src/payments/service.py` |
| Observer | `src/audit/listeners.py`, `src/audit/context.py` |

The code review observations above are implementation analysis, not a substitute
for the author's required prompt history and critique. Complete every author
field using source material before treating this as the final pattern evidence.
