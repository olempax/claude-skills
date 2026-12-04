# bundles/ — generated, do not edit

Each folder here is a domain bundle plugin (finance-skills, marketing-skills, ...)
as the marketplace serves it. It is built by `scripts/build_bundles.py` from the
domain folder named in `bundles.json`, which stays the source of truth.

Why a copy: a domain folder also holds standalone plugins with their own
`.claude-plugin/plugin.json`. The Claude app's marketplace import skips any
plugin whose folder contains another plugin.json, so the bundle is served from
a folder that holds only what it ships, with nested `.claude-plugin/` folders
left out.

After changing a bundled skill, hook, agent or command in its domain folder:

    python3 scripts/build_bundles.py
    python3 scripts/bump_plugin_versions.py --to <version> --plugin <bundle-name>

CI runs `python3 scripts/build_bundles.py --check` (gate G16) and fails when a
bundle is out of date.
