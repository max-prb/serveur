#!/bin/sh
# Lancé en root (minecraft@.service) à chaque connexion au port 25565 : démarre Minecraft s'il dort.
# Le serveur s'arrête tout seul après 10 minutes sans joueur (ENABLE_AUTOSTOP) : la mémoire est rendue.
[ "$(docker inspect -f '{{.State.Running}}' minecraft 2>/dev/null)" = true ] || (cd "$(dirname "$0")" && docker compose up -d >/dev/null 2>&1)
exit 0
