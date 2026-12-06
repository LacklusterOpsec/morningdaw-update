# Commands (run from the repo root, PowerShell)

uv run --script morningdaw_update.py status
uv run --script morningdaw_update.py check --force
uv run --script morningdaw_update.py run --dry-run
uv run --script morningdaw_update.py gui --selftest     # prints one status reading, no window left open
uv run --script morningdaw_update.py tui

uv run --script tests/test_offline.py                   # whole suite
uvx ruff check morningdaw_update.py morningdaw_gui.py morningdaw_tui.py tests

openspec list --specs
openspec list
openspec validate --all --strict
openspec archive "<change>" --yes

# Linux verification: copy the repo into WSL first; uv is only on PATH in a login shell.
wsl -d Ubuntu -e bash -lc "rm -rf ~/mdt && cp -r /mnt/k/Fast-Source/morningdaw-update/. ~/mdt/"
wsl -d Ubuntu -e bash -lc 'cd ~/mdt && uv run --script morningdaw_update.py check'

gh run list --limit 3
gh run view <id> --log-failed

# PowerShell trap: inside double quotes PowerShell eats $? and $var; single-quote the whole wsl command.