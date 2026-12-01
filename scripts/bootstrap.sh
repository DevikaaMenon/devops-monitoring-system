#!/usr/bin/env bash
# T2.1: install Ansible in a Python venv plus the collections the playbooks need.
# Usage: ./scripts/bootstrap.sh            (run once per laptop; safe to re-run)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VENV="$HOME/.venvs/ansible"

missing=()
for p in python3-venv python3-pip git curl jq; do dpkg -s "$p" >/dev/null 2>&1 || missing+=("$p"); done
if [ ${#missing[@]} -gt 0 ]; then
  echo "Installing system packages: ${missing[*]} (needs sudo)"
  sudo apt-get update && sudo apt-get install -y "${missing[@]}"
fi

[ -x "$VENV/bin/python" ] || python3 -m venv "$VENV"
"$VENV/bin/pip" install --quiet --upgrade pip
"$VENV/bin/pip" install --quiet -r "$ROOT/ansible/requirements.txt"
"$VENV/bin/ansible-galaxy" collection install -r "$ROOT/ansible/requirements.yml"

VAULT_PASS="$ROOT/ansible/.vault_pass"
if [ ! -s "$VAULT_PASS" ]; then
  read -rsp "Ansible Vault password (ask Devika; it's never stored in Git): " vp; echo
  ( umask 077; printf '%s\n' "$vp" > "$VAULT_PASS" )
fi

grep -q '.venvs/ansible/bin' "$HOME/.bashrc" || echo 'export PATH="$HOME/.venvs/ansible/bin:$PATH"' >> "$HOME/.bashrc"
"$VENV/bin/ansible" --version | head -1
echo "Done. Open a new terminal (or: source ~/.bashrc), then: cd ansible && ansible localhost -m ping"
