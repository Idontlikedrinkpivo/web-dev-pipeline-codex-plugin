---
name: upgrade-code
description: >-
  Brings a project's code, linters and CI up to a newer dev-pipeline plugin and audits code by its rules. Use when the
  user requests code upgrades or an audit: «обнови CI под новую версию плагина», «аудит кода по правилам плагина». Docs: upgrade-docs.
---

> **Codex runtime.** Before using this skill, read `../executor-catalog/references/codex-runtime.md`. It defines tool mappings, named-agent dispatch and stage-chat orchestration; use it for inherited Claude Code terms below.

# Upgrade a project's code to the installed plugin

A changed decision in another stage's document: under a parent, route through it —
[Под родительским чатом](../pipeline/references/decision-changes.md#под-родительским-чатом); never launch its writer here.

The same list and script as `upgrade-docs`: `../upgrade-docs/changes.json`, the rows with `"kind": "code"`, and
`../upgrade-docs/scripts/project_format.py`. These changes touch the project's code and settings, not its
documents, so they are kept apart: the person who brings the documents up need not be the one who changes
linters and CI, and a code change wants the project's checks around it.

## Steps

Skip `upgrade-docs` step 0 (the document set): it is the documents' question, not the code's. Of that skill read
only what each step below names — its step 2 (one change per message, the A/B/C options, `--after`, and «No answer
is «позже»»: a non-answer counts as «позже»), the «The branch» bullet of its step 3, its step 4 and its step 5.

1. **What is pending.** `python3 "<folder of this SKILL.md>/../upgrade-docs/scripts/project_format.py" list . --kind
   code`. Document changes it names as also pending belong to `$dev-pipeline:upgrade-docs`: say so in one line, do
   not make them.

2. **The queue.** `project_format.py next . --kind code`, then `--after <id>` of the change just settled, the
   message and the options as `upgrade-docs` step 2 shows them. Say also what in the
   code or settings changes, how many files (count them in the project, never guess) and that the app's behaviour
   does not change. A row whose `fix` names its own question asks it — the quality gates ask whether to make them
   now on a separate branch or as the first unit of the next iteration. «Первой задачей итерации» is «позже»
   here: nothing is made and nothing recorded. When that iteration opens, `open_iteration.py` names the change
   again as an optional note. Include it in the plan only when the user chose that change for this iteration.

3. **Make the chosen change.** The branch as `upgrade-docs` step 3 → «The branch», but outside an open iteration it is
   `chore/plugin-<installed version>`. Before the first change, run the project's own checks — the `lint`,
   `typecheck` and `test` commands its manifests name — and keep the result. Then per change:
   - Do what the `fix` says, with the skill it names, and only that: configuration and tooling, never the app's
     behaviour.
   - Run the same checks again. A check that was red before stays as it was and goes into the report; a check this
     change turned red is the change's defect — fix it within the change, or undo the change and tell the user.
   - `project_format.py check . <id>` must print `done`.
   - Commit it alone: `chore: <title of the change> (плагин <version>)` — the installed plugin's version, as
     `project_format.py` prints it — only that change's files.

4. **Stamp.** As `upgrade-docs` step 4: the stamp needs nothing of either kind pending, so document changes left
   for `upgrade-docs` keep it off — say so.

5. **Report.** The format-change part of `upgrade-docs` step 5 (made, skipped, left for later, the branch), plus the
   checks before and after; not its document-set part.

## Schema-based environment migration

Apply `schema-env-two-stands` (also indexed as `env-schema`) as one ordinary commit on the current upgrade branch. Preserve the service version.
Inventory the tracked dev Compose contract, project name, volumes, effective defaults, ports and required inputs.
Use disposable copies and **synthetic** legacy env files with extra keys, empty and custom values. Compare old and
new effective dev settings and exercise startup. Preserve legacy overrides where supported (Compose interpolation
`${KEY:-default}`), accept unknown legacy keys, and keep each deployment's existing local files untouched.
New defaults that would change an existing dev stand need a user decision before the migration can be applied.

Install the project schema, generator, and tests per `deploy-topology/references/env-and-config-contract.md`.
Replace the obsolete template/bootstrap, old env-files tests and production Compose targets. Update the release
build, CI, verify skill, README, architecture, project map and operations instructions in the same change.
Render and commit the public artifacts on the development machine. A deployed dev stand only needs:

```sh
git pull --ff-only
docker compose --env-file .env.dev.local -f docker-compose.dev.yml up -d --build
```

## Code audit

On «проведи аудит кода», «проверь код на соответствие плагину», «нужно ли переписывать», or offered once after
`upgrade-docs` wrote the document set as it is: read `references/audit.md` now and follow it — the dispatches,
the report and the questions live there only. Not the format of documents (`upgrade-docs`), not security in depth
(`security-audit`).

## Rules

`upgrade-docs` → Rules hold here too, with «format change» read as «code change».
