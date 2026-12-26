"""Repository-scoped GitHub.com transport for label definitions and migrations."""

import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener


class SyncError(Exception):
    """A message safe to display in the caller's logs."""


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
        self.repository = repository
        self.url = f"https://api.github.com/repos/{repository}/labels"
        self.headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        self.client = build_opener(NoRedirect())

    def request(self, method, suffix="", payload=None, *, graphql=False):
        data = json.dumps(payload).encode() if payload is not None else None
        url = "https://api.github.com/graphql" if graphql else self.url + suffix
        req = Request(url, data, self.headers, method=method)
        try:
            with self.client.open(req, timeout=30) as response:
                if method == "GET" or graphql:
                    return json.load(response)
        except HTTPError as exc:
            permission = "issues: read" if method == "GET" else "issues: write"
            if graphql:
                permission = "issues and pull-requests permissions"
            raise SyncError(f"Labels API {method} failed (HTTP {exc.code}). "
                            f"Check {permission}, rate limits and repository state.") from None
        except (URLError, OSError, ValueError, RecursionError):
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

    def graphql(self, query, **variables):
        result = self.request("POST", payload={"query": query, "variables": variables},
                              graphql=True)
        if (not isinstance(result, dict) or result.get("errors")
                or not isinstance(result.get("data"), dict)):
            raise SyncError("Migration query failed. Check issues and pull-requests permissions.")
        data = result["data"]
        if len(data) != 1 or not isinstance(next(iter(data.values())), dict):
            raise SyncError("Missing migration result. Check label state and permissions.")
        return data

    def assignments(self, label_id, name, *, removing=False):
        """Require a complete snapshot of both connections, including closed items."""
        items = set()
        for field, states in (("issues", "OPEN,CLOSED"), ("pullRequests", "OPEN,CLOSED,MERGED")):
            query = """
                query($id: ID!, $cursor: String) {
                  node(id: $id) { ... on Label {
                    id name repository { nameWithOwner hasDiscussionsEnabled }
                    items: FIELD(first: 100, after: $cursor, states: [STATES]) {
                      totalCount nodes { id } pageInfo { hasNextPage endCursor }
                    }
                  } }
                }
            """.replace("FIELD", field).replace("STATES", states)
            cursor = total = None
            seen = set()
            while True:
                data = self.graphql(query, id=label_id, cursor=cursor)
                try:
                    node = data["node"]
                    if (node["id"] != label_id or node["name"] != name or
                            node["repository"]["nameWithOwner"].lower() != self.repository.lower()):
                        raise SyncError("Migration label changed or outside calling repository.")
                    # Label has no connection to discussions. Their assignments
                    # would disappear on deletion, even after a verified merge.
                    if removing and node["repository"].get("hasDiscussionsEnabled") is not False:
                        raise SyncError("Cannot verify Discussions assignments. "
                                        "Exclude the source or migrate it manually.")
                    page = node["items"]
                    if total is None:
                        total = page["totalCount"]
                    ids = [row["id"] for row in page["nodes"]]
                    info = page["pageInfo"]
                    more, after = info["hasNextPage"], info["endCursor"]
                except (KeyError, TypeError, AttributeError):
                    raise SyncError("Incomplete migration response.") from None
                if (type(total) is not int or page["totalCount"] != total or
                        not isinstance(page["nodes"], list) or
                        not all(isinstance(item, str) and item for item in ids) or
                        len(set(ids)) != len(ids) or not seen.isdisjoint(ids) or
                        type(more) is not bool):
                    raise SyncError("Inconsistent migration response.")
                seen.update(ids)
                if not more:
                    if len(seen) != total:
                        raise SyncError("Incomplete migration assignment list.")
                    break
                if (not ids or not isinstance(after, str) or not after
                        or cursor == after or len(seen) >= total):
                    raise SyncError("Inconsistent migration pagination.")
                cursor = after
            items.update(seen)
        return items

    def migrate(self, change):
        # Use immutable IDs throughout. A newly created label with the same name
        # must never receive a mutation intended for the previous one.
        source, target = change.source_id, change.target
        items = set(change.items)
        if change.operation == "merge":
            existing = self.assignments(change.target_id, target["name"])
            if sorted(items - existing) != change.additions:
                raise SyncError("Destination assignments changed. Preview again.")
            for item in change.additions:
                self.graphql("""
                    mutation($item: ID!, $id: ID!) {
                      addLabelsToLabelable(input: {labelableId: $item, labelIds: [$id]}) {
                        clientMutationId
                      }
                    }
                """, item=item, id=change.target_id)
            if not items <= self.assignments(change.target_id, target["name"]):
                raise SyncError("Could not verify all destination assignments. Source retained.")

        if self.assignments(source, change.name, removing=change.operation != "rename") != items:
            raise SyncError("Source assignments changed. Preview again.")
        if change.operation == "rename":
            self.graphql("""
                mutation($id: ID!, $name: String!, $color: String!, $description: String!) {
                  updateLabel(input: {id: $id, name: $name, color: $color, description: $description}) {
                    label { id name }
                  }
                }
            """, id=source, **target)
        elif change.operation == "merge" or (change.operation == "delete" and not change.items):
            self.graphql("""
                mutation($id: ID!) { deleteLabel(input: {id: $id}) { clientMutationId } }
            """, id=source)
        else:
            raise SyncError("Unsafe migration operation.")
