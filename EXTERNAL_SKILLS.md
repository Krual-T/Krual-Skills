# External Skills & CLI Tools

Upstream-maintained skills and agent CLI tools installed via their official package managers rather than vendored into `skills/`.

## Chrome DevTools CLI / MCP (`ChromeDevTools/chrome-devtools-mcp`)

Official Google Chrome DevTools CLI and MCP server built on CDP and Puppeteer. Provides interactive browser control, viewport/full-page/element screenshots, `.mp4` screencasts, source-mapped console inspection, network request/response dumps, CSS style inspection, performance traces, heap snapshots, and Lighthouse audits.

- Upstream repository: https://github.com/ChromeDevTools/chrome-devtools-mcp
- Requirements: Node.js LTS, Google Chrome

### Install Globally (Recommended: Decoupled CLI)

```bash
npm i -g chrome-devtools-mcp@latest
chrome-devtools --version
```

The package bundles official agent skills under `$(npm root -g)/chrome-devtools-mcp/skills/`:

- `chrome-devtools-cli` — primary CLI workflow (recommended as the main entry)
- Specialized debugging skills (load on demand): `debug-optimize-lcp`, `memory-leak-debugging`, `cookie-debugging`, `a11y-debugging`, `inspect-in-devtools`, `troubleshooting`

### Privacy & Telemetry Opt-Out

Set in your shell environment to disable anonymous usage statistics and update checks:

```bash
export CHROME_DEVTOOLS_MCP_NO_USAGE_STATISTICS=1
export CHROME_DEVTOOLS_MCP_NO_UPDATE_CHECKS=1
```

### Remote Browser Debugging (SSH / Tailscale)

1. Start Chrome on the target machine with a dedicated debug profile (Chrome 136+ requires a non-default `--user-data-dir`):
   ```bash
   google-chrome --remote-debugging-port=9222 --user-data-dir=/tmp/chrome-debug-profile
   ```
2. Forward port `9222` to localhost over SSH (never expose `9222` on `0.0.0.0`):
   ```bash
   ssh -N -L 127.0.0.1:19222:127.0.0.1:9222 <remote-host>
   ```
3. Point `chrome-devtools-mcp` / CLI at `--browserUrl=http://127.0.0.1:19222`.

### Update & Uninstall

```bash
npm i -g chrome-devtools-mcp@latest
# Uninstall
chrome-devtools stop && npm uninstall -g chrome-devtools-mcp
```
