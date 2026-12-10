#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# start-local-runtime generates one per-run API token and passes it to API, worker, and Vite.
# It runs in a new session (setsid, via the system perl), so the services are not tied to
# this Terminal window: closing the window (red button or Terminate) leaves the site running.
/usr/bin/perl -MPOSIX -e 'POSIX::setsid(); exec { $ARGV[0] } @ARGV or die "exec $ARGV[0]: $!\n"' \
  "$SCRIPT_DIR/scripts/start-local-runtime.sh" </dev/null

printf '\nThe site keeps running after this window closes; stop it with stop-pickleball.command.'
printf '\nPress Enter to close this window...'
read -r _
