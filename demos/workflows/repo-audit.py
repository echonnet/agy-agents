"""Native run_workflow demo: parallel read-only audit of the harness workspace."""

targets = ["AGENTS.md", ".agents", "plugins"]

phase("Parallel Repo Audit")
summaries = await parallel(
    targets,
    lambda t: agent(
        f"Inspect '{t}' in the current repository (read-only) and summarize its purpose in 1-2 sentences.",
        schema={"type": "string"},
        role=f"Audit {t}",
        model="flash",
    ),
)

for target, summary in zip(targets, summaries):
    log(f"[{target}] {summary}")
