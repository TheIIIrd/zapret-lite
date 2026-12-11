#!/bin/sh
# Exercise installed files and Lua initialization without attaching a queue.
set -eu
root=${1:?test prefix required}
[ "$root" != / ] && [ -f "$root/opt/zapret2/config" ] || exit 2
base=$root/opt/zapret2
for strategy in "$root"/opt/zapret-lite/current/strategies/*.conf; do
    (
        set -f
        # shellcheck disable=SC1090
        . "$root/opt/zapret-lite/current/config/base.conf"
        # shellcheck disable=SC1090
        . "$strategy"
        echo "Checking ${strategy##*/}"
        test "$NFQWS2_ENABLE" = 1
        # shellcheck disable=SC2086
        set -- "--lua-init=@$base/lua/zapret-lib.lua" "--lua-init=@$base/lua/zapret-antidpi.lua" \
            "--lua-init=@$base/lua/zapret-auto.lua" $NFQWS2_OPT
        for arg in "$@"; do
            case "$arg" in
                --lua-init=@*|--blob=*:@*) test -s "${arg#*@}" ;;
            esac
        done
        "$base/nfq2/nfqws2" --dry-run --qnum=300 "$@"
        if [ "${ZL_CHECK_LUA:-}" = init ]; then
            "$base/nfq2/nfqws2" --intercept=0 "$@"
        fi
    )
done
