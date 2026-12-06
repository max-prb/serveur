#!/bin/bash
# Lancé par ttyd pour chaque onglet : « ?arg=claude » ouvre Claude Code, sinon un terminal normal.
cd ~ || exit
[ "${1:-}" = claude ] && "$HOME/.local/bin/claude"
exec bash -l
