#!/usr/bin/env bash
# UNO Q Industrial Edge Gateway - Safe Fast-Forward Update Script
# Target platform: Debian 13 ARM64 (/home/arduino/unoq_edge_gateway)
#
# Responsibilities:
#   1. Verify execution inside the Git repository checkout on branch 'develop'
#   2. Refuse to proceed if there are local modifications to tracked/unignored files
#   3. Fetch and fast-forward pull 'origin/develop' (never commits or pushes)
#   4. Preserve .env, secrets/, and all persistent runtime bind-mount data
#   5. Invoke deploy_unoq.sh to rebuild/recreate only changed containers

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
TARGET_BRANCH="develop"

log_info() {
  printf '[INFO]  %s\n' "$*"
}

log_error() {
  printf '[ERROR] %s\n' "$*" >&2
}

die() {
  log_error "$*"
  exit 1
}

main() {
  command -v git >/dev/null 2>&1 || die "git is required but not installed."

  cd "$REPO_ROOT"

  local git_top
  git_top="$(git rev-parse --show-toplevel 2>/dev/null || true)"
  if [ -z "$git_top" ] || [ "$(cd "$git_top" && pwd)" != "$REPO_ROOT" ]; then
    die "Script must be run from inside the UNO Q repository checkout (${REPO_ROOT})."
  fi

  local current_branch
  current_branch="$(git symbolic-ref --short HEAD 2>/dev/null || true)"
  if [ "$current_branch" != "$TARGET_BRANCH" ]; then
    die "Expected branch '${TARGET_BRANCH}', but currently on '${current_branch:-DETACHED_HEAD}'. Refusing to update."
  fi

  if [ -d "${REPO_ROOT}/.git/rebase-merge" ] || [ -d "${REPO_ROOT}/.git/rebase-apply" ] || [ -f "${REPO_ROOT}/.git/MERGE_HEAD" ]; then
    die "Repository has an unfinished merge or rebase. Resolve manually before updating."
  fi

  # Refuse to overwrite any local tracked modifications or untracked non-ignored files
  local dirty_status
  dirty_status="$(git status --porcelain)"
  if [ -n "$dirty_status" ]; then
    log_error "Local modifications detected in repository checkout:"
    printf '%s\n' "$dirty_status" >&2
    die "Refusing to overwrite local modifications. Commit, stash, or clean tracked changes before updating."
  fi

  log_info "Fetching origin/${TARGET_BRANCH}..."
  git fetch origin "$TARGET_BRANCH"

  log_info "Pulling origin/${TARGET_BRANCH} with --ff-only..."
  if ! git pull --ff-only origin "$TARGET_BRANCH"; then
    die "Fast-forward pull failed (local branch has diverged from origin/${TARGET_BRANCH}). Resolve manually; never force-resetting."
  fi

  log_info "Repository updated cleanly on '${TARGET_BRANCH}'. Runtime .env, secrets/, and persistent data preserved."
  log_info "Invoking deployment script to reconcile and update changed containers..."
  exec bash "${SCRIPT_DIR}/deploy_unoq.sh"
}

main "$@"
