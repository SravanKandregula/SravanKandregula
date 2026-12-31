#!/usr/bin/env python3
"""Generate sleek, animated light & dark GitHub contribution graph SVGs.

Uses only the Python standard library. Reads either a local JSON file
(--input path.json) or fetches live contribution data from GitHub's GraphQL
API using GITHUB_TOKEN / GH_TOKEN.
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

GRAPHQL_QUERY = """
query($login: String!) {
  user(login: $login) {
    contributionsCollection {
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            date
            contributionCount
            color
            weekday
          }
        }
      }
    }
  }
}
"""

THEMES: dict[str, dict[str, Any]] = {
    "dark": {
        "bg": "#0d1117",
        "bg_alt": "#111821",
        "border": "#21262d",
        "title": "#e6edf3",
        "muted": "#7d8590",
        "subtle": "#484f58",
        "divider": "#21262d",
        "stat_bg": "#161b22",
        "stat_border": "#262c36",
        "accent": "#39d353",
        "levels": [
            "#161b22",  # 0
            "#0e4429",  # 1
            "#006d32",  # 2
            "#26a641",  # 3
            "#39d353",  # 4
        ],
        "level_strokes": [
            "rgba(240,246,252,0.04)",
            "rgba(57,211,83,0.12)",
            "rgba(57,211,83,0.20)",
            "rgba(57,211,83,0.30)",
            "rgba(110,255,140,0.45)",
        ],
        "glow_color": "#39d353",
        "shimmer": "rgba(120,255,150,0.18)",
        "accent_grad": ("#006d32", "#39d353", "#2dd4bf", "#39d353", "#006d32"),
        "badge_bg": "rgba(57,211,83,0.10)",
        "badge_border": "rgba(57,211,83,0.25)",
        "badge_text": "#56d364",
    },
    "light": {
        "bg": "#ffffff",
        "bg_alt": "#f6f8fa",
        "border": "#d0d7de",
        "title": "#1f2328",
        "muted": "#656d76",
        "subtle": "#8c959f",
        "divider": "#e6eaef",
        "stat_bg": "#f6f8fa",
        "stat_border": "#d8dee4",
        "accent": "#1a7f37",
        "levels": [
            "#eff2f5",  # 0
            "#9be9a8",  # 1
            "#40c463",  # 2
            "#30a14e",  # 3
            "#216e39",  # 4
        ],
        "level_strokes": [
            "rgba(31,35,40,0.05)",
            "rgba(33,110,57,0.12)",
            "rgba(33,110,57,0.16)",
            "rgba(33,110,57,0.22)",
            "rgba(20,83,45,0.30)",
        ],
        "glow_color": "#2da44e",
        "shimmer": "rgba(255,255,255,0.48)",
        "accent_grad": ("#9be9a8", "#2da44e", "#0969da", "#2da44e", "#9be9a8"),
        "badge_bg": "rgba(26,127,55,0.08)",
        "badge_border": "rgba(26,127,55,0.22)",
        "badge_text": "#1a7f37",
    },
}

MONTH_NAMES = [
    "",
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
]


def fetch_contributions(username: str, token: str) -> dict[str, Any]:
    payload = json.dumps(
        {"query": GRAPHQL_QUERY, "variables": {"login": username}}
    ).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "SravanKandregula-contrib-svg",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"GitHub GraphQL error HTTP {exc.code}: {body}") from exc

    if data.get("errors"):
        raise RuntimeError(f"GitHub GraphQL returned errors: {data['errors']}")
    return data


def compute_level(count: int, max_count: int) -> int:
    if count <= 0:
        return 0
    if max_count <= 4:
        return min(count, 4)
    ratio = count / max_count
    if ratio <= 0.25:
        return 1
    if ratio <= 0.50:
        return 2
    if ratio <= 0.75:
        return 3
    return 4


def compute_stats(days: list[dict[str, Any]]) -> dict[str, Any]:
    total = sum(d["contributionCount"] for d in days)
    active_days = sum(1 for d in days if d["contributionCount"] > 0)
    max_count = max((d["contributionCount"] for d in days), default=0)

    longest_streak = 0
    running = 0
    for d in days:
        if d["contributionCount"] > 0:
            running += 1
            if running > longest_streak:
                longest_streak = running
        else:
            running = 0

    current_streak = 0
    # Count backward starting from the latest day (allow today to be 0 if yesterday had activity)
    idx = len(days) - 1
    if idx >= 0 and days[idx]["contributionCount"] == 0:
        idx -= 1
    while idx >= 0 and days[idx]["contributionCount"] > 0:
        current_streak += 1
        idx -= 1

    first_date = days[0]["date"] if days else ""
    last_date = days[-1]["date"] if days else ""

    return {
        "total": total,
        "active_days": active_days,
        "max_count": max_count,
        "longest_streak": longest_streak,
        "current_streak": current_streak,
        "first_date": first_date,
        "last_date": last_date,
    }


def format_date_range(first_date: str, last_date: str) -> str:
    if not first_date or not last_date:
        return "Past 12 months"
    d1 = dt.date.fromisoformat(first_date)
    d2 = dt.date.fromisoformat(last_date)
    return f"{MONTH_NAMES[d1.month]} {d1.year} – {MONTH_NAMES[d2.month]} {d2.year}"


def render_svg(
    username: str,
    weeks: list[dict[str, Any]],
    total_reported: int,
    theme_name: str,
) -> str:
    theme = THEMES[theme_name]
    all_days = [d for w in weeks for d in w.get("contributionDays", [])]
    stats = compute_stats(all_days)
    total = max(total_reported, stats["total"])
    max_count = stats["max_count"]
    date_range = format_date_range(stats["first_date"], stats["last_date"])

    # Layout geometry
    width = 860
    height = 256
    cell = 11.4
    gap = 3.0
    step = cell + gap
    num_weeks = len(weeks)
    grid_w = num_weeks * step - gap
    grid_h = 7 * step - gap
    grid_x = 58.0
    grid_y = 98.0

    # Month labels placed cleanly above the grid
    month_labels: list[str] = []
    last_month = None
    last_label_x = -100.0
    for w_idx, w in enumerate(weeks):
        days = w.get("contributionDays", [])
        if not days:
            continue
        first_d = dt.date.fromisoformat(days[0]["date"])
        # Use first day of month appearing inside this week, or first week
        month_num = first_d.month
        for d in days:
            dd = dt.date.fromisoformat(d["date"])
            if dd.day == 1:
                month_num = dd.month
                break
        if month_num != last_month:
            x_pos = grid_x + w_idx * step
            if x_pos - last_label_x >= 32 and x_pos + 24 <= grid_x + grid_w:
                month_labels.append(
                    f'<text x="{x_pos:.1f}" y="{grid_y - 11:.1f}" '
                    f'class="month">{MONTH_NAMES[month_num]}</text>'
                )
                last_label_x = x_pos
            last_month = month_num

    # Weekday labels
    weekday_labels = []
    for wd, label in ((1, "Mon"), (3, "Wed"), (5, "Fri")):
        y_pos = grid_y + wd * step + cell - 2.0
        weekday_labels.append(
            f'<text x="{grid_x - 10:.1f}" y="{y_pos:.1f}" text-anchor="end" '
            f'class="wday">{label}</text>'
        )

    # Cells and glow halos
    glow_rects: list[str] = []
    cell_rects: list[str] = []
    for w_idx, w in enumerate(weeks):
        for d in w.get("contributionDays", []):
            wd = int(d["weekday"])
            count = int(d["contributionCount"])
            lvl = compute_level(count, max_count)
            x = grid_x + w_idx * step
            y = grid_y + wd * step
            delay = round((w_idx * 0.022) + (wd * 0.03), 3)
            fill = theme["levels"][lvl]
            stroke = theme["level_strokes"][lvl]
            tip = f"{count} contribution{'s' if count != 1 else ''} on {d['date']}"

            if lvl >= 3:
                pulse_delay = round((w_idx * 0.17 + wd * 0.31) % 3.6, 2)
                glow_rects.append(
                    f'<rect x="{x - 1.5:.1f}" y="{y - 1.5:.1f}" '
                    f'width="{cell + 3:.1f}" height="{cell + 3:.1f}" rx="4" ry="4" '
                    f'fill="{theme["glow_color"]}" opacity="0.10" '
                    f'class="halo halo-l{lvl}" '
                    f'style="animation-delay:{pulse_delay}s;"/>'
                )

            if lvl > 0:
                pulse_delay = round((w_idx * 0.13 + wd * 0.27) % 4.0, 2)
                cell_cls = f"cell active l{lvl}"
                style_attr = (
                    f'style="animation-delay:{delay}s,{round(2.2 + pulse_delay, 2)}s;"'
                )
            else:
                cell_cls = "cell empty"
                style_attr = f'style="animation-delay:{delay}s;"'

            cell_rects.append(
                f'<rect x="{x:.1f}" y="{y:.1f}" width="{cell:.1f}" height="{cell:.1f}" '
                f'rx="2.6" ry="2.6" fill="{fill}" stroke="{stroke}" stroke-width="0.7" '
                f'class="{cell_cls}" {style_attr}>'
                f"<title>{html.escape(tip)}</title></rect>"
            )

    # Legend cells
    legend_x = grid_x + grid_w - (5 * 14 + 34)
    legend_y = grid_y + grid_h + 22
    legend_items = [
        f'<text x="{legend_x - 6:.1f}" y="{legend_y + 9:.1f}" text-anchor="end" '
        f'class="legend-label">Less</text>'
    ]
    for i, col in enumerate(theme["levels"]):
        lx = legend_x + i * 14
        legend_items.append(
            f'<rect x="{lx:.1f}" y="{legend_y:.1f}" width="10.5" height="10.5" '
            f'rx="2.4" ry="2.4" fill="{col}" stroke="{theme["level_strokes"][i]}" '
            f'stroke-width="0.7"/>'
        )
    legend_items.append(
        f'<text x="{legend_x + 5 * 14 + 2:.1f}" y="{legend_y + 9:.1f}" '
        f'class="legend-label">More</text>'
    )

    # Top stat cards
    stat_items = [
        ("CONTRIBUTIONS", str(total)),
        ("ACTIVE DAYS", str(stats["active_days"])),
        ("BEST STREAK", f'{stats["longest_streak"]}d'),
    ]
    stat_svg: list[str] = []
    pill_w = 108
    pill_gap = 10
    total_pills_w = len(stat_items) * pill_w + (len(stat_items) - 1) * pill_gap
    pill_start_x = width - 28 - total_pills_w
    for idx, (label, val) in enumerate(stat_items):
        px = pill_start_x + idx * (pill_w + pill_gap)
        stat_svg.append(
            f'<g transform="translate({px:.1f}, 17)">'
            f'<rect width="{pill_w}" height="44" rx="9" ry="9" '
            f'fill="{theme["stat_bg"]}" stroke="{theme["stat_border"]}" stroke-width="1"/>'
            f'<text x="12" y="16" class="stat-label">{label}</text>'
            f'<text x="12" y="34" class="stat-value">{val}</text>'
            f"</g>"
        )

    c0, c1, c2, c3, c4 = theme["accent_grad"]
    updated_label = dt.datetime.now(dt.timezone.utc).strftime("Updated %b %d, %Y")

    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" fill="none" role="img" aria-label="{html.escape(username)} GitHub Contribution Graph">
  <defs>
    <linearGradient id="topBar" x1="0%" y1="0%" x2="200%" y2="0%">
      <stop offset="0%" stop-color="{c0}"/>
      <stop offset="25%" stop-color="{c1}"/>
      <stop offset="50%" stop-color="{c2}"/>
      <stop offset="75%" stop-color="{c3}"/>
      <stop offset="100%" stop-color="{c4}"/>
      <animateTransform attributeName="gradientTransform" type="translate" from="-1 0" to="0 0" dur="6s" repeatCount="indefinite"/>
    </linearGradient>

    <linearGradient id="cardBg" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="{theme["bg"]}"/>
      <stop offset="100%" stop-color="{theme["bg_alt"]}"/>
    </linearGradient>

    <linearGradient id="sweepGrad" x1="0" y1="0" x2="1" y2="0.4">
      <stop offset="0%" stop-color="{theme["shimmer"]}" stop-opacity="0"/>
      <stop offset="45%" stop-color="{theme["shimmer"]}" stop-opacity="0"/>
      <stop offset="50%" stop-color="{theme["shimmer"]}" stop-opacity="1"/>
      <stop offset="55%" stop-color="{theme["shimmer"]}" stop-opacity="0"/>
      <stop offset="100%" stop-color="{theme["shimmer"]}" stop-opacity="0"/>
    </linearGradient>

    <clipPath id="cardClip">
      <rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="14" ry="14"/>
    </clipPath>

    <clipPath id="gridClip">
      <rect x="{grid_x - 3:.1f}" y="{grid_y - 3:.1f}" width="{grid_w + 6:.1f}" height="{grid_h + 6:.1f}" rx="4"/>
    </clipPath>

    <filter id="softGlow" x="-60%" y="-60%" width="220%" height="220%">
      <feGaussianBlur stdDeviation="2.6" result="blur"/>
      <feMerge>
        <feMergeNode in="blur"/>
        <feMergeNode in="SourceGraphic"/>
      </feMerge>
    </filter>
  </defs>

  <style>
    text {{
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif;
    }}
    .title {{
      font-size: 15.5px;
      font-weight: 650;
      fill: {theme["title"]};
      letter-spacing: -0.2px;
    }}
    .subtitle {{
      font-size: 11.5px;
      fill: {theme["muted"]};
    }}
    .stat-label {{
      font-size: 8.5px;
      font-weight: 600;
      letter-spacing: 0.7px;
      fill: {theme["muted"]};
    }}
    .stat-value {{
      font-size: 16px;
      font-weight: 700;
      fill: {theme["title"]};
    }}
    .month {{
      font-size: 10.5px;
      fill: {theme["muted"]};
      font-weight: 500;
    }}
    .wday {{
      font-size: 10px;
      fill: {theme["subtle"]};
    }}
    .legend-label {{
      font-size: 10px;
      fill: {theme["muted"]};
    }}
    .footer-note {{
      font-size: 10.5px;
      fill: {theme["subtle"]};
    }}
    .cell {{
      transform-box: fill-box;
      transform-origin: center;
      opacity: 0;
      animation: waveIn 0.55s cubic-bezier(0.22, 1, 0.36, 1) forwards;
    }}
    .cell.active {{
      animation:
        waveIn 0.55s cubic-bezier(0.22, 1, 0.36, 1) forwards,
        breathe 3.8s ease-in-out infinite;
    }}
    .halo-l3 {{
      animation: haloPulse3 3.6s ease-in-out infinite;
      filter: url(#softGlow);
    }}
    .halo-l4 {{
      animation: haloPulse4 3.2s ease-in-out infinite;
      filter: url(#softGlow);
    }}
    .live-dot {{
      transform-box: fill-box;
      transform-origin: center;
      animation: dotPulse 2.4s ease-in-out infinite;
    }}
    .live-ring {{
      transform-box: fill-box;
      transform-origin: center;
      animation: ringExpand 2.4s ease-out infinite;
    }}
    .sweep {{
      animation: sweepMove 7.5s ease-in-out infinite;
    }}
    @keyframes waveIn {{
      0% {{
        opacity: 0;
        transform: scale(0.45);
      }}
      70% {{
        opacity: 1;
        transform: scale(1.06);
      }}
      100% {{
        opacity: 1;
        transform: scale(1);
      }}
    }}
    @keyframes breathe {{
      0%, 100% {{
        opacity: 1;
        filter: brightness(1);
      }}
      50% {{
        opacity: 0.86;
        filter: brightness(1.18);
      }}
    }}
    @keyframes haloPulse3 {{
      0%, 100% {{
        opacity: 0.06;
      }}
      50% {{
        opacity: 0.34;
      }}
    }}
    @keyframes haloPulse4 {{
      0%, 100% {{
        opacity: 0.12;
      }}
      50% {{
        opacity: 0.56;
      }}
    }}
    @keyframes dotPulse {{
      0%, 100% {{
        transform: scale(1);
        opacity: 1;
      }}
      50% {{
        transform: scale(1.12);
        opacity: 0.85;
      }}
    }}
    @keyframes ringExpand {{
      0% {{
        transform: scale(1);
        opacity: 0.55;
      }}
      100% {{
        transform: scale(2.4);
        opacity: 0;
      }}
    }}
    @keyframes sweepMove {{
      0% {{
        transform: translateX(-{width:.0f}px);
      }}
      55%, 100% {{
        transform: translateX({width:.0f}px);
      }}
    }}
    @media (prefers-reduced-motion: reduce) {{
      .cell, .cell.active, .halo-l3, .halo-l4, .live-dot, .live-ring, .sweep {{
        animation: none !important;
        opacity: 1;
      }}
      .halo-l3, .halo-l4 {{
        opacity: 0.25;
      }}
    }}
  </style>

  <!-- Card Shell -->
  <g clip-path="url(#cardClip)">
    <rect x="0" y="0" width="{width}" height="{height}" fill="url(#cardBg)"/>
    <rect x="0" y="0" width="{width}" height="3" fill="url(#topBar)"/>
  </g>
  <rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="14" ry="14" stroke="{theme["border"]}" stroke-width="1"/>

  <!-- Header -->
  <g transform="translate(28, 31)">
    <circle cx="5" cy="5" r="4" fill="{theme["accent"]}" class="live-ring"/>
    <circle cx="5" cy="5" r="4" fill="{theme["accent"]}" class="live-dot"/>
    <text x="18" y="9.5" class="title">Contribution Activity</text>
    <text x="18" y="27" class="subtitle">@{html.escape(username)}  ·  {html.escape(date_range)}</text>
  </g>

  <!-- Stats -->
  {"".join(stat_svg)}

  <!-- Subtle Header Divider -->
  <line x1="28" y1="74" x2="{width - 28}" y2="74" stroke="{theme["divider"]}" stroke-width="1"/>

  <!-- Grid Labels -->
  {"".join(month_labels)}
  {"".join(weekday_labels)}

  <!-- Glow Halos & Animated Contribution Cells -->
  <g clip-path="url(#gridClip)">
    {"".join(glow_rects)}
    {"".join(cell_rects)}
    <rect x="{grid_x:.1f}" y="{grid_y - 6:.1f}" width="{grid_w:.1f}" height="{grid_h + 12:.1f}" fill="url(#sweepGrad)" class="sweep"/>
  </g>

  <!-- Footer -->
  <text x="{grid_x:.1f}" y="{legend_y + 9:.1f}" class="footer-note">{html.escape(updated_label)}  ·  Hover any tile for details</text>
  {"".join(legend_items)}
</svg>
'''
    return svg


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate animated GitHub contribution SVGs")
    parser.add_argument("--username", default="SravanKandregula")
    parser.add_argument("--input", type=Path, help="Read GraphQL JSON response from file")
    parser.add_argument("--out-dir", type=Path, default=Path("assets"))
    args = parser.parse_args()

    if args.input:
        data = json.loads(args.input.read_text(encoding="utf-8"))
    else:
        token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
        if not token:
            print("Error: set GH_TOKEN or GITHUB_TOKEN, or pass --input.", file=sys.stderr)
            return 1
        data = fetch_contributions(args.username, token)

    calendar = data["data"]["user"]["contributionsCollection"]["contributionCalendar"]
    weeks = calendar["weeks"]
    total = int(calendar["totalContributions"])

    args.out_dir.mkdir(parents=True, exist_ok=True)
    for theme_name in ("dark", "light"):
        svg = render_svg(args.username, weeks, total, theme_name)
        out_path = args.out_dir / f"contributions-{theme_name}.svg"
        out_path.write_text(svg, encoding="utf-8")
        print(f"Wrote {out_path} ({len(svg)} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
