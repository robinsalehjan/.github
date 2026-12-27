"""Check one subject from a local Git commit or pull_request event."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys


TYPE = re.compile(r"[a-z][a-z0-9-]*")
SUBJECT = re.compile(r"([a-z][a-z0-9-]*)(?:\(([^()]+)\))?(!)?: (\S.*)")
GENERATED = re.compile(
    r"Merge pull request #[0-9]+ from \S+|"
    r"Merge (?:remote-tracking )?branch '[^']+'(?: into \S+)?|"
    r'Revert ".+"'
)


def read_subject(source):
    if source == "pr-title":
        if os.environ.get("GITHUB_EVENT_NAME") != "pull_request":
            raise ValueError("Use pr-title on a pull_request event, including edited titles.")
        try:
            data = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes())
            title = data["pull_request"]["title"]
            if not isinstance(title, str):
                raise TypeError
            return title
        except (ValueError, TypeError, KeyError, OSError, RecursionError):
            raise ValueError("Cannot read a pull request title from the event.") from None
    if source == "commit":
        try:
            message = subprocess.check_output(
                ["git", "--no-pager", "show", "--no-patch", "--no-show-signature", "--format=%B", "HEAD"],
                cwd=os.environ["GITHUB_WORKSPACE"], stderr=subprocess.DEVNULL, timeout=10,
            ).decode("utf-8")
        except (UnicodeError, OSError, KeyError, subprocess.SubprocessError):
            raise ValueError("Check out the commit to validate before using commit mode.") from None
        return message.partition("\n")[0].removesuffix("\r")
    raise ValueError("Choose pr-title or commit as the message source.")


def check(source, types, generated):
    allowed = {item.strip() for item in types.split(",")}
    if not all(TYPE.fullmatch(item) for item in allowed):
        raise ValueError("Use comma-separated lowercase types such as feat,fix,docs.")
    if generated not in ("true", "false"):
        raise ValueError("allow-generated must be true or false.")
    subject = read_subject(source)
    if not subject.isprintable() or subject != subject.strip():
        raise ValueError("Use a single printable subject line without surrounding whitespace.")
    if source == "commit" and generated == "true" and GENERATED.fullmatch(subject):
        return
    match = SUBJECT.fullmatch(subject)
    if not match or (match[2] and match[2] != match[2].strip()):
        raise ValueError("Use type: summary or type(scope)!: summary. Include a space after the colon.")
    if match[1] not in allowed:
        raise ValueError("Choose one of the configured types: " + ", ".join(sorted(allowed)))


if __name__ == "__main__":
    try:
        check(os.environ["MESSAGE_SOURCE"], os.environ["MESSAGE_TYPES"], os.environ["MESSAGE_GENERATED"])
    except ValueError as exc:
        sys.exit(str(exc))
    print("Message check passed.")
