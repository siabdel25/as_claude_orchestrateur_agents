#!/usr/bin/env bash
# Pilote la version démo de Harness (Docker).
#
#   ./demo/run-demo.sh up       génère les données fictives, démarre la pile, affiche l'adresse et les identifiants
#   ./demo/run-demo.sh info     rappelle l'adresse et les identifiants
#   ./demo/run-demo.sh data     régénère seulement les données fictives (./demo/data)
#   ./demo/run-demo.sh bench    lance le benchmark Documents dans le conteneur (appelle Claude : environ 0,06 $)
#   ./demo/run-demo.sh logs     suit les journaux
#   ./demo/run-demo.sh down     arrête la pile (les données restent)
#   ./demo/run-demo.sh reset    arrête et SUPPRIME les volumes de la démo (base, fichiers, config) et ./demo/data
set -euo pipefail

cd "$(dirname "$0")/.."
ENV_FILE=demo/.env.demo
COMPOSE=(docker compose -p harness-demo -f docker-compose.demo.yml --env-file "$ENV_FILE")

rand() { head -c 48 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | cut -c1-"${1:-20}"; }
getv() { grep -E "^$1=" "$ENV_FILE" | head -1 | cut -d= -f2-; }

ensure_env() {
  if [ ! -f "$ENV_FILE" ]; then
    cp demo/env.demo.example "$ENV_FILE"
    chmod 600 "$ENV_FILE"
    sed -i "s|__SECRET__|$(rand 50)|; s|__PG__|$(rand 24)|; s|__ADMIN__|$(rand 16)|; s|__GUEST__|$(rand 16)|" "$ENV_FILE"
    echo "Fichier $ENV_FILE créé (identifiants aléatoires)."
  fi
  if [ -z "$(getv ANTHROPIC_API_KEY)" ] && [ -t 0 ]; then
    read -r -s -p "Clé ANTHROPIC_API_KEY (Entrée pour continuer sans clé) : " key || true
    echo
    if [ -n "${key:-}" ]; then sed -i "s|^ANTHROPIC_API_KEY=.*|ANTHROPIC_API_KEY=${key}|" "$ENV_FILE"; fi
  fi
}

info() {
  local port; port="$(getv WEB_PORT)"
  cat <<EOF

Démo Harness : http://localhost:${port}
  Administrateur : $(getv HARNESS_ADMIN_USER) / $(getv HARNESS_ADMIN_PASSWORD)
  Utilisatrice   : $(getv HARNESS_DEMO_USER) / $(getv HARNESS_DEMO_PASSWORD)   (sans droits d'administration)
  Fichiers à joindre : ./demo/data   (factures/, contrats/, images/, notes/ ; ne joignez pas attendu/)
  Clé Claude : $([ -n "$(getv ANTHROPIC_API_KEY)" ] && echo "renseignée" || echo "absente (mission préchargée seulement)")
  Scénario : docs/demo-scenario.md
EOF
}

export DEMO_UID="$(id -u)" DEMO_GID="$(id -g)"
cmd="${1:-up}"
case "$cmd" in
  up)
    ensure_env
    mkdir -p demo/data
    "${COMPOSE[@]}" up -d --build
    port="$(getv WEB_PORT)"
    echo -n "Attente de l'interface sur le port ${port} "
    for _ in $(seq 1 90); do
      code="$(curl -s -o /dev/null -w '%{http_code}' "http://localhost:${port}/api/auth/me/" || true)"
      case "$code" in 200|401|403) echo " prête."; info; exit 0 ;; esac
      echo -n "."; sleep 2
    done
    echo; echo "L'interface ne répond pas : ./demo/run-demo.sh logs" >&2; exit 1 ;;
  info) ensure_env; info ;;
  data) ensure_env; mkdir -p demo/data; "${COMPOSE[@]}" run --rm demo-data ;;
  bench) "${COMPOSE[@]}" exec api python manage.py run_benchmark documents ;;
  logs) "${COMPOSE[@]}" logs -f --tail=100 ;;
  down) "${COMPOSE[@]}" down ;;
  reset)
    read -r -p "Supprimer les volumes de la démo (base, fichiers, config) et demo/data ? [o/N] " rep
    [ "${rep:-n}" = "o" ] || { echo "Annulé."; exit 1; }
    "${COMPOSE[@]}" down -v
    rm -rf demo/data ;;
  *) sed -n '2,12p' "$0"; exit 2 ;;
esac
