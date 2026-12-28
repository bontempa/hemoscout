#!/bin/sh
set -eu
umask "${UMASK:-077}"
config=/config/hemoscout.conf
if [ "$(id -u)" = 0 ]; then
    for n in "$PUID" "$PGID"; do
        case $n in
            ''|*[!0-9]*|0*) echo 'Use positive decimal IDs for PUID and PGID' >&2; exit 1 ;;
        esac
        [ "$n" -le 2147483647 ] || exit 1
    done
    # Only change the mount point, never follow files on the volume as root.
    if [ "$#" = 0 ]; then
        chown "$PUID:$PGID" /config
        chmod 700 /config
    fi
    exec su-exec "$PUID:$PGID" "$0" "$@"
fi
if [ "$#" = 0 ]; then
    hemoscout --config "$config" init
    set -- serve
fi
exec hemoscout --config "$config" --state /config/state "$@"
