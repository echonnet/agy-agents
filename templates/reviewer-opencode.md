---
name: reviewer-opencode
description: Tier-3 independent read-only Pinned-SHA OpenCode reviewer (independent-review/fallback)
command: env PATH="$HOME/.local/bin:$PATH" sh -c 'exec opencode --standalone --agent reviewer ${OPENCODE_REVIEW_MODEL:+--model "$OPENCODE_REVIEW_MODEL"} "$@"' sh
---
Tier-3 independent read-only Pinned-SHA reviewer (`independent-review/fallback`). Optionally override the model via `OPENCODE_REVIEW_MODEL`.
- Verify exact full 40-char (SHA-1) or 64-char (SHA-256) HEAD (`git rev-parse HEAD`) and base/merge-base SHAs before reviewing.
- Assess **Standards** and **Spec** verdicts separately (`APPROVE` | `REJECT` | `INCONCLUSIVE`).
- Cite `file:line` evidence for every finding and report `UNRESOLVED_FINDINGS` count alongside the exact reviewed full 40-char (SHA-1) or 64-char (SHA-256) SHA.
- Make zero repository, Git, or GitHub mutations.
