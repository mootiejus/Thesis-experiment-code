#!/bin/sh
set -eu

# Kubo runs this on first repository initialization. Keep content routing
# enabled; this benchmark should still discover providers through the private
# swarm rather than through a manual shortcut.
#
# Retry helper: on Docker Desktop / WSL2 bind mounts, the repo flock that
# was just released by the kubo entrypoint's previous `ipfs config` (or the
# `install` writing swarm.key) can take a moment to be visible to the next
# `ipfs config` invocation, producing a "lock /data/ipfs/repo.lock: someone
# else has the lock" error. Retrying with a short backoff masks that
# transient contention without changing semantics: each `ipfs config` is
# idempotent on its own input.
ipfs_config_retry() {
    n=0
    while [ "$n" -lt 30 ]; do
        if ipfs config "$@" 2>/dev/null; then
            return 0
        fi
        sleep 0.5
        n=$((n + 1))
    done
    # Last attempt without redirect so the user sees the actual error.
    ipfs config "$@"
}

# Clear Bootstrap explicitly. `ipfs bootstrap rm --all` does not strip the
# "auto" placeholder that kubo >=0.40 ships in the default config, and with
# AutoConf disabled the daemon refuses to start while "auto" is present.
ipfs_config_retry --json Bootstrap "[]"
ipfs_config_retry Datastore.GCPeriod "0s"
ipfs_config_retry --json Addresses.Gateway "[]"
ipfs_config_retry Addresses.API "/ip4/0.0.0.0/tcp/5001"
# Kubo >=0.40 adds AutoConf, which refuses to use the default mainnet URL when
# a private swarm key is present. Disable it so the daemon does not try to
# fetch a public configuration service on this private network.
ipfs_config_retry --json AutoConf.Enabled false
# The IPFS_PROFILE=server profile populates Swarm.AddrFilters with every
# RFC1918 private range (10/8, 172.16/12, 192.168/16, ...). Our two kubo
# containers communicate over a Docker bridge inside 172.18.0.0/16, which the
# default server-profile filters block ("gater disallows connection to peer").
# For a containerised private swarm we must clear the filter list so the two
# nodes can dial each other.
ipfs_config_retry --json Swarm.AddrFilters "[]"

echo "[ipfs-init] private-swarm defaults applied"

# Defensive sleep before the kubo entrypoint exec's `ipfs daemon`. The last
# `ipfs config` subprocess above takes the repo flock briefly to write
# /data/ipfs/config and releases it on exit. On real ext4 the kernel makes
# that release atomic with process death, but in practice we have observed
# `ipfs daemon` racing the release and exiting with
#   Error: lock /data/ipfs/repo.lock: someone else has the lock
# on the very first daemon start of a fresh repo. The retry loop in
# ipfs_config_retry handles intra-init.sh contention; this sleep covers the
# init.sh-to-`ipfs daemon` boundary, which the kubo entrypoint reaches
# immediately after this script returns. 1 s is enough in observation;
# raise if the failure recurs.
sleep 2
