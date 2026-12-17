# Contributing to PayLink

These rules apply to every team member. Treat `main` as protected even if
GitHub does not enforce the protection technically.

## Git workflow

1. Every task starts with a GitHub Issue. One Issue = one branch = one Pull
   Request.
2. Before starting a task, update local `main`, then create the task branch:

   ```bash
   git checkout main
   git pull
   git checkout -b docs/short-task-name
   ```

3. Use lowercase branch names with dashes and no spaces. Prefix them with
   `feature/`, `docs/`, `fix/`, or `chore/`.
4. Never push directly to `main`. Make small commits with clear messages, such
   as `feat: add wallet ledger entity`. If AI wrote more than half of the
   change, name the tool in the commit message, for example `(Codex)`.
5. Merge an approved PR with **Create a merge commit**. Do not squash: Phase 2
   uses commit history as TDD evidence.

## Pull requests

- Keep each PR small and focused on its Issue. Link it with `Closes #...`.
- The author fills in the PR template, chooses a teammate reviewer, and sends
  them the link. There is no committed PR template in this repository today;
  until one is added, put the template sections in the PR description.
- At least one teammate must approve and CI must be green before merge. The
  PR author merges after approval, with no unresolved review comments.
- Reviewers respond within 24 hours. Authors answer review comments within
  24 hours.
- Use **Create a merge commit**, then delete the branch. Locally, return to
  `main` and pull the merged commit.

## Communication, roles, and deadlines

- Coordinate in one team group chat and hold a short fixed meeting twice a
  week: what you did, what you will do, and what is blocking you.
- Record important decisions in `docs/requirements.md` under “Questions,
  Ambiguities, and Decisions”; chat alone is not the decision record.
- If a deadline will be missed, tell the team one day before it.
- Finish internal work two days before each official deadline. Late work loses
  10% per day under the course rules.
- Requirements, DevOps, and Architecture roles rotate between phases. Keep the
  role assignments in the README Team table; that table is currently waiting
  for the team to fill it in.

## Using AI

- Never put passwords, tokens, real personal data, or another team's code into
  an AI tool.
- Understand every line you commit. Run and test AI-generated code before
  trusting it.
- If AI wrote more than half of a change, name the tool in the commit message.
- Log prompts and outcomes honestly in `docs/prompt-log.md`, including wrong,
  rejected, and corrected suggestions and why they were rejected or fixed.

## Before opening a PR (author)

- [ ] Branch was created from an up-to-date `main`.
- [ ] PR links its Issue with `Closes #...`.
- [ ] The application runs locally with `docker compose up --build` from the
      repository root; see the README and `docs/deployment.md` for run details.
- [ ] Tests were added or updated where behavior changed, and pass locally.
- [ ] Docs were updated when behavior or design changed.
- [ ] No secrets, passwords, or `.env` files are committed.
- [ ] PR description/template is complete, reviewer selected, and link sent.

## Reviewing a PR (reviewer)

- [ ] Does the change meet the Issue?
- [ ] Is there a test for the change?
- [ ] Check risks such as floats for money, negative balances, and hardcoded
      business rules that should be configurable.
- [ ] Ask about code you do not understand before approving.
- [ ] Keep comments specific and polite.
- [ ] Confirm CI is green, then Approve or Request changes.

## Before merging (author)

- [ ] At least one teammate approved.
- [ ] CI is green and no review comments remain unresolved.
- [ ] Merge method is **Create a merge commit**, not Squash.
- [ ] Delete the branch; locally run `git checkout main` and `git pull`.

## Definition of Done

- [ ] Code was reviewed and merged.
- [ ] Tests exist and pass in CI.
- [ ] Documentation was updated.
- [ ] The Issue is closed.

## Before submitting a phase

- [ ] Every deliverable for the phase in the student brief is in the repository.
- [ ] Diagrams agree with the requirements and with one another.
- [ ] The prompt log has the required entries, including wrong or rejected
      answers and explanations.
- [ ] A teammate cloned the repository fresh and successfully ran
      `docker compose up`.
- [ ] CI is green on the final commit.
- [ ] The required phase tag (`phase-1` or `final`) is created and pushed.
- [ ] One PDF report is uploaded to the course page.
- [ ] Submission is made at least one day before the official deadline.
