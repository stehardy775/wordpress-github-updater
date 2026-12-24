#!/usr/bin/env bash
# Wait until a deployed proxy is running a particular build.
#
# Azure reports a deploy as finished while the old version is still answering,
# so a healthy reply isn't enough: /healthz must also name the build we shipped.
#
# Usage: wait_for_deploy.sh <app url> <expected build id>
set -euo pipefail

url="${1:?app url required}"
expected="${2:?expected build id required}"
url="${url%/}/healthz"
attempts="${ATTEMPTS:-20}"
interval="${INTERVAL:-15}"

for ((i = 1; i <= attempts; i++)); do
  if reply=$(curl -fsS --max-time 10 "$url"); then
    if [[ "$reply" == *"\"build\":\"$expected\""* ]]; then
      echo "Healthy and running build $expected: $url"
      exit 0
    fi
    last="still answering from another build: $reply"
  else
    last="no healthy reply"
  fi
  echo "Attempt $i of $attempts: $last"
  if ((i < attempts)); then sleep "$interval"; fi
done

echo "::error::$url is not running build $expected after the deploy ($last)"
exit 1
