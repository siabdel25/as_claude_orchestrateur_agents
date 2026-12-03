#!/usr/bin/env bash
# Mise à jour du pilote NVIDIA (Debian 13, RTX 3060) via le dépôt officiel NVIDIA.
# À lancer avec : sudo bash update-nvidia.sh   (puis redémarrer)
set -euo pipefail

echo "== Pilote actuel =="
nvidia-smi --query-gpu=driver_version --format=csv,noheader || true

echo "== Arrêt d'Ollama (libère la carte) =="
systemctl stop ollama 2>/dev/null || true
echo "(ComfyUI : arrêtez-le si besoin avec systemctl --user stop comfyui)"

echo "== Dépôt NVIDIA =="
cd "$(mktemp -d)"
wget -q https://developer.download.nvidia.com/compute/cuda/repos/debian13/x86_64/cuda-keyring_1.1-1_all.deb
dpkg -i cuda-keyring_1.1-1_all.deb
apt-get update

echo "== Version proposée =="
apt-cache policy nvidia-open | head -5

echo "== Simulation (aucun changement) : vérifiez les paquets retirés =="
apt-get install -s nvidia-open | grep -E '^(Inst|Remv)' | head -60
read -r -p "Continuer l'installation ? [o/N] " rep
[ "$rep" = "o" ] || { echo "Abandon."; exit 1; }

echo "== Installation =="
apt-get install -y nvidia-open

echo
echo "Terminé. REDÉMARREZ maintenant (sudo reboot), puis vérifiez : nvidia-smi"
echo "Retour arrière si l'écran ne démarre pas (console Ctrl+Alt+F3) :"
echo "  sudo apt-get install nvidia-driver=550.163.01-2 && sudo reboot"
