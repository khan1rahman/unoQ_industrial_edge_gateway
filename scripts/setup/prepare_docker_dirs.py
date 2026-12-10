"""Prepare persistent host bind-mount directories for UNO Q Docker Compose."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import os
from pathlib import Path
import sys


@dataclass(frozen=True)
class PersistentDirSpec:
    """Definition of a persistent host directory and its container UID/GID."""

    relative_path: str
    container_mount: str
    service: str
    uid: int
    gid: int
    owner_note: str


PERSISTENT_DIRS: tuple[PersistentDirSpec, ...] = (
    PersistentDirSpec(
        relative_path="unoQ_docker/mosquitto/data",
        container_mount="/mosquitto/data",
        service="mosquitto",
        uid=1883,
        gid=1883,
        owner_note="eclipse-mosquitto:2.0.22 (mosquitto:mosquitto)",
    ),
    PersistentDirSpec(
        relative_path="unoQ_docker/mosquitto/log",
        container_mount="/mosquitto/log",
        service="mosquitto",
        uid=1883,
        gid=1883,
        owner_note="eclipse-mosquitto:2.0.22 (mosquitto:mosquitto)",
    ),
    PersistentDirSpec(
        relative_path="unoQ_docker/mosquitto/unoq_mosquitto_certs",
        container_mount="/mosquitto/unoq_mosquitto_certs",
        service="mosquitto",
        uid=1883,
        gid=1883,
        owner_note="eclipse-mosquitto:2.0.22 (mosquitto:mosquitto, TLS certs)",
    ),
    PersistentDirSpec(
        relative_path="unoQ_docker/mosquitto/dynsec",
        container_mount="/mosquitto/dynsec",
        service="mosquitto",
        uid=1883,
        gid=1883,
        owner_note="eclipse-mosquitto:2.0.22 (mosquitto:mosquitto, Dynamic Security)",
    ),
    PersistentDirSpec(
        relative_path="unoQ_docker/influxdb/data",
        container_mount="/var/lib/influxdb2",
        service="influxdb",
        uid=1000,
        gid=1000,
        owner_note="influxdb:2.7.12-alpine (influxdb:influxdb)",
    ),
    PersistentDirSpec(
        relative_path="unoQ_docker/influxdb/config",
        container_mount="/etc/influxdb2",
        service="influxdb",
        uid=1000,
        gid=1000,
        owner_note="influxdb:2.7.12-alpine (influxdb:influxdb)",
    ),
    PersistentDirSpec(
        relative_path="unoQ_docker/node_red/data",
        container_mount="/data",
        service="node_red",
        uid=1000,
        gid=1000,
        owner_note="nodered/node-red:4.0.9 (node-red:node-red, non-root runtime)",
    ),
    PersistentDirSpec(
        relative_path="unoQ_docker/dozzle/data",
        container_mount="/data",
        service="dozzle",
        uid=0,
        gid=0,
        owner_note="amir20/dozzle:v8.14.12 (default root user)",
    ),
    PersistentDirSpec(
        relative_path="unoQ_gateway/data",
        container_mount="/var/lib/unoq_gateway",
        service="gateway",
        uid=10001,
        gid=10001,
        owner_note="unoQ_docker/gateway/Dockerfile (gateway:gateway, non-root runtime)",
    ),
)


def prepare_directories(repo_root: Path, apply_chown: bool = False) -> int:
    """Create persistent bind-mount directories and optionally apply POSIX ownership."""
    is_posix = os.name == "posix"
    can_chown = is_posix and hasattr(os, "geteuid") and os.geteuid() == 0

    if apply_chown and not is_posix:
        print("Note: --apply-chown is ignored on non-POSIX hosts (Windows).", file=sys.stderr)
    elif apply_chown and not can_chown:
        print("Error: --apply-chown requires root privileges (run with sudo).", file=sys.stderr)
        return 1

    print(f"Repository root: {repo_root}")
    print("Prepared persistent bind-mount directories:")
    for spec in PERSISTENT_DIRS:
        target = repo_root / spec.relative_path
        target.mkdir(parents=True, exist_ok=True)
        if apply_chown and can_chown:
            os.chown(target, spec.uid, spec.gid)
            for root, dirs, files in os.walk(target):
                for name in dirs:
                    os.chown(Path(root) / name, spec.uid, spec.gid)
                for name in files:
                    os.chown(Path(root) / name, spec.uid, spec.gid)
        print(
            f"  - [{spec.service}] {target} -> {spec.container_mount} "
            f"(Linux UID:GID {spec.uid}:{spec.gid}, {spec.owner_note})"
        )

    if is_posix and not apply_chown:
        print("\nLinux ownership commands (run with sudo before `docker compose up -d` if needed):")
        for spec in PERSISTENT_DIRS:
            target = repo_root / spec.relative_path
            print(f"  sudo chown -R {spec.uid}:{spec.gid} {target}")

    return 0


def parse_args() -> argparse.Namespace:
    """Parse CLI arguments."""
    parser = argparse.ArgumentParser(
        description="Create persistent host directories for the UNO Q Docker Compose stack."
    )
    parser.add_argument(
        "--apply-chown",
        action="store_true",
        help="On Linux as root, apply verified container UID:GID ownership to each directory.",
    )
    return parser.parse_args()


def main() -> int:
    """Script entry point."""
    args = parse_args()
    repo_root = Path(__file__).resolve().parents[2]
    return prepare_directories(repo_root=repo_root, apply_chown=args.apply_chown)


if __name__ == "__main__":
    raise SystemExit(main())
