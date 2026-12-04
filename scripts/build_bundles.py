#!/usr/bin/env python3
"""Build the import-safe bundle plugins under bundles/ (gate G16).

A domain bundle such as finance-skills used to be served straight from its
domain folder (./finance). That folder also holds standalone plugins
(finance/month-end-close/.claude-plugin/plugin.json, ...). Claude Code accepts
that layout, but the Claude app's marketplace import refuses a plugin whose
folder contains any other .claude-plugin/plugin.json and skips it:

    plugin.json must be at .claude-plugin/plugin.json at the plugin root
    found nested: 'business-investment-advisor/.claude-plugin/plugin.json', ...

So each such bundle is served from bundles/<plugin-name>/ instead, a copy of
only what the bundle ships:

  - .claude-plugin/plugin.json  from the domain folder (the source of truth)
  - every path in that manifest's "skills" list
  - hooks/, agents/, commands/ and .mcp.json when the domain folder has them
  - README.md when the domain folder has one

with every nested .claude-plugin/ folder left out. Only files tracked by git
are copied, so build artifacts and local litter never reach a bundle.

Edit the domain folder, never bundles/: run this script after any change to a
bundled skill, hook, agent or command, then bump the bundle's version
(scripts/bump_plugin_versions.py updates both manifests for a bundle).

Usage:
  python3 scripts/build_bundles.py            # rebuild every bundle
  python3 scripts/build_bundles.py --check    # exit 1 if any bundle is stale
  python3 scripts/build_bundles.py --list     # show bundle -> domain folder

Exit codes: 0 in sync / rebuilt, 1 drift (with --check), 2 configuration error.
"""
from __future__ import annotations

import argparse
import filecmp
import json
import os
import shutil
import subprocess
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUNDLES_DIR = "bundles"
CONFIG = os.path.join(BUNDLES_DIR, "bundles.json")
EXTRA_DIRS = ("hooks", "agents", "commands")
EXTRA_FILES = (".mcp.json", "README.md")


def load_config():
    with open(os.path.join(REPO_ROOT, CONFIG), encoding="utf-8") as f:
        cfg = json.load(f)
    return cfg["bundles"]


def tracked_files():
    """{path: git file mode} for every file in the index."""
    out = subprocess.run(["git", "ls-files", "-s", "-z"], cwd=REPO_ROOT, capture_output=True, check=True).stdout
    modes = {}
    for entry in out.decode("utf-8").split("\0"):
        if entry:
            meta, path = entry.split("\t", 1)
            modes[path] = meta.split()[0]
    return modes


def plan(name, origin, tracked):
    """Return {bundle-relative path: repo-relative source path} for one bundle."""
    manifest_path = f"{origin}/.claude-plugin/plugin.json"
    with open(os.path.join(REPO_ROOT, manifest_path), encoding="utf-8") as f:
        manifest = json.load(f)
    if manifest.get("name") != name:
        raise SystemExit(f"error: {manifest_path} is named {manifest.get('name')!r}, bundles.json says {name!r}")
    skills = manifest.get("skills", [])
    skills = [skills] if isinstance(skills, str) else skills
    roots = []
    for entry in skills:
        rel = os.path.normpath(entry).replace(os.sep, "/")
        if rel == "." or rel.startswith(".."):
            raise SystemExit(f"error: {manifest_path}: skills entry {entry!r} cannot be bundled")
        roots.append(rel)
    roots += [d for d in EXTRA_DIRS if os.path.isdir(os.path.join(REPO_ROOT, origin, d))]

    files = {".claude-plugin/plugin.json": manifest_path}
    prefix = origin + "/"
    for path in tracked:
        if not path.startswith(prefix):  # tracked is {path: mode}
            continue
        rel = path[len(prefix):]
        if rel in EXTRA_FILES or any(rel.startswith(r + "/") for r in roots):
            if "/.claude-plugin/" in "/" + rel:
                continue  # a nested plugin manifest is exactly what the import refuses
            files[rel] = path
    for rel, src in files.items():
        if tracked.get(src) == "120000":
            raise SystemExit(f"error: {src} is a symlink; a bundle copy would not match it on every OS")
    return files


def diff(name, files):
    """Paths that differ between the planned bundle and bundles/<name>/ on disk."""
    base = os.path.join(REPO_ROOT, BUNDLES_DIR, name)
    problems = []
    present = set()
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = [d for d in dirnames if d != "__pycache__"]
        for fn in filenames:
            present.add(os.path.relpath(os.path.join(dirpath, fn), base).replace(os.sep, "/"))
    for rel, src in sorted(files.items()):
        dst = os.path.join(base, rel)
        if rel not in present:
            problems.append(f"missing  {BUNDLES_DIR}/{name}/{rel}")
        elif not filecmp.cmp(os.path.join(REPO_ROOT, src), dst, shallow=False):
            problems.append(f"stale    {BUNDLES_DIR}/{name}/{rel}  (source {src})")
    for rel in sorted(present - set(files)):
        problems.append(f"extra    {BUNDLES_DIR}/{name}/{rel}")
    return problems


def build(name, files):
    base = os.path.join(REPO_ROOT, BUNDLES_DIR, name)
    if os.path.isdir(base):
        shutil.rmtree(base)
    for rel, src in files.items():
        dst = os.path.join(base, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copyfile(os.path.join(REPO_ROOT, src), dst)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="report drift instead of rebuilding")
    ap.add_argument("--list", action="store_true", help="list bundles and their domain folders")
    args = ap.parse_args()

    bundles = load_config()
    if args.list:
        for name, origin in sorted(bundles.items()):
            print(f"{name:30} <- {origin}/")
        return 0

    tracked = tracked_files()
    known = set(bundles) | {"bundles.json", "README.md"}
    strays = sorted(d for d in os.listdir(os.path.join(REPO_ROOT, BUNDLES_DIR)) if d not in known)
    problems = [f"extra    {BUNDLES_DIR}/{d} (not in {CONFIG})" for d in strays]
    for name, origin in sorted(bundles.items()):
        files = plan(name, origin, tracked)
        if args.check:
            problems += diff(name, files)
        else:
            build(name, files)
            print(f"built {BUNDLES_DIR}/{name}/ from {origin}/ ({len(files)} files)")

    if args.check:
        for p in problems:
            print(p)
        if problems:
            print(f"\nG16: {len(problems)} bundle file(s) out of date. Run: python3 scripts/build_bundles.py")
            return 1
        print(f"G16: {len(bundles)} bundle(s) match their domain folders")
    return 0


if __name__ == "__main__":
    sys.exit(main())
