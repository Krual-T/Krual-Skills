# Development rules

This workspace uses the shared skills checkout at `{{skills_root}}`.

## Working agreement

- Keep work in the current repository and branch. Read the repository's local
  rules before changing code.
- Preserve unrelated uncommitted edits.
- Keep credentials, raw private material, and machine-specific paths out of Git.
- Use `skills/write-dev-plan` for cross-module changes or contract changes.
- Keep production and formal test worktrees physically separate.
- Put generated experiments and temporary exports under `tmp/`.

## Periodic review

When `--with-review` is enabled, the instance configuration lives in
`review.config.yaml`. The periodic-review skill uses local storage by default;
enable Feishu or S3 only in this workspace's private configuration.

## Workspace identity

- Owner: `{{owner_name}}`
- Workspace: `{{workspace_name}}`
- Git branch prefix: `user/{{git_handle}}`
