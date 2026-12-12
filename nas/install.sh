#!/usr/bin/env bash
# NAS : des disques durs dans le serveur pour les films, la musique, les photos, les documents et les sauvegardes.
# 1 disque : Btrfs simple. 2 disques : miroir (RAID 1), un disque peut mourir sans rien perdre.
# Btrfs vérifie chaque fichier (sommes de contrôle) ; une vérification par mois et la surveillance SMART
# préviennent sur le téléphone (tableau de bord) quand un disque s'abîme.
# Les applis gardent leurs chemins (/srv/medias, /srv/immich/photos…) : ce sont des « bind mounts » vers le NAS.
# Usage : sudo bash nas/install.sh                       liste les disques (ou remet la configuration si le NAS existe)
#         sudo bash nas/install.sh /dev/sdX [/dev/sdY]   EFFACE ces disques et y installe le NAS
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Lance avec : sudo bash nas/install.sh"; exit 1; }
SRV=${NAS_SRV:-/srv} FSTAB=${NAS_FSTAB:-/etc/fstab} ETAT=${NAS_ETAT:-/etc/homelab}  # NAS_* : seulement pour les essais
NAS="$SRV/nas"
A=/opt/homelab/apps
# dossier sur le NAS : chemin utilisé par les applis
DOSSIERS="medias:medias immich-photos:immich/photos paperless-documents:paperless/documents sauvegardes:sauvegardes"
APPS="jellyfin navidrome immich paperless"
grep -qs " $NAS btrfs " "$FSTAB" && DEJA=1 || DEJA=""

command -v mkfs.btrfs >/dev/null && command -v smartctl >/dev/null && command -v rsync >/dev/null \
  || { apt-get update; DEBIAN_FRONTEND=noninteractive apt-get -y install btrfs-progs smartmontools rsync; }

SYSTEME=$(lsblk -snro NAME,TYPE "$(findmnt -nvo SOURCE /)" | awk '$2=="disk"{print $1}')  # le SSD d'Ubuntu, jamais touché

if [ $# -eq 0 ] && [ -z "$DEJA" ]; then
  echo "Disques du serveur (le SSD d'Ubuntu, $SYSTEME, n'est pas listé) :"
  lsblk -dpno NAME,SIZE,MODEL,TRAN,TYPE | awk -v s="/dev/$SYSTEME" '$NF=="disk" && $1!=s && $1!~/zram/'
  echo
  echo "Puis, ATTENTION, ça efface les disques choisis :"
  echo "  sudo bash nas/install.sh /dev/sdX            (1 disque)"
  echo "  sudo bash nas/install.sh /dev/sdX /dev/sdY   (2 disques de même taille en miroir, conseillé)"
  exit 0
fi

if [ $# -gt 0 ]; then
  [ -z "$DEJA" ] || { echo "Le NAS est déjà installé (voir $FSTAB) : rien n'est effacé."; exit 1; }
  [ $# -le 2 ] || { echo "1 ou 2 disques seulement."; exit 1; }
  for d in "$@"; do
    [ -b "$d" ] || { echo "$d n'existe pas."; exit 1; }
    case $(lsblk -dno TYPE "$d") in disk|loop) ;; *) echo "$d : donne un disque entier (ex. /dev/sdb), pas une partition."; exit 1 ;; esac
    [ "$(lsblk -dno NAME "$d")" != "$SYSTEME" ] || { echo "$d est le disque d'Ubuntu : refusé."; exit 1; }
    ! lsblk -no MOUNTPOINTS "$d" | grep -q . || { echo "$d est utilisé (monté) : refusé."; exit 1; }
  done
  echo "Ces disques vont être EFFACÉS :"
  lsblk -dpno NAME,SIZE,MODEL "$@"
  read -rp "Écris EFFACER pour continuer : " OK
  [ "$OK" = EFFACER ] || { echo "Annulé."; exit 1; }
  if [ $# -eq 2 ]; then mkfs.btrfs -f -L NAS -d raid1 -m raid1 "$@"; else mkfs.btrfs -f -L NAS "$1"; fi
  udevadm settle 2>/dev/null || true
  UUID=$(blkid -s UUID -o value "$1")
  mkdir -p "$NAS"
  # nofail : un disque absent n'empêche pas le serveur de démarrer (le tableau de bord prévient)
  echo "UUID=$UUID $NAS btrfs defaults,noatime,compress=zstd:1,nofail,x-systemd.device-timeout=30s 0 0" >> "$FSTAB"
fi

echo "==> Montage de $NAS"
mkdir -p "$NAS"
mountpoint -q "$NAS" || mount --fstab "$FSTAB" "$NAS"

echo "==> Les applis s'arrêtent le temps de déplacer leurs fichiers"
arretees=""
for a in $APPS; do
  [ -d "$A/$a" ] && (cd "$A/$a" && docker compose stop) && arretees+=" $a"
done

for paire in $DOSSIERS; do
  nom=${paire%%:*} chemin="$SRV/${paire#*:}"
  grep -qs " $chemin none bind" "$FSTAB" && { mountpoint -q "$chemin" || mount --fstab "$FSTAB" "$chemin"; continue; }
  mkdir -p "$NAS/$nom"
  if [ -d "$chemin" ]; then
    chown --reference="$chemin" "$NAS/$nom"; chmod --reference="$chemin" "$NAS/$nom"
    if [ -n "$(ls -A "$chemin")" ]; then
      echo "  $chemin → NAS ($(du -sh "$chemin" | cut -f1))"
      rsync -aHAX "$chemin/" "$NAS/$nom/"
      mkdir -p "$SRV/.avant-nas"; mv "$chemin" "$SRV/.avant-nas/$nom"  # gardé tant que tu n'as pas vérifié
      mkdir -p "$chemin"
    fi
  else
    mkdir -p "$chemin"
  fi
  echo "$NAS/$nom $chemin none bind,nofail,x-systemd.requires-mounts-for=$NAS 0 0" >> "$FSTAB"
  mount --fstab "$FSTAB" "$chemin"
done

if [ "$FSTAB" = /etc/fstab ]; then
  echo "==> Docker attend les disques au démarrage (sinon les applis verraient des dossiers vides)"
  UNITES="$(systemd-escape --path --suffix=mount "$NAS")"
  for paire in $DOSSIERS; do UNITES+=" $(systemd-escape --path --suffix=mount "$SRV/${paire#*:}")"; done
  mkdir -p /etc/systemd/system/docker.service.d
  # Wants (pas Requires) : si un disque meurt, Vaultwarden et les autres applis démarrent quand même
  printf '[Unit]\nWants=%s\nAfter=%s\n' "$UNITES" "$UNITES" > /etc/systemd/system/docker.service.d/nas.conf

  echo "==> Vérification des disques : chaque mois (Btrfs) et en continu (SMART)"
  cat > /etc/systemd/system/nas-verif.service <<UNIT
[Unit]
Description=NAS : relit tous les fichiers et répare ce qui peut l'être (miroir)
RequiresMountsFor=$NAS

[Service]
Type=oneshot
ExecStart=-/usr/bin/btrfs scrub start -B $NAS
ExecStartPost=/bin/sh -c '/usr/bin/btrfs device stats --check $NAS >/dev/null || echo "Erreurs sur les disques du NAS (sudo btrfs device stats $NAS)" > $ETAT/alerte-disques'
UNIT
  cat > /etc/systemd/system/nas-verif.timer <<UNIT
[Unit]
Description=Vérification mensuelle du NAS

[Timer]
OnCalendar=*-*-01 05:00
Persistent=true

[Install]
WantedBy=timers.target
UNIT
  # smartd (smartmontools) lance les scripts de ce dossier quand un disque annonce une panne
  mkdir -p /etc/smartmontools/run.d
  cat > /etc/smartmontools/run.d/50homelab <<'SCRIPT'
#!/bin/sh
echo "Disque en danger : ${SMARTD_DEVICESTRING:-?} (${SMARTD_FAILTYPE:-?})" > /etc/homelab/alerte-disques
SCRIPT
  chmod 755 /etc/smartmontools/run.d/50homelab
  systemctl daemon-reload
  systemctl enable --now nas-verif.timer smartmontools 2>/dev/null || systemctl enable --now nas-verif.timer smartd || true
fi

for a in $arretees; do (cd "$A/$a" && docker compose up -d); done

echo
echo "NAS prêt :"
btrfs filesystem usage -T "$NAS" 2>/dev/null | sed -n '1,4p' || df -h "$NAS"
if [ -d "$SRV/.avant-nas" ]; then
  echo
  echo "Les anciens fichiers sont gardés dans $SRV/.avant-nas (ils prennent encore de la place sur le SSD)."
  echo "Quand tu as vérifié tes films, photos et documents dans les applis, libère le SSD avec :"
  echo "  sudo rm -rf $SRV/.avant-nas"
fi
