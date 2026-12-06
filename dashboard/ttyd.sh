#!/usr/bin/env bash
# Installe ttyd officiel (1.7.7) : la version d'Ubuntu ne contient pas la page web du terminal (erreur 404).
set -euo pipefail
VERSION=1.7.7
SHA=8a217c968aba172e0dbf3f34447218dc015bc4d5e59bf51db2f2cd12b7be4f55
curl -fsSL -o /tmp/ttyd "https://github.com/tsl0922/ttyd/releases/download/$VERSION/ttyd.x86_64"
echo "$SHA  /tmp/ttyd" | sha256sum -c --quiet
install -m 755 /tmp/ttyd /usr/local/bin/ttyd
rm -f /tmp/ttyd
