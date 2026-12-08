---
name: opencode-verify
description: Verify effective OpenCode configuration or plugin changes using native config inspection and a real authorized hc Writer turn. Do NOT use for ordinary code tests or a separate synthetic dispatch.
---

# OpenCode config verification

1. Confirm the changed source and effective config in the assigned worktree, including project overrides, pinned model, permissions and default-disabled MCP. Use native CLI help/debug config and existing plugin tests; do not print secrets.
2. For runtime activation, synchronize only changed components from the approved merged source, then use one existing authorized Issue and its assigned Pi/Writer in hc default Core. Do not replace live agents or launch a duplicate smoke worker.
3. Observe the actual native model/provider, requested skill tool result, bounded permission outcomes and task artifact/commit. An expected deny must stay denied; do not broaden permissions to achieve PASS.
4. Report source PASS separately from native E2E. If no safe existing task is available, mark NATIVE_E2E_PENDING. No repeated test prompts, new orchestration or tmux sessions.
