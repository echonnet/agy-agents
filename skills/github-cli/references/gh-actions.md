# GitHub Actions Diagnostics

Read-only guide for inspecting GitHub Actions workflows, runs, logs and artifacts
with the `gh` CLI (`gh 2.83.2`).

## Policy

- Local CI only. Never create, trigger or enable hosted CI, including
  `workflow_dispatch` events. Actions commands in this reference are read-only
  historical diagnostics unless the user explicitly authorizes retiring a
  workflow or cleaning up old runs.
- Hosted checks are never the delivery gate; use the repo's local CI command.
- Read run state once with `gh run list` / `gh run view`. To wait for an agent or
  a local process, use native `hc wait` or event notifications; do not add timer
  loops or polling commands.
- Record the command, its timestamp and the raw output excerpt in any report.

## Table of Contents
- [Viewing Workflows](#viewing-workflows)
- [Viewing Workflow Runs](#viewing-workflow-runs)
- [Reading Logs](#reading-logs)
- [Downloading and Inspecting Artifacts](#downloading-and-inspecting-artifacts)
- [Secrets and Variables](#secrets-and-variables)
- [Maintenance Operations](#maintenance-operations)
- [Common Diagnostics](#common-diagnostics)
- [Advanced Queries](#advanced-queries)
- [Quick Reference](#quick-reference)

## Viewing Workflows

### List workflows
```bash
# List all workflows (disabled workflows are hidden by default)
gh workflow list

# Include disabled workflows
gh workflow list --all

# Bound the number of results
gh workflow list --limit 100

# Get JSON output
gh workflow list --json name,id,state,path

# List only active workflows
gh workflow list --json name,state | jq '.[] | select(.state == "active")'

# List disabled workflows
gh workflow list --all --json name,state \
  | jq '.[] | select(.state == "disabled_manually")'
```

`gh workflow list --json` supports only `id,name,path,state` in `gh 2.83.2`.

### View a specific workflow
```bash
# View workflow by name
gh workflow view "CI"

# View workflow by filename
gh workflow view ci.yml

# View the version of the workflow file on a branch or tag
gh workflow view ci.yml --ref dev

# View workflow YAML
gh workflow view ci.yml --yaml

# Pipe the YAML into a local reader
gh workflow view ci.yml --yaml | head -40

# Open the workflow in the browser
gh workflow view ci.yml --web
```

The view subcommand accepts only `--ref`, `--web` and `--yaml` in
`gh 2.83.2`; use the list subcommand for structured workflow metadata.

## Viewing Workflow Runs

### List workflow runs
```bash
# List recent workflow runs
gh run list

# List runs for a specific workflow
gh run list --workflow ci.yml

# List runs on a specific branch
gh run list --branch main

# List failed runs
gh run list --status failure

# List runs by event
gh run list --event push
gh run list --event pull_request

# List runs by actor
gh run list --user username

# Bound results
gh run list --limit 50

# Filter by creation date
gh run list --created ">=2026-12-01"

# Get JSON output
gh run list --json number,status,conclusion,headBranch,event,createdAt,workflowName

# Find failed runs created on or after a target date (example: 2026-12-06)
gh run list --status failure --created ">=2026-12-06" \
  --json number,databaseId,workflowName,createdAt
```

`gh run list --json` supports these 16 fields in `gh 2.83.2` (`jobs` is NOT
available on `list`):
`attempt`, `conclusion`, `createdAt`, `databaseId`, `displayTitle`, `event`,
`headBranch`, `headSha`, `name`, `number`, `startedAt`, `status`,
`updatedAt`, `url`, `workflowDatabaseId`, `workflowName`.

`gh run view --json` supports the same 16 fields plus `jobs` in `gh 2.83.2`.
Use `gh run view <run-id> --json jobs` to inspect jobs; do not request `jobs`
from `gh run list --json`, which rejects it.

### View a specific run
```bash
# View run details
gh run view <run-id>

# View the latest run interactively
gh run view

# View run in browser
gh run view <run-id> --web

# View run with job details
gh run view <run-id> --verbose

# Get run details as JSON
gh run view <run-id> \
  --json status,conclusion,headBranch,workflowName,event,createdAt,jobs

# View a specific attempt (attempts start at 1)
gh run view <run-id> --attempt 2

# Exit non-zero when the run failed (single check, not a wait loop)
gh run view <run-id> --exit-status
```

Run JSON fields do not include artifact metadata. Use the REST API in
[Downloading and Inspecting Artifacts](#downloading-and-inspecting-artifacts).

## Reading Logs

### View logs
```bash
# View logs for a specific run
gh run view <run-id> --log

# View logs for a specific job
gh run view <run-id> --job <job-id> --log

# View failed job logs only
gh run view <run-id> --log-failed

# Save logs to a file
gh run view <run-id> --log > workflow.log
```

### Parse logs
```bash
# Search logs for errors
gh run view <run-id> --log | grep -i error

# Extract failed steps
gh run view <run-id> --log | grep -A 5 "Error:"

# Count warnings
gh run view <run-id> --log | grep -c "warning"
```

## Downloading and Inspecting Artifacts

### Download artifacts
```bash
# Download artifacts from the latest run
gh run download

# Download artifacts from a specific run
gh run download <run-id>

# Download a specific artifact
gh run download <run-id> --name artifact-name

# Download to a specific directory
gh run download <run-id> --dir ./downloads

# Download artifacts matching a glob
gh run download <run-id> --pattern '*.zip'
```

The download subcommand does not fetch logs in `gh 2.83.2`; use
`gh run view --log` for logs and `gh run download` for artifacts.

### Inspect artifacts through the API
```bash
# List artifacts for a run
gh api repos/:owner/:repo/actions/runs/<run-id>/artifacts \
  --jq '.artifacts[] | {name: .name, id: .id, size: .size_in_bytes}'

# List all repository artifacts
gh api repos/:owner/:repo/actions/artifacts \
  --jq '.artifacts[] | {name: .name, id: .id}'

# Get an artifact download URL
gh api repos/:owner/:repo/actions/artifacts/<artifact-id>/zip > artifact.zip
```

## Secrets and Variables

These are repository configuration commands, not hosted CI triggers. Use them
only when the task explicitly concerns secret or variable metadata.

### List secrets
```bash
# List repository secrets
gh secret list

# List organization secrets
gh secret list --org my-org

# List environment secrets
gh secret list --env production

# Get secret metadata (not the value)
gh api repos/:owner/:repo/actions/secrets/SECRET_NAME
```

### Set secrets
```bash
# Set a secret interactively
gh secret set SECRET_NAME

# Set a secret from a piped value
printf '%s' "secret-value" | gh secret set SECRET_NAME

# Set a secret from a file
gh secret set SECRET_NAME < secret.txt

# Set a secret for a specific environment
gh secret set SECRET_NAME --env production

# Set an organization secret
gh secret set SECRET_NAME --org my-org
```

### Delete secrets
```bash
# Delete a repository secret
gh secret delete SECRET_NAME

# Delete an environment secret
gh secret delete SECRET_NAME --env production

# Delete an organization secret
gh secret delete SECRET_NAME --org my-org
```

### Variables
```bash
# List variables
gh variable list

# Get a variable
gh variable get VAR_NAME

# Set a variable
gh variable set VAR_NAME --body "value"

# Set a variable for an environment
gh variable set VAR_NAME --body "value" --env production

# Delete a variable
gh variable delete VAR_NAME
```

## Maintenance Operations

These commands change remote state. Run them only when the user explicitly
authorizes cleanup or workflow retirement; they are not part of routine
diagnostics.

### Cancel workflow runs
```bash
# Cancel a specific run
gh run cancel <run-id>

# Force-cancel a run that does not respond to a normal cancel
gh run cancel <run-id> --force

# Cancel all runs for a workflow
gh run list --workflow ci.yml --json databaseId --jq '.[].databaseId' \
  | xargs -I {} gh run cancel {}

# Cancel all in-progress runs
gh run list --status in_progress --json databaseId --jq '.[].databaseId' \
  | xargs -I {} gh run cancel {}
```

### Delete workflow runs
```bash
# Delete a specific run
gh run delete <run-id>

# Delete old runs (older than 30 days)
gh run list --json databaseId,createdAt --limit 1000 \
  | jq --arg date "$(date -u -d '30 days ago' +%Y-%m-%d)" \
    '.[] | select(.createdAt < $date) | .databaseId' \
  | xargs -I {} gh run delete {}

# Delete all failed runs
gh run list --status failure --json databaseId --jq '.[].databaseId' \
  | xargs -I {} gh run delete {}
```

The delete subcommand accepts no confirmation flag in `gh 2.83.2`; passing a
run ID deletes it directly, and omitting the ID prompts interactively.

### Cache maintenance
```bash
# Delete a specific cache
gh api -X DELETE repos/:owner/:repo/actions/caches/<cache-id>

# Clear all caches
gh api repos/:owner/:repo/actions/caches --jq '.actions_caches[].id' \
  | xargs -I {} gh api -X DELETE repos/:owner/:repo/actions/caches/{}
```

## Common Diagnostics

### Latest run status
```bash
# Inspect the latest run for a workflow
gh run list --workflow ci.yml --limit 1 \
  --json databaseId,status,conclusion,headBranch,createdAt

# Store the ID, then inspect that exact run
RUN_ID=$(gh run list --workflow ci.yml --limit 1 \
  --json databaseId --jq '.[0].databaseId')
gh run view "$RUN_ID" --verbose

# On failure, read only the failed steps
gh run view "$RUN_ID" --log-failed
```

Use `gh run view <run-id> --exit-status` when a single status check is needed.
Do not wrap it in a retry loop; wait on the underlying process instead.

### Debug a failing workflow
```bash
# Find the latest failed run
RUN_ID=$(gh run list --workflow ci.yml --status failure --limit 1 \
  --json databaseId --jq '.[0].databaseId')

# View failed jobs and their logs
gh run view "$RUN_ID" --log-failed

# Download artifacts for inspection
gh run download "$RUN_ID" --dir ./artifacts

# Inspect the failed attempt jobs
gh run view "$RUN_ID" --json status,conclusion,jobs
```

### Batch status snapshot
```bash
# Read the latest run for several workflows in one pass
for workflow in ci.yml test.yml lint.yml; do
  gh run list --workflow "$workflow" --limit 1 \
    --json workflowName,status,conclusion,createdAt
done
```

### Queue snapshot
```bash
# One-shot snapshot of queued and in-progress runs
gh run list --status queued --json workflowName,status,createdAt
gh run list --status in_progress --json workflowName,databaseId,createdAt

# Check workflow concurrency
gh run list --status in_progress --json workflowName \
  | jq 'group_by(.workflowName) | map({workflow: .[0].workflowName, count: length})'

# Report long-running workflows (over 30 minutes)
gh run list --status in_progress --json databaseId,workflowName,createdAt \
  | jq --arg cutoff "$(date -u -d '30 minutes ago' +%Y-%m-%dT%H:%M:%SZ)" \
    '.[] | select(.createdAt < $cutoff) | "⚠️ \(.workflowName) (Run \(.databaseId)) running for >30min"' -r
```

## Advanced Queries

### Custom workflow filters
```bash
# Find workflows with a specific conclusion
gh run list --json workflowName,conclusion --jq '
  group_by(.conclusion) |
  map({conclusion: .[0].conclusion, count: length, workflows: [.[].workflowName] | unique})
'

# Calculate success rate
gh run list --limit 100 --json conclusion --jq '
  group_by(.conclusion) |
  map({conclusion: .[0].conclusion, count: length}) |
  {total: (map(.count) | add), details: .}
'

# Find slowest workflow runs
gh run list --limit 50 --json workflowName,updatedAt,createdAt \
  | jq 'map({
      workflow: .workflowName,
      duration: (((.updatedAt | fromdateiso8601) - (.createdAt | fromdateiso8601)) / 60)
    }) | sort_by(.duration) | reverse | .[0:10]'
```

### Matrix strategy results
```bash
# View the latest matrix run and its jobs
RUN_ID=$(gh run list --workflow matrix.yml --limit 1 \
  --json databaseId --jq '.[0].databaseId')
gh run view "$RUN_ID" --verbose

# Inspect job conclusions (one JSON snapshot)
gh run view "$RUN_ID" --json jobs \
  | jq '.jobs[] | {name: .name, conclusion: .conclusion}'
```

### Workflow caching analysis
```bash
# Check cache usage in a workflow
gh api repos/:owner/:repo/actions/cache/usage

# View cache entries
gh api repos/:owner/:repo/actions/caches \
  --jq '.actions_caches[] | {key: .key, size_mb: (.size_in_bytes / 1024 / 1024)}'
```

### Workflow billing and usage
```bash
# Get Actions usage (minutes)
gh api repos/:owner/:repo/actions/runs \
  --jq 'reduce .workflow_runs[] as $run (0; . + ($run.run_duration_ms // 0)) | . / 60000 | "Total minutes: \(.)"'

# Get artifact storage usage
gh api repos/:owner/:repo/actions/artifacts \
  --jq 'reduce .artifacts[] as $a (0; . + $a.size_in_bytes) | . / 1024 / 1024 / 1024 | "Total GB: \(.)"'

# Run count since a month start date (example: 2026-12-01)
gh run list --created ">=2026-12-01" --limit 1000 --json databaseId \
  | jq 'length | "Runs since 2026-12-01: \(.)"'
```

## Tips and Best Practices

1. **Local CI only**: run the repository's local CI command; never make hosted
   checks the delivery gate.
2. **Read once**: fetch run state with `gh run list` / `gh run view`; wait on a
   local process with `hc wait` or event notifications.
3. **Bound output**: use `--limit`, `--json` and `jq` instead of dumping every
   run.
4. **Failures first**: `--log-failed` is cheaper than the full run log.
5. **Artifacts**: `gh run download` writes to disk; use `--dir` and clean up.
6. **Cache dependencies**: inspect cache usage before deleting entries.
7. **Secrets management**: rotate secrets with `gh secret set`; never print
   secret values in reports.
8. **Clean up deliberately**: delete old runs or caches only under explicit
   authorization.
9. **Debug locally**: use local tools such as `act` for workflow experiments;
   do not exercise hosted CI.
10. **Report raw evidence**: include the command, timestamp and an output
    excerpt.

## Quick Reference

```bash
# Workflows (read-only)
gh workflow list                               # List workflows
gh workflow list --all                         # Include disabled workflows
gh workflow view ci.yml                        # View workflow details
gh workflow view ci.yml --yaml                 # View workflow YAML
gh workflow view ci.yml --ref dev              # View a branch version

# Runs (read-only)
gh run list                                    # List recent runs
gh run list --workflow ci.yml                  # List runs for a workflow
gh run view <run-id>                           # View run details
gh run view <run-id> --verbose                 # View job steps
gh run view <run-id> --json status,conclusion  # Structured status
gh run view <run-id> --exit-status              # Single failed-run check

# Logs & artifacts (read-only)
gh run view <run-id> --log                     # View logs
gh run view <run-id> --log-failed              # View failed logs
gh run download <run-id> --dir ./artifacts     # Download artifacts
gh api repos/:owner/:repo/actions/runs/<run-id>/artifacts \
  --jq '.artifacts[] | {name: .name, id: .id}' # List artifact metadata

# Secrets & variables (configuration)
gh secret list                                 # List secrets
gh variable list                               # List variables
gh variable get NAME                           # Read one variable

# Maintenance (explicit authorization required)
gh run cancel <run-id>                         # Cancel run
gh run delete <run-id>                         # Delete run
```
