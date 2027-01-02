#!/usr/bin/env python3
"""Resolve bench host settings from campaign_toolkit's host table for scripts/evo2/.

The host table (``campaign_toolkit/hosts.yaml``) is the single place naming a
bench host's SSH route, expected hostname, hardware profile and work root.
``evo2`` is the table default; set ``BENCH_HOSTS_FILE`` (or pass
``--hosts-file``) in tests to exercise a custom table.
"""
from __future__ import annotations

import argparse
import os
import pathlib
import sys
from typing import Mapping

from campaign_toolkit import hosts


def _load_hosts(hosts_file: str | pathlib.Path | None = None) -> tuple[dict[str, hosts.Host], str]:
    override = hosts_file or os.environ.get("BENCH_HOSTS_FILE")
    if override:
        return hosts._load_table(pathlib.Path(override))
    return dict(hosts.HOSTS), hosts.DEFAULT_HOST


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
    hosts_file: str | pathlib.Path | None = None,
    env: Mapping[str, str] | None = None,
) -> dict[str, str]:
    values = os.environ if env is None else env
    table, default_name = _load_hosts(hosts_file)
    cli_host = str(host_name).strip() if host_name is not None and str(host_name).strip() else None
    if cli_host is None:
        entry = table[default_name]
    elif cli_host in table:
        entry = table[cli_host]
    else:
        raise hosts.HostError(
            f"unknown bench host {cli_host!r}; known hosts: {', '.join(table)} "
            f"(add an entry to campaign_toolkit/hosts.yaml)")
    return {
        "name": entry.name,
        "ssh_route": hosts.ssh_route(entry, env=dict(values)),
        "hostname": entry.hostname,
        "hardware_profile": entry.hardware_profile,
        "work_root": entry.work_root.rstrip("/"),
        "work_root_expanded": expand_work_root(entry.work_root, values),
        "default_host": default_name,
    }


def check_hostname_against_table(
    host_name: str | None,
    observed: str | None,
    *,
    hosts_file: str | pathlib.Path | None = None,
) -> str:
    table, default_name = _load_hosts(hosts_file)
    key = default_name if host_name is None or not str(host_name).strip() else str(host_name).strip()
    if key not in table:
        raise hosts.HostError(f"unknown bench host {host_name!r}; known hosts: {', '.join(table)}")
    hosts.check_hostname(table[key], observed)
    return table[key].hostname


FIELDS = ("name", "ssh_route", "hostname", "hardware_profile", "work_root", "work_root_expanded", "default_host")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("field", nargs="?", default="all", choices=FIELDS + ("all",))
    ap.add_argument("--host", default=None, help="bench host short name from campaign_toolkit/hosts.yaml")
    ap.add_argument("--hosts-file", default=None, help="optional hosts.yaml path override")
    ap.add_argument("--check-hostname", metavar="OBSERVED", default=None,
                    help="verify OBSERVED matches the expected hostname in the host table")
    ap.add_argument("--format", choices=("value", "lines"), default="value")
    args = ap.parse_args(argv)
    try:
        if args.check_hostname is not None:
            expected = check_hostname_against_table(
                args.host, args.check_hostname, hosts_file=args.hosts_file)
            print(f"hostname {args.check_hostname} matches {expected}")
            return 0
        config = resolve_host_config(host_name=args.host, hosts_file=args.hosts_file)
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
