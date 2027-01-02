#!/usr/bin/env python3
"""Resolve bench host settings from campaign_toolkit's host table for scripts/evo2/.

The host table (``campaign_toolkit/hosts.yaml``) is the single place naming a
bench host's SSH route, expected hostname, hardware profile and work root.
``evo2`` is the table default.
"""
from __future__ import annotations

import argparse
import os
import sys
from typing import Mapping

from campaign_toolkit import hosts


def expand_work_root(work_root: str, env: Mapping[str, str] | None = None) -> str:
    values = os.environ if env is None else env
    home = str(values.get("HOME") or "").rstrip("/")
    root = work_root.rstrip("/")
    if root == "$HOME" and home:
        return home
    if root.startswith("$HOME/") and home:
        return f"{home}/{root[len('$HOME/'):]}"
    if root == "~" and home:
        return home
    if root.startswith("~/") and home:
        return f"{home}/{root[2:]}"
    return root


def resolve_host_config(
    *,
    host_name: str | None = None,
    env: Mapping[str, str] | None = None,
) -> dict[str, str]:
    values = os.environ if env is None else env
    key = str(host_name).strip() if host_name is not None and str(host_name).strip() else None
    entry = hosts.resolve_host(key)
    return {
        "name": entry.name,
        "ssh_route": hosts.ssh_route(entry, env=dict(values)),
        "hostname": entry.hostname,
        "hardware_profile": entry.hardware_profile,
        "work_root": entry.work_root.rstrip("/"),
        "work_root_expanded": expand_work_root(entry.work_root, values),
        "default_host": hosts.default_host().name,
    }


def check_hostname_against_table(
    host_name: str | None,
    observed: str | None,
) -> str:
    key = str(host_name).strip() if host_name is not None and str(host_name).strip() else None
    entry = hosts.resolve_host(key)
    hosts.check_hostname(entry, observed)
    return entry.hostname


FIELDS = ("name", "ssh_route", "hostname", "hardware_profile", "work_root", "work_root_expanded", "default_host")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("field", nargs="?", default="all", choices=FIELDS + ("all",))
    ap.add_argument("--host", default=None, help="bench host short name from campaign_toolkit/hosts.yaml")
    ap.add_argument("--check-hostname", metavar="OBSERVED", default=None,
                    help="verify OBSERVED matches the expected hostname in the host table")
    ap.add_argument("--format", choices=("value", "lines"), default="value")
    args = ap.parse_args(argv)
    try:
        if args.check_hostname is not None:
            expected = check_hostname_against_table(args.host, args.check_hostname)
            print(f"hostname {args.check_hostname} matches {expected}")
            return 0
        config = resolve_host_config(host_name=args.host)
        if args.field != "all":
            print(config[args.field])
            return 0
        if args.format == "lines":
            for field in FIELDS:
                print(config[field])
        else:
            for field in FIELDS:
                print(f"{field}: {config[field]}")
        return 0
    except hosts.HostError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
