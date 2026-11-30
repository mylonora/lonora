#!/usr/bin/env bash
# Prepares what scripts/gate.sh and the Android checks need. .claude/settings.json runs it at every
# session start. Idempotent and quick when everything is present; a step that fails is reported
# and never stops the session. `bash scripts/session_setup.sh android` also prepares apps/android
# (Flutter 3.47.9); set LONORA_SETUP_ANDROID=1 to do that at every session start.
set -uo pipefail
cd "${CLAUDE_PROJECT_DIR:-$(dirname "$0")/..}" || exit 0

FLUTTER_VERSION=3.47.9
FLUTTER_HOME=$HOME/flutter
DB_URL=postgresql+asyncpg://lonora:lonora-local-only@127.0.0.1:5432/lonora_test
LOGS=$(mktemp -d)
missing=()
env_lines=()

# step NAME COMMAND...: runs quietly; on failure records NAME and where its output is.
step() {
  local name=$1 log
  log="$LOGS/$(printf '%s' "$name" | tr -c 'a-zA-Z0-9' _).log"
  shift
  "$@" >"$log" 2>&1 || { missing+=("$name (see $log)"); return 1; }
}
# fresh HASHFILE FILES...: true when the files changed since HASHFILE was written.
fresh() { local f=$1; shift; ! sha256sum --check --status "$f" 2>/dev/null; }
stamp() { local f=$1; shift; sha256sum "$@" >"$f" 2>/dev/null || rm -f "$f"; }
as_root() { if [ "$(id -u)" = 0 ]; then "$@"; elif command -v sudo >/dev/null; then sudo -n "$@"; else return 1; fi; }

# The floorplan plugin: .claude/settings.json enables it, but cloud sessions skip the marketplaces
# a repository declares, so install it here when it is missing.
floorplan() {
  claude plugin list 2>/dev/null | grep -q 'floorplan@floorplan' && return 0
  claude plugin marketplace add haydenschmitty/floorplan && claude plugin install floorplan@floorplan
}
if command -v claude >/dev/null; then step "floorplan plugin" floorplan; else missing+=("floorplan plugin (no claude CLI)"); fi

# Python: the virtualenv the gate uses, with the repository installed editable.
python_deps() {
  local py
  py=$(command -v python3.12 || command -v python3) || return 1
  [ -x .venv/bin/python ] || "$py" -m venv .venv || return 1
  .venv/bin/python -m pip install -q --upgrade pip && .venv/bin/python -m pip install -q -e '.[dev]'
}
if fresh .venv/.session-setup.sha256; then
  rm -f .venv/.session-setup.sha256
  step "python venv (pip install -e '.[dev]')" python_deps &&
    stamp .venv/.session-setup.sha256 pyproject.toml scripts/session_setup.sh
fi
[ -x .venv/bin/python ] && step "model tokenizers" .venv/bin/python scripts/cache_model_tokenizers.py

# Node: the workspace packages. Where corepack cannot keep pnpm in its default directory (one
# that is not writable), it keeps it in ~/.cache.
if command -v pnpm >/dev/null && [ -z "${COREPACK_HOME:-}" ] && ! pnpm --version >/dev/null 2>&1; then
  export COREPACK_HOME=$HOME/.cache/corepack
  env_lines+=("export COREPACK_HOME=$COREPACK_HOME")
fi
if command -v pnpm >/dev/null; then
  if fresh node_modules/.session-setup.sha256; then
    rm -f node_modules/.session-setup.sha256
    step "pnpm install --frozen-lockfile" pnpm install --frozen-lockfile &&
      stamp node_modules/.session-setup.sha256 pnpm-lock.yaml package.json scripts/session_setup.sh
  fi
else
  missing+=("pnpm (Node 22 with pnpm)")
fi

# PostgreSQL on 127.0.0.1:5432 with a role that may create databases (never a production one):
# 16 like CI where the distribution has it, else the distribution's own (Debian 13 has 17).
postgres() {
  if ! pg_isready -q -h 127.0.0.1 -p 5432 2>/dev/null; then
    if ! command -v pg_ctlcluster >/dev/null; then
      as_root apt-get update -q || return 1
      as_root env DEBIAN_FRONTEND=noninteractive apt-get install -y -q postgresql-16 ||
        as_root env DEBIAN_FRONTEND=noninteractive apt-get install -y -q postgresql || return 1
    fi
    as_root pg_ctlcluster "$(pg_lsclusters -h | awk '{print $1; exit}')" main start || return 1
    for _ in 1 2 3 4 5 6 7 8 9 10; do pg_isready -q -h 127.0.0.1 -p 5432 && break; sleep 1; done
  fi
  as_root runuser -u postgres -- psql -q -v ON_ERROR_STOP=1 <<'SQL' || return 1
SELECT 'CREATE ROLE lonora LOGIN CREATEDB PASSWORD ''lonora-local-only'''
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'lonora')\gexec
SELECT 'CREATE DATABASE lonora_test OWNER lonora'
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = 'lonora_test')\gexec
SQL
}
step "postgresql with role lonora" postgres && env_lines+=("export LONORA_DATABASE_URL=$DB_URL")

# Chromium for the chart renderer's captures, through the virtualenv's Playwright. A machine whose
# preinstalled browsers belong to another Playwright version gets this version's in ~/.cache.
chromium() {
  local check='from playwright.sync_api import sync_playwright
with sync_playwright() as p: p.chromium.launch().close()'
  .venv/bin/python -c "$check" && return 0
  export PLAYWRIGHT_BROWSERS_PATH=$HOME/.cache/ms-playwright
  .venv/bin/python -c "$check" 2>/dev/null ||
    env -u PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD .venv/bin/python -m playwright install chromium || return 1
  .venv/bin/python -c "$check" && env_lines+=("export PLAYWRIGHT_BROWSERS_PATH=$PLAYWRIGHT_BROWSERS_PATH")
}
# tests/test_web_browser.py launches /usr/bin/chromium, as CI's runners have it: where it is missing,
# it becomes this Playwright's own full Chromium.
system_chromium() {
  [ -e /usr/bin/chromium ] && return 0
  local exe
  exe=$(.venv/bin/python -c 'from playwright.sync_api import sync_playwright
with sync_playwright() as p: print(p.chromium.executable_path)') && [ -x "$exe" ] && as_root ln -s "$exe" /usr/bin/chromium
}
[ -x .venv/bin/python ] && step "chromium for playwright" chromium && step "/usr/bin/chromium" system_chromium

# Android: Flutter and Node 22, only when asked.
android() {
  if [ "$(flutter --version 2>/dev/null | head -1 | awk '{print $2}')" != "$FLUTTER_VERSION" ] &&
    [ "$("$FLUTTER_HOME/bin/flutter" --version 2>/dev/null | head -1 | awk '{print $2}')" != "$FLUTTER_VERSION" ]; then
    rm -rf "$FLUTTER_HOME" &&
      curl -sSfL "https://storage.googleapis.com/flutter_infra_release/releases/stable/linux/flutter_linux_${FLUTTER_VERSION}-stable.tar.xz" |
      tar -xJ -C "$HOME" || return 1
    git config --global --add safe.directory "$FLUTTER_HOME"
  fi
  export PATH="$FLUTTER_HOME/bin:$PATH"
  (cd apps/android && flutter pub get --enforce-lockfile)
}
if [ "${1:-}" = android ] || [ "${LONORA_SETUP_ANDROID:-}" = 1 ]; then
  step "flutter $FLUTTER_VERSION for apps/android" android && env_lines+=("export PATH=\"$FLUTTER_HOME/bin:\$PATH\"")
  case "$(node --version 2>/dev/null)" in v22.*) ;; *) missing+=("node 22 (found: $(node --version 2>/dev/null || echo none))") ;; esac
fi

if [ -n "${CLAUDE_ENV_FILE:-}" ]; then
  for line in "${env_lines[@]}"; do grep -qxF "$line" "$CLAUDE_ENV_FILE" 2>/dev/null || echo "$line" >>"$CLAUDE_ENV_FILE"; done
fi

echo "Lonora session setup:"
android_done=
[ "${1:-}" = android ] || [ "${LONORA_SETUP_ANDROID:-}" = 1 ] && android_done=", Flutter $FLUTTER_VERSION"
if [ ${#missing[@]} -eq 0 ]; then echo "- ready: venv, tokenizers, pnpm, PostgreSQL (LONORA_DATABASE_URL), Chromium$android_done"; fi
for item in "${missing[@]}"; do echo "- MISSING: $item"; done
[ -n "$android_done" ] ||
  echo "- Android work: run \`bash scripts/session_setup.sh android\` first (Flutter $FLUTTER_VERSION)."
cat <<'EOF'
Reminders:
- Find code with floorplan/architecture.json and floorplan/descriptions/ before any search; update the map in the same commit.
- Ponytail stays on at level full (.claude/skills/ponytail).
- DESIGN.md binds all UI work.
- The work plan is docs/plans/lonora-plan.md: continue from its first unticked step.
EOF
exit 0
