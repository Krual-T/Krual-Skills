# External Skills

Upstream-maintained skills that are better installed via their official CLI or package manager rather than vendored into `skills/`.

## Modern Web Guidance (`GoogleChrome/modern-web-guidance`)

Stewarded by the Chrome, Edge, Firefox, and MDN teams. The installed skill is a lightweight trigger (`SKILL.md`), while search, guide retrieval, and legacy-pattern scanning run locally through the zero-dependency `modern-web-guidance` npm CLI (offline semantic + BM25 search once cached).

- Upstream repository: https://github.com/GoogleChrome/modern-web-guidance
- Documentation: https://developer.chrome.com/docs/modern-web-guidance
- Requirements: Node.js >= 22

### Install (Recommended: npm CLI)

Install globally for Antigravity CLI and Codex (non-interactive, skips `chrome-extensions` by default):

```bash
DISABLE_TELEMETRY=1 npx -y modern-web-guidance@latest install -g -a antigravity-cli -a codex -y --no-telemetry
```

Or run the interactive installer to pick target agents and optional skill packs (such as `chrome-extensions`):

```bash
npx modern-web-guidance@latest install --choose
```

This installs the skill to `~/.agents/skills/modern-web-guidance` and registers it with the selected agents.

### Alternative: Native Agent Plugins

If you prefer managing updates through each agent's built-in plugin system instead of `npx skills`:

- **Antigravity**: Install **Modern Web Guidance** from the Agent Marketplace (or `agy plugin install https://github.com/GoogleChrome/modern-web-guidance`).
- **Codex**:
  ```bash
  codex plugin marketplace add GoogleChrome/modern-web-guidance
  codex plugin add modern-web-guidance@googlechrome
  ```

### Update & Uninstall

```bash
# Update installed skills
npx modern-web-guidance@latest update

# Uninstall
npx modern-web-guidance@latest uninstall
```

### Verify & Common Options

```bash
# Verify local CLI search works
npx -y modern-web-guidance@latest search "confirmation modal dialog"

# Use offline after initial npm cache warm-up
npx --offline modern-web-guidance search "responsive data table"
```

- **Disable telemetry permanently**: create `~/.mwgrc` (or a project-level `.mwgrc`) with `{"telemetry": false}`, or export `DISABLE_TELEMETRY=1` in your shell profile.
- **Note on flag forwarding**: `modern-web-guidance install` forwards extra flags to `npx skills add`; use `DISABLE_TELEMETRY=1` together with `--no-telemetry` (rather than `--telemetry=false`) during `install`.
