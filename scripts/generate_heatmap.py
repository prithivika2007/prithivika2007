#!/usr/bin/env python3
"""Generate the contribution heatmap from GitHub's contribution calendar."""

import datetime as dt
import json
import os
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path


API_URL = "https://api.github.com/graphql"
LOGIN = "prithivika2007"
OUTPUT = Path(__file__).resolve().parents[1] / "assets" / "contribution-heatmap.svg"
COLORS = {
    "NONE": "#190B12",
    "FIRST_QUARTILE": "#451126",
    "SECOND_QUARTILE": "#701A3D",
    "THIRD_QUARTILE": "#C77B9B",
    "FOURTH_QUARTILE": "#E5B5C7",
}
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun",
          "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
QUERY = """
query($login: String!) {
  user(login: $login) {
    contributionsCollection {
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            date
            contributionCount
            contributionLevel
          }
        }
      }
    }
  }
}
"""


def fetch_calendar(token):
    request_data = json.dumps({
        "query": QUERY,
        "variables": {"login": LOGIN},
    }).encode("utf-8")
    request = urllib.request.Request(
        API_URL,
        data=request_data,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "contribution-heatmap-generator",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, json.JSONDecodeError, UnicodeDecodeError) as error:
        raise RuntimeError(f"GitHub GraphQL request failed: {error}") from error

    if not isinstance(payload, dict):
        raise RuntimeError("GitHub GraphQL returned an invalid response.")

    errors = payload.get("errors")
    if errors:
        messages = "; ".join(
            item.get("message", "Unknown GraphQL error")
            for item in errors
            if isinstance(item, dict)
        )
        raise RuntimeError(f"GitHub GraphQL returned errors: {messages or 'unknown error'}")

    data = payload.get("data")
    user = data.get("user") if isinstance(data, dict) else None
    collection = user.get("contributionsCollection") if isinstance(user, dict) else None
    calendar = collection.get("contributionCalendar") if isinstance(collection, dict) else None
    if not isinstance(calendar, dict):
        raise RuntimeError(f"No contribution calendar was returned for {LOGIN}.")

    total = calendar.get("totalContributions")
    weeks = calendar.get("weeks")
    if isinstance(total, bool) or not isinstance(total, int) or total < 0:
        raise RuntimeError("The contribution calendar returned an invalid total.")
    if not isinstance(weeks, list) or not weeks or len(weeks) > 53:
        raise RuntimeError("The contribution calendar returned no usable weeks.")

    days = []
    for week_index, week in enumerate(weeks):
        contribution_days = week.get("contributionDays") if isinstance(week, dict) else None
        if (
            not isinstance(contribution_days, list)
            or not contribution_days
            or len(contribution_days) > 7
            or (week_index < len(weeks) - 1 and len(contribution_days) != 7)
        ):
            raise RuntimeError("The contribution calendar contains an invalid week.")
        if not isinstance(contribution_days[0], dict):
            raise RuntimeError("The contribution calendar contains an invalid date.")
        try:
            week_start = dt.date.fromisoformat(contribution_days[0]["date"])
        except (KeyError, TypeError, ValueError) as error:
            raise RuntimeError("The contribution calendar contains an invalid date.") from error
        if week_start.weekday() != 6:
            raise RuntimeError("The contribution calendar week does not begin on Sunday.")
        for day in contribution_days:
            if not isinstance(day, dict):
                raise RuntimeError("The contribution calendar contains an invalid day.")
            try:
                date = dt.date.fromisoformat(day["date"])
            except (KeyError, TypeError, ValueError) as error:
                raise RuntimeError("The contribution calendar contains an invalid date.") from error
            count = day.get("contributionCount")
            level = day.get("contributionLevel")
            if isinstance(count, bool) or not isinstance(count, int) or count < 0:
                raise RuntimeError("The contribution calendar contains an invalid count.")
            if level not in COLORS:
                raise RuntimeError("The contribution calendar contains an unknown contribution level.")
            days.append((date, count, level))

    if days[0][0].weekday() != 6:
        raise RuntimeError("The contribution calendar does not begin on Sunday.")
    if any((later[0] - earlier[0]).days != 1 for earlier, later in zip(days, days[1:])):
        raise RuntimeError("The contribution calendar dates are not consecutive.")
    if sum(count for _, count, _ in days) != total:
        raise RuntimeError("The contribution calendar total does not match its daily counts.")

    return total, days


def render_svg(total, days, snapshot_date):
    lines = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="980" height="188" '
        'viewBox="0 0 980 188" role="img" aria-labelledby="pvHeatTitle pvHeatDesc">',
        f'  <title id="pvHeatTitle">GitHub contribution calendar — {total} contributions</title>',
        f'  <desc id="pvHeatDesc">Real contribution-calendar data for {LOGIN}, retrieved '
        f'{snapshot_date.strftime("%d %B %Y")}. Each square represents one day; darker squares '
        "indicate fewer contributions.</desc>",
        '  <rect width="100%" height="100%" rx="16" fill="#10070C"/>',
        f'  <text x="28" y="27" fill="#F8F0F3" font-family="Arial, Helvetica, sans-serif" '
        f'font-size="13" font-weight="700">{total} contributions</text>',
        f'  <text x="952" y="27" text-anchor="end" fill="#C77B9B" '
        f'font-family="Arial, Helvetica, sans-serif" font-size="10" letter-spacing="1">'
        f'SNAPSHOT · {snapshot_date.strftime("%d %b %Y").upper()}</text>',
    ]

    for label, row in (("Mon", 1), ("Wed", 3), ("Fri", 5)):
        lines.append(
            f'  <text x="28" y="{48 + row * 15 + 8}" fill="#C77B9B" '
            f'font-family="Arial, Helvetica, sans-serif" font-size="9">{label}</text>'
        )

    for index, (date, _, _) in enumerate(days):
        if date.day == 1 and (index > 0 or days[0][0].day == 1):
            x = 84 + (index // 7) * 15
            lines.append(
                f'  <text x="{x}" y="35" fill="#E5B5C7" '
                f'font-family="Arial, Helvetica, sans-serif" font-size="9">'
                f'{MONTHS[date.month - 1]}</text>'
            )

    for level, color in COLORS.items():
        cells = []
        for index, (_, _, day_level) in enumerate(days):
            if day_level == level:
                x = 84 + (index // 7) * 15
                y = 48 + (index % 7) * 15
                cells.append(f"M{x} {y}h10v10h-10z")
        if cells:
            lines.append(f'  <path fill="{color}" d="{"".join(cells)}"/>')

    lines.extend([
        '  <text x="755" y="172" fill="#C77B9B" font-family="Arial, Helvetica, sans-serif" '
        'font-size="9">Less</text>',
        '  <rect x="790" y="164" width="10" height="10" rx="2" fill="#190B12"/>',
        '  <rect x="805" y="164" width="10" height="10" rx="2" fill="#451126"/>',
        '  <rect x="820" y="164" width="10" height="10" rx="2" fill="#701A3D"/>',
        '  <rect x="835" y="164" width="10" height="10" rx="2" fill="#C77B9B"/>',
        '  <rect x="850" y="164" width="10" height="10" rx="2" fill="#E5B5C7"/>',
        '  <text x="872" y="172" fill="#C77B9B" font-family="Arial, Helvetica, sans-serif" '
        'font-size="9">More</text>',
        "</svg>",
        "",
    ])
    return "\n".join(lines)


def write_atomically(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    existing = path.read_bytes() if path.exists() else None
    encoded = content.encode("utf-8")
    if existing == encoded:
        return False

    mode = path.stat().st_mode & 0o777 if path.exists() else 0o644
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)
            temporary_file.write(content)
        os.chmod(temporary_path, mode)
        os.replace(temporary_path, path)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()
    return True


def main():
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        print("GITHUB_TOKEN is required to fetch real contribution data.", file=sys.stderr)
        return 1

    try:
        total, days = fetch_calendar(token)
        snapshot_date = dt.datetime.now(dt.timezone.utc).date()
        changed = write_atomically(OUTPUT, render_svg(total, days, snapshot_date))
    except (OSError, RuntimeError) as error:
        print(error, file=sys.stderr)
        return 1

    print(f"{'Updated' if changed else 'No change to'} {OUTPUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
