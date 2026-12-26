"""Reconcile explicitly managed labels. Only GitHub's label definitions API is used."""

import json
import os
import re
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener


class SyncError(Exception):
    """A message safe to display in the caller's logs."""


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise SyncError("Duplicate JSON key.")
        result[key] = value
    return result


def read_config(path, *, local=False):
    try:
        data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_keys)
    except (OSError, ValueError, RecursionError):
        raise SyncError("Cannot read configuration as UTF-8 JSON.") from None
    allowed = {"version", "labels", "exclude"} if local else {"version", "labels"}
    if not isinstance(data, dict) or data.keys() - allowed:
        raise SyncError("Expected a configuration object with only supported keys.")
    if type(data.get("version")) is not int or data["version"] != 1:
        raise SyncError("Configuration requires integer version 1.")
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


def definitions(shared, local):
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
    shared_keys = {name_key(row["name"]) for row in shared["labels"]}
    for name in local.get("exclude", []):
        key = name_key(name)
        if key not in shared_keys or key in excluded:
            raise SyncError("Exclusions must be unique shared names.")
        excluded.add(key)
    return {key: row for key, row in labels.items() if key not in excluded}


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


class NoRedirect(HTTPRedirectHandler):
    # Do not forward the caller's token or follow a move to another repository.
    def redirect_request(self, *args):
        return None


class LabelsAPI:
    def __init__(self, repository, token):
        if (
            not re.fullmatch(r"[a-zA-Z0-9-]+/[-a-zA-Z0-9_.]+", repository)
            or repository.endswith(("/.", "/.."))
        ):
            raise SyncError("Invalid calling repository.")
        if not token:
            raise SyncError("GitHub token unavailable.")
        self.url = f"https://api.github.com/repos/{repository}/labels"
        self.headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        self.client = build_opener(NoRedirect())

    def request(self, method, suffix="", payload=None):
        data = json.dumps(payload).encode() if payload is not None else None
        req = Request(self.url + suffix, data, self.headers, method=method)
        try:
            with self.client.open(req, timeout=30) as response:
                if method == "GET":
                    return json.load(response)
        except HTTPError as exc:
            permission = "issues: read" if method == "GET" else "issues: write"
            raise SyncError(f"Labels API {method} failed (HTTP {exc.code}). "
                            f"Check {permission}, rate limits and repository state.") from None
        except (URLError, OSError, ValueError):
            raise SyncError(f"Labels API {method} failed. Check connectivity and retry.") from None

    def existing(self):
        page = 1
        while True:
            rows = self.request("GET", f"?per_page=100&page={page}")
            if not isinstance(rows, list):
                raise SyncError("Expected an array of repository labels.")
            yield from rows
            if len(rows) < 100:
                return
            page += 1

    def apply(self, plan):
        for row in plan.create:
            self.request("POST", payload=row)
        for row in plan.update:
            self.request("PATCH", "/" + quote(row["name"], safe=""),
                         {"color": row["color"], "description": row["description"]})


def run(env):
    apply = env.get("LABEL_APPLY", "false")
    if apply not in ("true", "false"):
        raise SyncError("Set apply to true or false.")
    if env.get("GITHUB_API_URL") != "https://api.github.com":
        raise SyncError("This action requires GitHub.com.")
    manifest = Path(env["GITHUB_ACTION_PATH"]) / "../../config/labels.json"
    shared = read_config(manifest)
    config = env.get("LABEL_CONFIG", "")
    local = {}
    if config:
        path = local_path(Path(env["GITHUB_WORKSPACE"]), config)
        local = read_config(path, local=True)
    desired = definitions(shared, local)
    api = LabelsAPI(env["GITHUB_REPOSITORY"], env.get("LABEL_TOKEN", ""))
    plan = plan_labels(desired, api.existing())
    counts = plan.counts()
    mode = "Apply" if apply == "true" else "Dry run"
    summary = f"{mode} plan — " + ", ".join(f"{key}: {value}" for key, value in counts.items())
    print(summary, flush=True)
    if apply == "true":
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
