# Final report outline

The course brief sets a maximum of 15 pages for the Phase 2 report. Use the
following structure and keep the submitted report within that limit. This is
an outline, not evidence that every item is complete. Replace each evidence
note only after checking the final merged commit, CI artifacts, and demo run.

| Section | Suggested length | Content and evidence to include |
| --- | ---: | --- |
| 1. Project and scope | 0.5 page | PayLink problem, users, Phase 2 scope, team roles, repository URL, final tag and commit SHA. |
| 2. Requirements and architecture | 1.5 pages | Module responsibilities, payment lifecycle, one architecture diagram, event/outbox flow, and the three or more ADRs with chosen option and trade-offs. |
| 3. Design pattern catalogue | 2 pages | At least five patterns. For each: problem, before code, prompt/AI suggestion, critique, final code with file/line, and repository folder mapping. Preserve unknown author-only prompt evidence as `TO FILL BY AUTHOR`; do not invent it. |
| 4. System implementation | 1.5 pages | Accounts/wallet/ledger, biller catalog and adapters, payments, fees/commission, notifications, reconciliation, and audit. Cite public APIs and OpenAPI operation count from the final build. |
| 5. Testing and TDD evidence | 2 pages | CI result and coverage artifact; three features whose commit history proves failing test before implementation; test-to-hard-case HC-1 through HC-8 table; state unverified cases explicitly. |
| 6. NFR measurements | 1.5 pages | Idempotency, biller outage, audit consistency, load throughput/latencies/errors, final balance checks. Report `41.87 req/s` as the best recorded valid result only if the final branch retains that evidence; state that it is below 100/s. Explain the 6,000-request ElectroCo run was invalid (all 422) and exclude it from payment throughput. |
| 7. ElectroCo API v2 change | 1 page | API contract changes and exact changed-file list from `git diff --name-only`; demonstrate that only the integration adapter/config changed, or state any deviations. |
| 8. Deployment and operations | 1 page | Compose services, health checks, migration ordering, GitHub Actions build/test/deploy behavior, self-hosted Windows runner, health check, and rollback limitations. Include local-versus-two-cloud-options comparison and calculator assumptions if a price is stated. |
| 9. Lessons and AI use | 1 page | Decisions retained/rejected, concrete AI corrections, prompt-log evidence, remaining limitations, and what the team learned. Do not invent prompts or author judgments. |
| 10. Conclusion and appendices | Up to remaining pages | Final status, known gaps and owners, selected API/CI evidence, references. Keep the whole report at 15 pages or fewer. |

## Evidence checklist before export

- [ ] Confirm the report describes the exact commit named by the `final` tag.
- [ ] Attach final CI status and coverage artifact from that commit.
- [ ] Verify the 20-operation OpenAPI count against the final application.
- [ ] Verify the database table count against the final migration head and database.
- [ ] Attach real NFR outputs and state which targets were missed.
- [ ] Map HC-1 through HC-8 to automated tests and actual results.
- [ ] Include exactly three verified TDD histories, with test-first commit evidence.
- [ ] Recompute the ElectroCo v2 changed-file list from the final base and head.
- [ ] Confirm every diagram image matches its source, or label it unverified.
- [ ] Remove internal placeholders except author-owned fields that the team has agreed to complete.
- [ ] Check that the exported PDF is readable and no more than 15 pages.
