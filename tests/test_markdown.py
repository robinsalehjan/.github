"""Local fixtures for Markdown formatting, traversal and network policy."""

import importlib.util
import io
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "actions/check-markdown/check.py"
SPEC = importlib.util.spec_from_file_location("docs", SCRIPT)
docs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(docs)


class MarkdownTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        (self.root / "guide").mkdir()
        self.files = []
        # The entire suite must work without any outbound connection.
        connect = patch.object(docs.socket, "create_connection", side_effect=AssertionError)
        self.connect = connect.start()
        self.addCleanup(connect.stop)
        lookup = patch.object(docs.socket, "getaddrinfo", side_effect=AssertionError)
        self.lookup = lookup.start()
        self.addCleanup(lookup.stop)

    def add(self, name, text):
        (self.root / name).write_text(text, encoding="utf-8")
        self.files.append(name)

    def problems(self, hosts=(), ignore=()):
        return docs.check(self.root, self.files, ignore, hosts)[1]

    def test_inline_reference_image_table_and_duplicate_slugs(self):
        self.add("guide/README.md", "# Read *this*!\n\n## More\n## More\n\n[home](/README.md#home)")
        self.add("guide/file name.md", "Café\n====\n\n![image](../image.png)")
        self.add("image.png", "")
        self.add("README.md", """# Home

[Start](guide/#read-this) and [again](guide/README.md#more-1)
[Jump][id]

[id]: guide/file%20name.md#caf%C3%A9

| Name |
| --- |
| [table](#home) |

~~~md
[example](not-a-link.md)
~~~

<code>inline</code> and """ + chr(96) + "[sample](missing.md)" + chr(96))
        self.assertEqual(self.problems(), [])

    def test_missing_file_anchor_and_ignored_document(self):
        self.add("guide/generated.md", "###\n\n[broken](not-here.md)")
        self.add("README.md", "# One\n\n[wrong](#two)\n\n[missing](absent.md)\n\n[ok](guide/generated.md)")
        errors = self.problems(ignore=["guide/*"])
        self.assertEqual([(name, line) for name, line, _ in errors], [("README.md", 3), ("README.md", 5)])
        self.assertIn("anchor", errors[0][2])
        self.assertIn("target", errors[1][2])

    def test_lint_and_fences(self):
        self.add("lint.md", "# First\n\n###\n\n~~~\nend~~~\n")
        self.assertEqual(len(self.problems()), 3)

    def test_traversal_and_symlink_escape(self):
        (self.root / "outside").symlink_to(self.root.parent)
        self.add("README.md", "[a](%2e%2e/)\n\n[b](outside/)")
        self.assertEqual(len(self.problems()), 2)

    def test_explicit_host_policy(self):
        self.add("README.md", "[one](https://example.org/page)\n\n[two](http://unknown.invalid/)")
        self.assertEqual(self.problems(hosts=docs.allowed_hosts("false", "example.org")), [])
        self.assertEqual(self.problems(hosts={"different.invalid"}), [])
        self.assertEqual(docs.allowed_hosts("true", "EXAMPLE.org"), {"example.org"})
        for hosts in ("", "*.example.org", "127.0.0.1", "example.org:443", "example.org/path"):
            with self.assertRaises(ValueError):
                docs.allowed_hosts("true", hosts)

    def test_queries_and_credentials_are_never_sent(self):
        self.add("README.md", "[a](https://example.org/path?key=sensitive)\n\n"
                 "[b](https://name:sensitive@example.org/)")
        self.assertEqual(self.problems(hosts={"example.org"}), [])

    def test_redirects_must_pass_policy_at_every_hop(self):
        self.add("README.md", "[a](https://example.org/page#intro)")
        with patch.object(docs, "head", side_effect=[(302, "/next"), (200, None)]) as request:
            self.assertEqual(self.problems(hosts={"example.org"}), [])
            self.assertEqual(request.call_args.args, ("example.org", "/next"))
        for location in ("//private.invalid/secret", "http://example.org", "/?token=sensitive",
                         "https://example.org:1234", "https://other@example.org"):
            with patch.object(docs, "head", return_value=(301, location)) as request:
                self.assertEqual(len(self.problems(hosts={"example.org"})), 1)
                request.assert_called_once()
        with patch.object(docs, "head", return_value=(301, "/loop")) as request:
            self.assertEqual(len(self.problems(hosts={"example.org"})), 1)
            self.assertEqual(request.call_count, 4)

    def test_private_or_mixed_dns_answers_fail_before_connecting(self):
        self.add("README.md", "[a](https://example.org/)")
        self.lookup.side_effect = None
        for ip in ("127.0.0.1", "10.0.0.1", "169.254.169.254", "224.0.0.1"):
            self.lookup.return_value = [(None, None, None, None, (addr, 443)) for addr in ("1.1.1.1", ip)]
            self.assertEqual(len(self.problems(hosts={"example.org"})), 1)
            self.connect.assert_not_called()

    def test_connect_to_validated_address_with_hostname_for_tls(self):
        self.lookup.side_effect = None
        self.lookup.return_value = [(None, None, None, None, ("1.1.1.1", 443))]
        self.connect.side_effect = None
        self.add("README.md", "[a](https://example.org/guide#title)")
        with patch.object(docs.ssl, "create_default_context") as context:
            tls = context.return_value
            stream = tls.wrap_socket.return_value.__enter__.return_value
            stream.makefile.return_value = io.BytesIO(b"HTTP/1.1 200 OK\r\nConnection: close\r\n\r\n")
            self.assertEqual(self.problems(hosts={"example.org"}), [])
            self.lookup.assert_called_once()
            self.connect.assert_called_once_with(("1.1.1.1", 443), timeout=5)
            raw = self.connect.return_value.__enter__.return_value
            tls.wrap_socket.assert_called_once_with(raw, server_hostname="example.org")
            request = stream.sendall.call_args.args[0]
            self.assertTrue(request.startswith(b"HEAD /guide HTTP/1.1"))
            self.assertIn(b"Host: example.org", request)
            self.assertNotIn(b"title", request)

    def test_unreachable_site_and_missing_file_are_redacted(self):
        self.add("README.md", "[a](https://example.org/sensitive)\n\n"
                 "[b](missing-sensitive?token=secret)\n\n[c](https://example.org/sensitive)")
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        subprocess.run(["git", "add", "README.md"], cwd=self.root, check=True)
        output = io.StringIO()
        env = dict(GITHUB_WORKSPACE=str(self.root), DOC_IGNORE="", DOC_EXTERNAL="true", DOC_HOSTS="example.org")
        with patch.dict(os.environ, env), redirect_stdout(output), \
                patch.object(docs, "head", side_effect=TimeoutError("sensitive")) as request:
            self.assertEqual(docs.main(), 1)
            request.assert_called_once()
        self.assertIn("README.md:1", output.getvalue())
        self.assertNotRegex(output.getvalue(), "example.org|sensitive|secret")
