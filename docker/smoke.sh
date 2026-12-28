#!/bin/sh
# Exercise the installed entrypoint and health check without a host port.
set -eu
name=hs-pkg-smoke-$$
docker run --name "$name" --read-only --tmpfs /tmp -d "$1"
trap 'docker rm -fv "$name" >/dev/null' EXIT
for i in 1 2 3 4 5 6 7 8 9 10; do
    if docker exec "$name" entrypoint.sh healthcheck; then
        docker exec "$name" sh -ec '
            test "$(stat -c %u:%g:%a /config/hemoscout.conf)" = 1000:1000:600
            curl -fsS http://127.0.0.1:8877/api/session | grep -Eq "\"setup\":[[:space:]]*true"
        '
        exit 0
    fi
    sleep 1
done
docker logs "$name"
exit 1
