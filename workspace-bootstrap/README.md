# Workspace bootstrap

`bootstrap.py` creates a small, portable workspace shell around the skills in
this repository. It is safe to run repeatedly: existing `Soul.md`, `AGENTS.md`,
instance configuration, scope files, project registries, and Codex settings are
reported as `skipped` unless `--force` is supplied.

```bash
python3 workspace-bootstrap/bootstrap.py \
  --workspace /path/to/project \
  --owner "User" \
  --handle "me" \
  --with-review \
  --with-codex-guards
```

Use `--dry-run --json` to inspect the exact write and symlink plan without
creating a directory or changing an existing file. `--skills-root` selects the
checkout that supplies the skill symlinks; it defaults to the repository that
contains this bootstrap package.

The generated review configuration defaults to local storage and disabled
optional connectors. Add credentials and source registries only in the target
workspace. Nothing in this package contains a token, chat identifier, or
machine-specific home path.
