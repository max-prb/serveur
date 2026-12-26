#!/usr/bin/env bash
# Actions administrateur du tableau de bord. Le tableau de bord peut lancer CE script avec sudo sans mot de passe
# (voir /etc/sudoers.d/homelab) : il n'accepte que les actions et les noms listés ici.
set -euo pipefail
SYSTEMD=" homelab-dashboard homelab-ttyd homelab-bureau tailscaled NetworkManager ollama docker anna coach-valorant homelab-comfyui "
DOCKER=" jellyfin immich vaultwarden adguard navidrome paperless home-assistant actual speedtest minecraft "
APPS=/opt/homelab/apps
non() { echo "refusé : $*" >&2; exit 2; }
compose() { (cd "$APPS/$1" && shift && docker compose "$@"); }

eco() {  # on = cartes graphiques limitées à 60 % et processeur sans turbo ; off = réglages d'usine
  nvidia-smi -pm 1 >/dev/null 2>&1 || true
  nvidia-smi --query-gpu=index,power.min_limit,power.default_limit --format=csv,noheader,nounits 2>/dev/null |
  while IFS=', ' read -r i min def; do
    if [ "$1" = on ]; then lim=$(awk -v m="$min" -v d="$def" 'BEGIN{l=d*0.6; if (l<m) l=m; printf "%d", l}')
    else lim=$(LC_ALL=C printf '%.0f' "$def"); fi  # LC_ALL=C : en français, bash attend « 200,00 » et refuse « 200.00 »
    nvidia-smi -i "$i" -pl "$lim" >/dev/null || echo "carte $i : limite non appliquée" >&2
  done
  [ -w /sys/devices/system/cpu/intel_pstate/no_turbo ] && echo "$([ "$1" = on ] && echo 1 || echo 0)" > /sys/devices/system/cpu/intel_pstate/no_turbo
  for f in /sys/devices/system/cpu/cpu*/cpufreq/energy_performance_preference; do
    [ -w "$f" ] && echo "$([ "$1" = on ] && echo power || echo balance_performance)" > "$f" 2>/dev/null || true
  done
  mkdir -p /etc/homelab && echo "$1" > /etc/homelab/eco && chmod 644 /etc/homelab/eco
}

case "${1:-}" in
  service)
    act="${2:-}" nom="${3:-}"
    [[ $act =~ ^(start|stop|restart)$ ]] || non "$act"
    if [[ $DOCKER == *" $nom "* ]]; then
      [ -d "$APPS/$nom" ] || non "$nom n'est pas installé"
      case $act in start) compose "$nom" up -d ;; stop) compose "$nom" stop ;; restart) compose "$nom" restart ;; esac
      # Minecraft : « Arrêter » ferme aussi le port (sinon une connexion le réveillerait), « Démarrer » le rouvre
      if [ "$nom" = minecraft ] && [ -f /etc/systemd/system/minecraft.socket ]; then
        if [ "$act" = stop ]; then systemctl stop minecraft.socket; else systemctl start minecraft.socket; fi
      fi
    elif [[ $SYSTEMD == *" $nom "* ]]; then systemctl "$act" "$nom"
    else non "$nom"; fi ;;
  journal)
    nom="${2:-}"
    if [[ $DOCKER == *" $nom "* ]]; then compose "$nom" logs --tail 80 --no-color
    elif [[ $SYSTEMD == *" $nom "* ]]; then journalctl -u "$nom" -n 80 --no-pager -o short
    else non "$nom"; fi ;;
  docker-etat)  # « nom nombre_de_conteneurs_actifs » pour chaque application installée
    command -v docker >/dev/null || exit 0
    for n in $DOCKER; do [ -d "$APPS/$n" ] && echo "$n $(compose "$n" ps -q --status running | wc -l)"; done; true ;;
  alimentation)
    case "${2:-}" in reboot|poweroff|suspend) systemctl "$2" ;; *) non "${2:-}" ;; esac ;;
  eco)
    case "${2:-}" in on|off) eco "$2" ;; restaurer) [ "$(cat /etc/homelab/eco 2>/dev/null)" = on ] && eco on; true ;; *) non "${2:-}" ;; esac ;;
  rgb)  # rgb.py vérifie lui-même ses arguments (groupes et couleur)
    python3 "$(dirname "$0")/rgb.py" "${@:2}" ;;
  maj)
    systemctl is-active -q homelab-maj && non "mise à jour déjà en cours"
    systemd-run --unit=homelab-maj --collect bash -c \
      'apt-get update && DEBIAN_FRONTEND=noninteractive apt-get -y -o Dpkg::Options::=--force-confold full-upgrade && apt-get -y autoremove && snap refresh && echo "Mise à jour terminée."' ;;
  sauvegarde)
    systemctl start --no-block homelab-sauvegarde ;;
  maj-journal)
    journalctl -u homelab-maj -n 30 --no-pager -o cat 2>/dev/null || true ;;
  tuer)
    pid="${2:-}"
    [[ $pid =~ ^[0-9]+$ ]] && [ "$pid" -gt 1 ] || non "$pid"
    kill -TERM "$pid" ;;
  *) non "${1:-}" ;;
esac
