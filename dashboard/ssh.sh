#!/usr/bin/env bash
# SSH plus sûr : fermé au réseau de la maison (ouvert seulement par Tailscale), connexion root interdite,
# et par clé seulement dès qu'une clé est enregistrée dans ~/.ssh/authorized_keys (voir apps/GUIDE.md).
# Accès de secours, sans SSH : le Terminal du tableau de bord, ou l'écran du serveur.
# Usage : sudo bash dashboard/ssh.sh   (à relancer après avoir ajouté ta clé)
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Lance avec : sudo bash dashboard/ssh.sh"; exit 1; }
USER_NAME="${SUDO_USER:?Lance avec sudo depuis ton compte}"
HOME_DIR="$(getent passwd "$USER_NAME" | cut -d: -f6)"
CLES="$HOME_DIR/.ssh/authorized_keys"
CONF=/etc/ssh/sshd_config.d/10-homelab.conf  # 10- : lu avant les autres fichiers, c'est lui qui compte

ANCIENNE=$(cat "$CONF" 2>/dev/null || true)
{
  echo "PermitRootLogin no"
  echo "MaxAuthTries 3"
  if grep -qsE '^(ssh-(ed25519|rsa)|ecdsa-|sk-)' "$CLES"; then
    echo "PasswordAuthentication no"
    echo "KbdInteractiveAuthentication no"
  fi
} > "$CONF"
mkdir -p /run/sshd  # absent tant que personne ne s'est connecté en SSH depuis le démarrage : « sshd -t » refuserait tout
sshd -t || { if [ -n "$ANCIENNE" ]; then echo "$ANCIENNE" > "$CONF"; else rm -f "$CONF"; fi; echo "SSH refuse cette configuration : rien n'a changé."; exit 1; }
systemctl reload ssh 2>/dev/null || true  # Ubuntu démarre sshd à chaque connexion : la config est relue de toute façon

echo "==> SSH fermé au réseau de la maison (ouvert par Tailscale)"
ufw allow in on tailscale0 >/dev/null
ufw delete allow OpenSSH >/dev/null 2>&1 || true

echo
if grep -q "PasswordAuthentication no" "$CONF"; then
  echo "SSH : par clé seulement, par Tailscale seulement. Le mot de passe ne marche plus en SSH (ni dans WinSCP)."
else
  echo "SSH : par Tailscale seulement, encore avec mot de passe : aucune clé dans $CLES."
  echo "Ajoute la clé de ton PC (apps/GUIDE.md, « SSH par clé »), puis relance : sudo bash ~/serveur/dashboard/ssh.sh"
fi
