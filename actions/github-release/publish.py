"""Validate a remote tag twice. Publication is a single create-only operation."""

import base64
import http.client
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from release_tools import SHA, declared_version, flag, relative, version


class GitHub:
    def __init__(self, repository, token):
        if not token or not re.fullmatch(r"[\w.-]+/[\w.-]+", repository):
            raise ValueError("Missing scoped token or repository.")
        self.root = "/repos/" + repository
        self.token = token

    def __call__(self, path, payload=None):
        headers = {"Authorization": "Bearer " + self.token, "Accept": "application/vnd.github+json",
                   "User-Agent": "release-validator", "X-GitHub-Api-Version": "2022-11-28"}
        conn = http.client.HTTPSConnection("api.github.com", timeout=30)
        try:
            body = None
            if payload is not None:
                if path != "/releases":
                    raise ValueError("Unexpected write.")
                headers["Content-Type"] = "application/json"
                body = json.dumps(payload).encode()
            conn.request("GET" if body is None else "POST", self.root + path, body, headers)
            response = conn.getresponse()
            if response.status != (200 if body is None else 201):
                raise ValueError("GitHub request refused.")
            return json.load(response)
        finally:
            conn.close()


def verify_ref(api, tag, expected):
    ref = api("/git/ref/tags/" + quote(tag, safe=""))
    if ref["ref"] != "refs/tags/" + tag:
        raise ValueError("Wrong tag.")
    obj = ref["object"]
    if obj["type"] == "tag":
        if not SHA.fullmatch(obj["sha"]):
            raise ValueError("Invalid annotated tag.")
        obj = api("/git/tags/" + obj["sha"])["object"]
    if obj["type"] != "commit" or obj["sha"] != expected:
        raise ValueError("Tag and requested commit disagree.")


def read_file(api, path, commit):
    item = api("/contents/" + relative(path) + "?ref=" + commit)
    if (item["type"] != "file" or item["encoding"] != "base64" or item["path"] != path
            or item["size"] > 1_000_000 or item.get("target")):
        raise ValueError("Invalid release input.")
    return base64.b64decode("".join(item["content"].split()), validate=True).decode("utf-8")


def existing(api, tag):
    # The public tag endpoint alone can miss drafts. Stop on incomplete scans.
    matches = []
    for page in range(1, 101):
        batch = api(f"/releases?per_page=100&page={page}")
        if not isinstance(batch, list):
            raise ValueError("Invalid release list.")
        matches.extend(item for item in batch if item["tag_name"] == tag)
        if len(matches) > 1:
            raise ValueError("Ambiguous releases.")
        if len(batch) < 100:
            return matches[0] if matches else None
    raise ValueError("Incomplete release inventory.")


def release(api, inputs):
    tag, commit = inputs["RELEASE_TAG"], inputs["EXPECTED_SHA"]
    draft, pre, write = (flag(inputs[key]) for key in ("DRAFT", "PRERELEASE", "PUBLISH"))
    _, tagged_pre = version(tag, inputs["TAG_PREFIX"])
    if pre != tagged_pre or not SHA.fullmatch(commit):
        raise ValueError("Version or prerelease mismatch.")
    verify_ref(api, tag, commit)
    package = inputs.get("PACKAGE_FILE")
    if package:
        version(tag, inputs["TAG_PREFIX"], declared_version(read_file(api, package, commit)))
    notes = inputs.get("NOTES_FILE")
    if notes and not notes.lower().endswith(".md"):
        raise ValueError("Expected Markdown release notes.")
    body = read_file(api, notes, commit) if notes else ""
    if len(body) > 125000:
        raise ValueError("Release notes exceed the supported size.")
    payload = {"tag_name": tag, "target_commitish": commit, "name": tag, "body": body,
               "draft": draft, "prerelease": pre, "generate_release_notes": False}
    prior = existing(api, tag)
    if prior:
        # GitHub can retain a branch name for a pre-existing tag. The peeled
        # tag above is authoritative. Refuse conflicting explicit revisions.
        target = prior["target_commitish"]
        if ((SHA.fullmatch(target) and target != commit)
                or any(prior.get(key) != payload[key] for key in ("draft", "prerelease", "name"))
                or (prior["body"] or "") != body):
            raise ValueError("Existing release differs. Inspect it manually.")
        return "Existing release matches. No changes."
    if not write:
        return "Dry run completed. No release created."
    # Reconfirm immediately before POST. Never edit or delete a release or asset.
    verify_ref(api, tag, commit)
    result = api("/releases", payload)
    if result["tag_name"] != tag or result["draft"] != draft or result["prerelease"] != pre:
        raise ValueError("Unexpected release response.")
    verify_ref(api, tag, commit)
    return "Release created."


def main():
    if (os.environ["GITHUB_EVENT_NAME"] != "workflow_dispatch"
            or os.environ["GITHUB_REF"] != "refs/heads/" + os.environ["DEFAULT_BRANCH"]):
        raise ValueError("Use a manual dispatch on the default branch.")
    api = GitHub(os.environ["GITHUB_REPOSITORY"], os.environ.pop("RELEASE_TOKEN", ""))
    print(release(api, os.environ))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, AttributeError, TypeError, http.client.HTTPException):
        sys.exit("Check the tag, revision, inputs, release inventory and permissions before retrying.")
