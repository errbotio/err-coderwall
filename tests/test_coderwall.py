import importlib.metadata
import json
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError, URLError

import pytest
from errbot.utils import entry_point_plugins, find_roots

pytest_plugins = ["errbot.backends.test"]


def _make_urlopen_response(payload: dict | list | bytes) -> MagicMock:
    raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8")
    response = MagicMock()
    response.read.return_value = raw
    response.__enter__.return_value = response
    response.__exit__.return_value = False
    return response


class TestPackaging:
    def test_entry_point_registered(self):
        eps = importlib.metadata.entry_points(group="errbot.plugins")
        names = [ep.name for ep in eps]
        assert "coderwall" in names

        ep = next(ep for ep in eps if ep.name == "coderwall")
        plugin_cls = ep.load()
        assert plugin_cls.__name__ == "Coderwall"

    def test_entry_point_discovers_plug_file(self):
        paths = entry_point_plugins("errbot.plugins")
        plug_files = [Path(p) / "coderwall.plug" for p in paths if (Path(p) / "coderwall.plug").exists()]
        assert plug_files, "Expected coderwall.plug to be discoverable via errbot.plugins entry point"

    def test_repo_root_discovers_plug_file(self):
        repo_root = Path(__file__).resolve().parent.parent
        roots = find_roots(str(repo_root))
        expected = str(repo_root / "src" / "coderwall")
        assert expected in roots


class TestCoderwallCommands:
    def _plugin_module(self, testbot):
        plugin = testbot.bot.plugin_manager.plugins["Coderwall"]
        return plugin, sys.modules[plugin.__class__.__module__]

    def test_plugin_loads_and_shows_in_status(self, testbot):
        testbot.push_message("!status plugins")
        assert "Coderwall" in testbot.pop_message()

    @pytest.mark.parametrize("cmd", ["!coderwall", "!coderwall   "])
    def test_coderwall_missing_username(self, testbot, cmd):
        testbot.push_message(cmd)
        assert "Am I supposed to guess the username?..." in testbot.pop_message()

    def test_coderwall_success_with_badges(self, testbot):
        _, mod = self._plugin_module(testbot)
        payload = {
            "username": "gbin",
            "name": "Guillaume Binet",
            "team": "Errbot",
            "location": "San Francisco",
            "endorsements": 5,
            "badges": [
                {
                    "name": "24PullRequests",
                    "description": "Participated in 24 Pull Requests",
                    "badge": "https://coderwall.com/badges/24pr.png",
                },
                {
                    "name": "Forked",
                    "description": "Have a project forked",
                    "badge": "https://coderwall.com/badges/forked.png",
                },
            ],
        }

        with patch.object(mod, "urlopen", return_value=_make_urlopen_response(payload)) as mock_urlopen:
            testbot.push_message("!coderwall gbin")
            messages = [testbot.pop_message() for _ in range(3)]

        mock_urlopen.assert_called_once_with("https://coderwall.com/gbin.json", timeout=mod.REQUEST_TIMEOUT)
        assert "24PullRequests" in messages[0]
        assert "Participated in 24 Pull Requests" in messages[0]
        assert "Forked" in messages[1]
        assert "Have a project forked" in messages[1]
        assert "User: gbin" in messages[2]
        assert "Name: Guillaume Binet" in messages[2]
        assert "Team: Errbot" in messages[2]
        assert "location: San Francisco" in messages[2]
        assert "endorsements: 5" in messages[2]

    def test_coderwall_success_without_badges(self, testbot):
        _, mod = self._plugin_module(testbot)
        payload = {
            "username": "newuser",
            "name": "New User",
            "team": None,
            "location": None,
            "endorsements": 0,
            "badges": [],
        }

        with patch.object(mod, "urlopen", return_value=_make_urlopen_response(payload)):
            testbot.push_message("!coderwall newuser")
            response = testbot.pop_message()

        assert "User: newuser" in response
        assert "Name: New User" in response
        assert "endorsements: 0" in response

    def test_coderwall_encodes_username(self, testbot):
        _, mod = self._plugin_module(testbot)
        payload = {"username": "foo/bar", "badges": []}

        with patch.object(mod, "urlopen", return_value=_make_urlopen_response(payload)) as mock_urlopen:
            testbot.push_message("!coderwall foo/bar")
            response = testbot.pop_message()

        mock_urlopen.assert_called_once_with("https://coderwall.com/foo%2Fbar.json", timeout=mod.REQUEST_TIMEOUT)
        assert "User: foo/bar" in response

    def test_coderwall_user_not_found(self, testbot):
        _, mod = self._plugin_module(testbot)
        err = HTTPError("https://coderwall.com/nobody.json", 404, "Not Found", hdrs=None, fp=None)

        with patch.object(mod, "urlopen", side_effect=err):
            testbot.push_message("!coderwall nobody")
            response = testbot.pop_message()

        assert response == "User not found."

    def test_coderwall_http_error(self, testbot):
        _, mod = self._plugin_module(testbot)
        err = HTTPError("https://coderwall.com/gbin.json", 503, "Service Unavailable", hdrs=None, fp=None)

        with patch.object(mod, "urlopen", side_effect=err):
            testbot.push_message("!coderwall gbin")
            response = testbot.pop_message()

        assert response == "Error fetching Coderwall profile (HTTP 503)."

    def test_coderwall_network_error(self, testbot):
        _, mod = self._plugin_module(testbot)

        with patch.object(mod, "urlopen", side_effect=URLError("connection refused")):
            testbot.push_message("!coderwall gbin")
            response = testbot.pop_message()

        assert "Unable to reach Coderwall: connection refused" in response

    def test_coderwall_timeout_error(self, testbot):
        _, mod = self._plugin_module(testbot)

        with patch.object(mod, "urlopen", side_effect=TimeoutError("timed out")):
            testbot.push_message("!coderwall gbin")
            response = testbot.pop_message()

        assert "Unable to reach Coderwall: timed out" in response

    @pytest.mark.parametrize("bad_payload", [b"not-valid-json", b"[]"])
    def test_coderwall_invalid_response(self, testbot, bad_payload):
        _, mod = self._plugin_module(testbot)

        with patch.object(mod, "urlopen", return_value=_make_urlopen_response(bad_payload)):
            testbot.push_message("!coderwall gbin")
            response = testbot.pop_message()

        assert response == "Received an invalid response from Coderwall."
