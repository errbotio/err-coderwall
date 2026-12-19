import json
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import urlopen

from errbot import BotPlugin, botcmd

CODERWALL_API_URL = "https://coderwall.com/{username}.json"
REQUEST_TIMEOUT = 10

USER_TEMPLATE = """
        User: {username}
        Name: {name}
        Team: {team}
    location: {location}
endorsements: {endorsements}
"""
BADGE_TEMPLATE = "{name:>20} -- {description} -- {badge}"


class Coderwall(BotPlugin):
    @botcmd
    def coderwall(self, mess, args: str) -> str:
        """Shows the badges of a coderwall user.

        Example: !coderwall gbin
        """
        username = args.strip()
        if not username:
            return "Am I supposed to guess the username?..."

        url = CODERWALL_API_URL.format(username=quote(username, safe=""))
        try:
            with urlopen(url, timeout=REQUEST_TIMEOUT) as response:
                results = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            if exc.code == 404:
                return "User not found."
            return f"Error fetching Coderwall profile (HTTP {exc.code})."
        except (URLError, TimeoutError) as exc:
            reason = getattr(exc, "reason", exc)
            return f"Unable to reach Coderwall: {reason}"
        except (json.JSONDecodeError, UnicodeDecodeError):
            return "Received an invalid response from Coderwall."

        if not isinstance(results, dict):
            return "Received an invalid response from Coderwall."

        for badge in results.get("badges") or []:
            if isinstance(badge, dict):
                self.send(
                    mess.frm,
                    BADGE_TEMPLATE.format(
                        name=badge.get("name") or "",
                        description=badge.get("description") or "",
                        badge=badge.get("badge") or "",
                    ),
                )

        return USER_TEMPLATE.format(
            username=results.get("username", username),
            name=results.get("name"),
            team=results.get("team"),
            location=results.get("location"),
            endorsements=results.get("endorsements"),
        )
