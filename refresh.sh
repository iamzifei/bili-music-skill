#!/usr/bin/env bash
#
# One-command refresh: pull anything newly favourited on Bilibili, tag it, and
# push it into Apple Music as a playlist.
#
#   ./refresh.sh                      sync sources.txt, deliver to Apple Music
#   ./refresh.sh --target qq-music    deliver somewhere else
#   ./refresh.sh --target apple-music,netease   several at once
#   ./refresh.sh --dry-run            show what would be downloaded, touch nothing
#   ./refresh.sh <url-or-name>        one-off source, ignoring sources.txt
#
# Targets: apple-music (fully automated) | netease | qq-music | folder
#
# Safe to run repeatedly: already-downloaded tracks are skipped, and the Apple
# Music import looks tracks up in the library before adding, so nothing is
# duplicated.

set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SOURCES_FILE="${REPO_DIR}/sources.txt"
LOG_DIR="${HOME}/Library/Logs/bili-music"
LOG_FILE="${LOG_DIR}/refresh-$(date +%Y%m%d-%H%M%S).log"

TARGET="apple-music"
SYNC_FLAGS=()
ONE_OFF_SOURCE=""

while [[ $# -gt 0 ]]; do
    case "$1" in
        --target)    TARGET="$2"; shift ;;
        --target=*)  TARGET="${1#*=}" ;;
        --no-music)  TARGET="folder" ;;
        --dry-run)   SYNC_FLAGS+=(--dry-run) ;;
        --force)     SYNC_FLAGS+=(--force) ;;
        -h|--help)   sed -n '3,16p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *)           ONE_OFF_SOURCE="$1" ;;
    esac
    shift
done

mkdir -p "${LOG_DIR}"

if ! command -v bilimusic >/dev/null 2>&1; then
    echo "bilimusic is not installed. Run: python3 -m pip install -e '${REPO_DIR}'" >&2
    exit 1
fi

# Collect the sources to process: either the single argument, or every
# non-comment line of sources.txt.
sources=()
if [[ -n "${ONE_OFF_SOURCE}" ]]; then
    sources=("${ONE_OFF_SOURCE}")
else
    if [[ ! -f "${SOURCES_FILE}" ]]; then
        echo "no ${SOURCES_FILE}; pass a URL as an argument instead" >&2
        exit 1
    fi
    while IFS= read -r line; do
        line="${line%%#*}"                       # strip trailing comments
        line="$(echo "${line}" | xargs || true)" # trim whitespace
        [[ -n "${line}" ]] && sources+=("${line}")
    done < "${SOURCES_FILE}"
fi

if [[ ${#sources[@]} -eq 0 ]]; then
    echo "nothing to do — ${SOURCES_FILE} has no sources" >&2
    exit 1
fi

echo "bili-music refresh — $(date '+%Y-%m-%d %H:%M:%S')"
echo "${#sources[@]} source(s); log: ${LOG_FILE}"
echo

failed=0
for source in "${sources[@]}"; do
    echo "=== ${source}"
    # The `[@]+...` guard keeps this working under bash 3.2 (macOS `/bin/sh`),
    # where expanding an empty array with `set -u` is treated as unbound.
    if bilimusic sync "${source}" --target "${TARGET}" \
            ${SYNC_FLAGS[@]+"${SYNC_FLAGS[@]}"} \
            2>&1 | tee -a "${LOG_FILE}"; then
        :
    else
        # `sync` exits 1 when individual videos failed but the run completed;
        # keep going through the remaining sources and report at the end.
        failed=$((failed + 1))
    fi
    echo
done

if [[ ${failed} -gt 0 ]]; then
    echo "${failed} source(s) reported failures — see ${LOG_FILE}"
    exit 1
fi

echo "done."
