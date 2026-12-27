# Tool usage

Search code with `rg` and read only the relevant line window. Use absolute
working directories for shell commands. Keep command output small and inspect
the result before making a dependent change.

For a long-running command, report the command and its purpose before running
it. Store temporary artifacts under `tmp/` and never put credentials in them.
