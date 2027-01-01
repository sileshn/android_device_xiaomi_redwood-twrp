#!/system/bin/sh
#
# Brings up the TEE services in the order keystore2 needs them: it crashes when
# the Keymaster HAL isn't registered yet, and recovery then waits for it forever.
#

log() {
    echo "redwood_decrypt: $*" > /dev/kmsg
}

# wait_for <tenths of a second> <command...>
wait_for() {
    local n=$1
    shift
    while [ "$n" -gt 0 ]; do
        "$@" > /dev/null 2>&1 && return 0
        n=$((n - 1))
        sleep 0.1
    done
    return 1
}

prop_is() {
    [ "$(getprop "$1")" = "$2" ]
}

mkdir -p /tmp/misc/keystore

wait_for 100 test -e /dev/qseecom || log "no /dev/qseecom"
wait_for 30 test -e /dev/ion || log "no /dev/ion"
# RPMB, qseecomd drops to system before it opens it
wait_for 30 test -e /dev/0:0:0:49476 || log "no RPMB node"
for node in /dev/qseecom /dev/ion /dev/0:0:0:49476 /dev/ufs-bsg*; do
    [ -e "$node" ] || continue
    chown system:system "$node"
    chmod 0660 "$node"
done

wait_for 50 prop_is hwservicemanager.ready true || log "hwservicemanager isn't ready"

start qseecomd
wait_for 100 prop_is vendor.sys.listeners.registered true || log "qseecomd listeners not registered"

start keymaster-4-1-qti
start gatekeeper-1-0-qti
wait_for 50 prop_is init.svc.keymaster-4-1-qti running
# There is no lshal here to see it registered
sleep 2

start keystore2
log "qseecomd=$(getprop init.svc.qseecomd) keymaster=$(getprop init.svc.keymaster-4-1-qti)" \
    "gatekeeper=$(getprop init.svc.gatekeeper-1-0-qti) keystore2=$(getprop init.svc.keystore2)"
