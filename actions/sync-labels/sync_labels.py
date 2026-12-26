"""Reconcile managed labels with optional, reviewed migrations."""

import hashlib
import json
import os
import re
import sys
import unicodedata
from dataclasses import asdict, dataclass
from pathlib import Path

# Isolated mode omits the script directory. Import only from the pinned action.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from labels_api import LabelsAPI, SyncError


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise SyncError("Duplicate JSON key.")
        result[key] = value
    return result


def read_versioned(path, allowed):
    try:
        data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_keys)
    except (OSError, ValueError, RecursionError):
        raise SyncError("Cannot read configuration as UTF-8 JSON.") from None
    if not isinstance(data, dict) or data.keys() - allowed:
        raise SyncError("Expected a configuration object with only supported keys.")
    if type(data.get("version")) is not int or data["version"] != 1:
        raise SyncError("Configuration requires integer version 1.")
    return data


def read_config(path, *, local=False):
    allowed = {"version", "labels", "exclude"} if local else {"version", "labels"}
    data = read_versioned(path, allowed)
    if not local and not data.get("labels"):
        raise SyncError("The shared manifest needs at least one label.")
    if not all(isinstance(data.get(key, []), list) for key in ("labels", "exclude")):
        raise SyncError("Labels and exclusions must be arrays.")
    return data


def local_path(workspace, path):
    root = workspace.resolve()
    try:
        candidate = (root / path).resolve(strict=True)
        if (
            Path(path).is_absolute()
            or not candidate.is_relative_to(root)
            or not candidate.is_file()
        ):
            raise SyncError("Expected a relative configuration file inside the workspace.")
    except (OSError, RuntimeError, ValueError):
        raise SyncError("Cannot resolve the local configuration file.") from None
    return candidate


def name_key(name):
    if (
        not isinstance(name, str)
        or not 1 <= len(name) <= 50
        or not name.isprintable()
        or name.strip() != name
        or name in (".", "..")
    ):
        raise SyncError("Invalid label name.")
    return unicodedata.normalize("NFC", name).casefold()


def definitions(shared, local, retired=()):
    """Reserve shared names even when excluded. Local additions cannot override them."""
    labels = {}
    for source, data in (("shared", shared), ("local", local)):
        for index, row in enumerate(data.get("labels", []), 1):
            where = f"{source} label {index}"
            if not isinstance(row, dict) or row.keys() != {"name", "color", "description"}:
                raise SyncError(f"Expected name, color and description in {where}.")
            key = name_key(row["name"])
            if key in labels:
                raise SyncError(f"Duplicate or conflicting name in {where}.")
            color, desc = row["color"], row["description"]
            if not isinstance(color, str) or not re.fullmatch("[a-fA-F0-9]{6}", color):
                raise SyncError(f"Expected six hexadecimal digits in {where}.")
            if (
                not isinstance(desc, str)
                or not desc.isprintable()
                or len(desc) > 100
                or desc.strip() != desc
            ):
                raise SyncError(f"Invalid description in {where}.")
            labels[key] = dict(row, color=color.lower())

    excluded = set()
    allowed = {name_key(row["name"]) for row in shared["labels"]} | (set(retired) - labels.keys())
    for name in local.get("exclude", []):
        key = name_key(name)
        if key not in allowed or key in excluded:
            raise SyncError("Exclusions must be unique shared or retired names without local definitions.")
        excluded.add(key)
    return {key: row for key, row in labels.items() if key not in excluded}


def migration_rules(path, current):
    rules = read_versioned(path, {"version", "migrations"}).get("migrations")
    if not isinstance(rules, list):
        raise SyncError("Expected a migrations array.")
    retired = {}
    for index, rule in enumerate(rules, 1):
        if not isinstance(rule, dict):
            raise SyncError("Invalid migration rule.")
        if rule.keys() == {"operation", "from", "to"} and rule["operation"] == "rename":
            source, target = rule["from"], rule["to"]
            if current.get(name_key(target), {}).get("name") != target:
                raise SyncError("Migration destination must match a current shared label.")
        elif rule.keys() == {"operation", "name"} and rule["operation"] == "delete":
            source, target = rule["name"], None
        else:
            raise SyncError("Expected an explicit rename or delete rule.")
        key = name_key(source)
        if key in current or key in retired:
            raise SyncError("Migration source must be unique and retired.")
        retired[key] = (index, source, target)
    return retired


@dataclass
class Plan:
    create: list
    update: list
    unchanged: int
    unmanaged: int

    def counts(self):
        return dict(create=len(self.create), update=len(self.update),
                    unchanged=self.unchanged, unmanaged=self.unmanaged)


def plan_labels(desired, existing):
    # Finish reading every page before the first write. Unmanaged labels are
    # never subjected to the stricter validation rules for managed definitions.
    found = set()
    plan = Plan([], [], 0, 0)
    for row in existing:
        if not isinstance(row, dict) or not isinstance(row.get("name"), str):
            raise SyncError("Unexpected repository label response.")
        key = unicodedata.normalize("NFC", row["name"]).casefold()
        if key not in desired:
            plan.unmanaged += 1
            continue
        target = desired[key]
        if key in found or target["name"] != row["name"]:
            raise SyncError("Ambiguous existing label or case mismatch. Exclude it or align names.")
        found.add(key)
        color, desc = row.get("color"), row.get("description")
        if not isinstance(color, str) or "description" not in row:
            raise SyncError("Incomplete managed label response.")
        if target["color"] == color.lower() and target["description"] == (desc or ""):
            plan.unchanged += 1
        else:
            plan.update.append(target)
    plan.create = [row for key, row in desired.items() if key not in found]
    return plan


@dataclass
class Migration:
    rule: int
    operation: str
    name: str
    source_id: str
    items: list
    target: dict | None
    target_id: str | None
    additions: list


def node_id(row):
    value = row.get("node_id")
    if not isinstance(value, str) or not value:
        raise SyncError("Missing label ID for migration.")
    return value


def plan_migrations(api, rules, desired, local, existing, plan):
    excluded = {name_key(name) for name in local.get("exclude", [])}
    sources, destinations = {}, {}
    for row in existing:
        key = unicodedata.normalize("NFC", row["name"]).casefold()
        if key in desired:
            destinations[row["name"]] = row
        elif key in rules and key not in excluded:
            if key in sources:
                raise SyncError("Ambiguous migration source.")
            sources[key] = row

    changes, assigned = [], {}
    for key, (index, name, to) in rules.items():
        if key not in sources or (to and name_key(to) in excluded):
            continue
        row = sources[key]
        if row["name"] != name:
            raise SyncError("Migration source spelling mismatch. Exclude it or align names.")
        source_id = node_id(row)
        removes_source = to is None or to in destinations
        items = sorted(api.assignments(source_id, name, removing=removes_source))
        target = target_id = None
        additions = []
        if to is None:
            if items:
                raise SyncError(f"Rule {index} cannot delete a label with {len(items)} "
                                "assignments. Use a rename or exclude it.")
            operation = "delete"
        else:
            target = desired[name_key(to)]
            if to in destinations:
                operation = "merge"
                target_id = node_id(destinations[to])
                if target_id == source_id:
                    raise SyncError("Migration source and destination must differ.")
                if to not in assigned:
                    assigned[to] = api.assignments(target_id, to)
                additions = sorted(set(items) - assigned[to])
                assigned[to].update(additions)
            else:
                operation = "rename"
                plan.create.remove(target)
                # Later rules can consolidate into the same, now renamed ID.
                destinations[to] = row
                assigned[to] = set(items)
        plan.unmanaged -= 1
        changes.append(Migration(index, operation, name, source_id, items, target, target_id, additions))
    return changes


def migration_fingerprint(repository, shared, local, existing, plan, changes):
    # Bind approval to the affected labels, including changes in their metadata.
    affected = {name for c in changes for name in (c.name, c.target and c.target["name"])}
    before = {row["name"]: [row.get("color"), row.get("description")]
              for row in existing if row["name"] in affected}
    snapshot = [repository, shared, local, before, asdict(plan), [asdict(c) for c in changes]]
    return hashlib.sha256(json.dumps(snapshot, sort_keys=True).encode()).hexdigest()


def run(env):
    apply = env.get("LABEL_APPLY", "false")
    if apply not in ("true", "false"):
        raise SyncError("Set apply to true or false.")
    if env.get("GITHUB_API_URL") != "https://api.github.com":
        raise SyncError("This action requires GitHub.com.")
    migrations = env.get("LABEL_MIGRATIONS", "off")
    if migrations != "off":
        if apply == "true" and not re.fullmatch("apply-[0-9a-f]{64}", migrations):
            raise SyncError("Apply requires the migration fingerprint from a preview.")
        if apply == "false" and migrations != "preview":
            raise SyncError("Set migrations to off or preview for a dry run.")
    directory = Path(env["GITHUB_ACTION_PATH"]) / "../../config"
    shared = read_config(directory / "labels.json")
    config = env.get("LABEL_CONFIG", "")
    local = {}
    if config:
        path = local_path(Path(env["GITHUB_WORKSPACE"]), config)
        local = read_config(path, local=True)
    current = definitions(shared, {})
    rules = migration_rules(directory / "label-migrations.json", current)
    desired = definitions(shared, local, rules)
    api = LabelsAPI(env["GITHUB_REPOSITORY"], env.get("LABEL_TOKEN", ""))
    existing = list(api.existing())
    plan = plan_labels(desired, existing)
    changes = []
    if migrations != "off":
        changes = plan_migrations(api, rules, desired, local, existing, plan)
    counts = plan.counts()
    mode = "Apply" if apply == "true" else "Dry run"
    summary = f"{mode} plan — " + ", ".join(f"{key}: {value}" for key, value in counts.items())
    if migrations != "off":
        fingerprint = migration_fingerprint(api.repository, shared, local, existing, plan, changes)
        if apply == "true" and migrations != "apply-" + fingerprint:
            raise SyncError("Migration plan differs from approval. Preview again.")
        for operation in ("rename", "merge", "delete"):
            counts[operation] = sum(c.operation == operation for c in changes)
        counts["fingerprint"] = fingerprint
        summary += f"\n\nPlanned migrations — {len(changes)}"
        for change in changes:
            summary += (f"\n- Rule {change.rule} — {change.operation}, "
                        f"{len(change.items)} source assignments")
            if change.operation == "merge":
                summary += f", {len(change.additions)} to add"
        summary += f"\n\nMigration fingerprint — `{fingerprint}`"
    print(summary, flush=True)
    if apply == "true":
        for change in changes:
            api.migrate(change)
        api.apply(plan)
    with open(env["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        for key, value in counts.items():
            print(f"{key}={value}", file=output)
    with open(env["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as output:
        print(f"### Label synchronization\n\n{summary}", file=output)


if __name__ == "__main__":
    try:
        run(os.environ)
    except SyncError as error:
        sys.exit(f"Label sync failed. {error}")
