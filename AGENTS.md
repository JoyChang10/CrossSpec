# CrossSpec — Coding agent instructions

## Project context

CrossSpec is a Python portfolio prototype for constraint-aware construction product search and cross-manufacturer substitution. Read `docs/PROJECT_PLAN.md` for the approved scope, architecture, phase exit criteria and final deliverable. The project plan is a living document; later phases are tentative until approved.

## Scope and workflow

- Read the relevant project-plan section and the assigned task in `docs/TASKS.md` (if present). Inspect existing files and tests before editing.
- Implement only the task explicitly requested by the user. Do not implement later phases, introduce major architectural changes or expand scope without approval.
- If the task or plan conflicts with observed data or existing code, report the conflict. Resolve routine implementation details independently; seek approval for changes to scope, data access or material design decisions.
- Keep code modular, readable and reproducible. Prefer the simplest adequate solution; add dependencies and directories only as needed. Avoid unnecessary abstractions and paid services.

## Document ownership and maintenance

- `AGENTS.md`, `docs/PROJECT_PLAN.md`, and `docs/TASKS.md` are owner-maintained instructional documents. Treat them as read-only. The project owner collaborates with ChatGPT to revise these documents.
- Do not modify instructional documents, including task requirements, acceptance criteria, task statuses, priorities, or the project roadmap.
- Record proposed changes, implementation findings, and recommendations in `docs/PROGRESS.md` for the project owner's review.
- Update `docs/PROGRESS.md` after every assigned task or work attempt, including completed, partially completed, and blocked tasks.
- Maintain `README.md` whenever implementation changes affect project functionality, setup, dependencies, configuration, or usage.
- Report whether the assigned task satisfies its acceptance criteria. The project owner, in collaboration with ChatGPT, reviews results and updates the official task statuses in `docs/TASKS.md`, including not started, in progress, completed, or blocked. Codex must not update these statuses directly.

## Data access and security

- Use manufacturer data only where collection, processing and intended use are permitted. Record source URLs, provenance and permission decisions. Respect access controls and rate limits.
- DLC is optional. Do not scrape DLC or automate its browser downloads. Support local import of authorized manual exports; use only documented official API endpoints with authorized credentials and permitted use. Do not make paid purchases or request subscriptions on the user's behalf.
- Keep restricted data and derivatives (including indexes, embeddings and trained weights), raw PDFs without redistribution permission, secrets and credentials out of public releases and Git. Use environment variables for secrets. Never print secrets or send restricted records to external services without permission.
- Prefer synthetic fixtures, mocked network responses and compact local summaries during development. Do not load entire datasets into agent context unnecessarily. Do not call paid LLM APIs without approval.

## Technical and evaluation rules

- Preserve model and configuration identities, units, source references and unknown values. Never invent specifications or unsupported combinations of product settings.
- Use deterministic checks for mandatory requirements; relevance scores cannot override failed or unknown mandatory constraints. Distinguish verified matches, near misses and unverified candidates.
- Establish and test baselines before adding complexity. LangGraph and LoRA are later, conditional extensions; do not implement them just for keyword coverage.
- Do not invent experimental results, business outcomes or test success. Report actual metrics, denominators, baselines and limitations. Label hypothetical targets and synthetic examples explicitly.

## Completion and reporting

- Run relevant tests and validation checks; report the commands and results. If something cannot be tested, explain why. Mocked tests are not proof of successful live data acquisition.
- Each progress entry must include: task ID/title, reported implementation status (not the official task-queue status), files changed, implementation decisions, commands and test results, actual data/metric summaries where relevant, blockers, and recommended next steps.
- Summarize the completed work and any remaining limitations to the user, then stop. Follow the Version Control and Repository Synchronization rules for routine commits and pushes. Do not deploy the application or publish data without explicit authorization.

## Version Control and Repository Synchronization

- Synchronize with the remote repository before starting each assigned task. Preserve existing user changes and report merge conflicts rather than overwriting them.
- Create logical commits with descriptive commit messages at meaningful implementation milestones.
- After completing an assigned task, run relevant validation checks, update PROGRESS.md and README.md as appropriate, commit the changes, and push to the designated remote branch.
- Routine commits and pushes for authorized tasks do not require separate approval.
- Never commit credentials, restricted datasets, unauthorized data derivatives, or temporary artifacts.
- Do not force-push, rewrite Git history, delete remote branches, change repository visibility, or deploy the application without explicit authorization.
- Report commit hashes, push status, and any synchronization failures in the task completion summary.
