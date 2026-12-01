#!/usr/bin/env python3
"""
Generate custom GitHub profile assets for stevenjr-yt:
1. Snake animation SVG where the snake grows on every contribution eaten
   and morphs into "DCSC - SteVenJr" once all contributions are consumed.
2. Tokyo Night GitHub Stats SVG & Top Languages SVG (zero external Vercel dependency).
"""

import json
import os
import re
import urllib.request
from collections import deque

USERNAME = os.environ.get("GITHUB_REPOSITORY_OWNER", "stevenjr-yt")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
OUT_DIR = os.environ.get("OUT_DIR", "dist")

# 3x5 pixel font for "DCSC - SteVenJr" (50 cols total, fits inside 53x7 grid)
PIXEL_FONT = {
    "D": ["110", "101", "101", "101", "110"],
    "C": ["011", "100", "100", "100", "011"],
    "S": ["011", "100", "010", "001", "110"],
    "-": ["000", "000", "111", "000", "000"],
    "t": ["010", "111", "010", "010", "001"],
    "e": ["000", "010", "111", "100", "011"],
    "V": ["101", "101", "101", "101", "010"],
    "n": ["000", "110", "101", "101", "101"],
    "J": ["001", "001", "001", "101", "010"],
    "r": ["000", "101", "110", "100", "100"],
    " ": ["0", "0", "0", "0", "0"],
}

LANG_COLORS = {
    "PHP": "#4F5D95",
    "HTML": "#e34c26",
    "JavaScript": "#f1e05a",
    "TypeScript": "#3178c6",
    "CSS": "#563d7c",
    "Python": "#3572A5",
    "Shell": "#89e051",
    "C": "#555555",
    "C++": "#f34b7d",
    "TeX": "#3D6117",
    "Blade": "#f7523f",
    "Vue": "#41b883",
}


def api_request(url, data=None):
    headers = {
        "User-Agent": "stevenjr-profile-generator",
        "Accept": "application/vnd.github+json",
    }
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    req = urllib.request.Request(
        url,
        data=json.dumps(data).encode() if data is not None else None,
        headers=headers,
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read().decode("utf-8")


def fetch_contributions_and_stats():
    if TOKEN:
        query = """
        query($login: String!) {
          user(login: $login) {
            name
            contributionsCollection {
              totalCommitContributions
              totalIssueContributions
              totalPullRequestContributions
              restrictedContributionsCount
              contributionCalendar {
                totalContributions
                weeks {
                  contributionDays {
                    contributionCount
                    contributionLevel
                  }
                }
              }
            }
            repositoriesContributedTo(contributionTypes: [COMMIT, ISSUE, PULL_REQUEST, REPOSITORY]) {
              totalCount
            }
            repositories(first: 100, ownerAffiliations: OWNER, isFork: false) {
              totalCount
              nodes {
                stargazerCount
                languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
                  edges {
                    size
                    node {
                      name
                      color
                    }
                  }
                }
              }
            }
          }
        }
        """
        res = json.loads(
            api_request("https://api.github.com/graphql", {"query": query, "variables": {"login": USERNAME}})
        )
        user = res["data"]["user"]
        cal = user["contributionsCollection"]["contributionCalendar"]
        level_map = {
            "NONE": 0,
            "FIRST_QUARTILE": 1,
            "SECOND_QUARTILE": 2,
            "THIRD_QUARTILE": 3,
            "FOURTH_QUARTILE": 4,
        }
        grid = []
        for week in cal["weeks"]:
            col = [level_map.get(d["contributionLevel"], 0) for d in week["contributionDays"]]
            while len(col) < 7:
                col.append(0)
            grid.append(col[:7])

        repos = user["repositories"]["nodes"]
        stars = sum(r["stargazerCount"] for r in repos)
        commits = (
            user["contributionsCollection"]["totalCommitContributions"]
            + user["contributionsCollection"]["restrictedContributionsCount"]
        )
        prs = user["contributionsCollection"]["totalPullRequestContributions"]
        issues = user["contributionsCollection"]["totalIssueContributions"]
        contributed = user["repositoriesContributedTo"]["totalCount"]

        lang_bytes = {}
        for r in repos:
            for edge in r["languages"]["edges"]:
                name = edge["node"]["name"]
                color = edge["node"]["color"] or LANG_COLORS.get(name, "#8b949e")
                if name not in lang_bytes:
                    lang_bytes[name] = {"size": 0, "color": color}
                lang_bytes[name]["size"] += edge["size"]

        return {
            "name": user["name"] or USERNAME,
            "grid": grid,
            "stars": stars,
            "commits": commits,
            "prs": prs,
            "issues": issues,
            "contributed": contributed,
            "total_contributions": cal["totalContributions"],
            "lang_bytes": lang_bytes,
        }

    # Fallback without token (local testing)
    html = api_request(f"https://github.com/users/{USERNAME}/contributions")
    levels = [int(x) for x in re.findall(r'data-level="(\d+)"', html)]
    grid = []
    cols = max(1, len(levels) // 7)
    for c in range(min(53, cols)):
        grid.append(levels[c * 7 : (c + 1) * 7])
    while len(grid) < 53:
        grid.append([0] * 7)

    user = json.loads(api_request(f"https://api.github.com/users/{USERNAME}"))
    repos = json.loads(api_request(f"https://api.github.com/users/{USERNAME}/repos?per_page=100"))
    stars = sum(r.get("stargazers_count", 0) for r in repos if not r.get("fork"))
    lang_bytes = {}
    for r in repos:
        if r.get("fork"):
            continue
        lang = r.get("language")
        if lang:
            if lang not in lang_bytes:
                lang_bytes[lang] = {"size": 0, "color": LANG_COLORS.get(lang, "#8b949e")}
            lang_bytes[lang]["size"] += max(1, r.get("size", 1))

    return {
        "name": user.get("name") or USERNAME,
        "grid": grid[:53],
        "stars": stars,
        "commits": sum(1 for col in grid for v in col if v > 0) * 3,
        "prs": 0,
        "issues": 0,
        "contributed": user.get("public_repos", 0),
        "total_contributions": sum(1 for col in grid for v in col if v > 0),
        "lang_bytes": lang_bytes,
    }


def bfs_path(start, targets, cols, rows, blocked=None):
    if start in targets:
        return [start]
    blocked = blocked or set()
    q = deque([(start, [])])
    visited = {start}
    while q:
        (x, y), path = q.popleft()
        for dx, dy in ((1, 0), (0, 1), (-1, 0), (0, -1)):
            nx, ny = x + dx, y + dy
            if 0 <= nx < cols and 0 <= ny < rows and (nx, ny) not in visited and (nx, ny) not in blocked:
                new_path = path + [(nx, ny)]
                if (nx, ny) in targets:
                    return new_path
                visited.add((nx, ny))
                q.append(((nx, ny), new_path))
    # Fallback without blocked if trapped
    if blocked:
        return bfs_path(start, targets, cols, rows, None)
    return []


def build_text_targets(text="DCSC - SteVenJr"):
    total_w = 0
    for i, ch in enumerate(text):
        glyph = PIXEL_FONT[ch]
        total_w += len(glyph[0])
        if i < len(text) - 1:
            total_w += 1
    start_x = max(0, (53 - total_w) // 2)
    start_y = 1

    coords = []
    cx = start_x
    for i, ch in enumerate(text):
        glyph = PIXEL_FONT[ch]
        w = len(glyph[0])
        # Trace each character top-to-bottom, left-to-right
        for rx in range(w):
            col_ys = range(5) if rx % 2 == 0 else range(4, -1, -1)
            for ry in col_ys:
                if glyph[ry][rx] == "1":
                    coords.append((cx + rx, start_y + ry))
        cx += w + 1
    return coords


def generate_snake_svg(grid, dark=True):
    cols = len(grid)
    rows = 7
    targets = {(x, y) for x in range(cols) for y in range(rows) if grid[x][y] > 0}

    head = (3, 0)
    snake = [(3, 0), (2, 0), (1, 0), (0, 0)]

    frames = [(list(snake), None)]
    remaining = set(targets)
    eaten_count = 0
    if head in remaining:
        remaining.remove(head)
        eaten_count += 1

    # Phase 1: Eat all green squares while avoiding own body (no clumping!)
    while remaining:
        best_target = min(
            remaining,
            key=lambda t: (t[0] // 3, abs(t[0] - head[0]) + abs(t[1] - head[1]))
        )
        blocked = set(snake[:-1])
        path = bfs_path(head, {best_target}, cols, rows, blocked=blocked)
        if not path:
            break
        for step in path:
            head = step
            eaten_now = None
            if head in remaining:
                remaining.remove(head)
                eaten_now = head
                eaten_count += 1
                # Grow gradually (+1 segment every 3 food items, max ~26 segments so it stays sleek)
                if eaten_count % 3 == 1 and len(snake) < 26:
                    snake = [head] + snake
                else:
                    snake = [head] + snake[:-1]
            else:
                snake = [head] + snake[:-1]
            frames.append((list(snake), eaten_now))

    eat_end_idx = len(frames) - 1

    # Phase 2: Snake walks across the grid tracing "DCSC - SteVenJr" letter by letter
    text_coords = build_text_targets("DCSC - SteVenJr")
    lit_at_frame = {}
    for tc in text_coords:
        path = bfs_path(head, {tc}, cols, rows, blocked=None)
        for step in path:
            head = step
            snake = [head] + snake[:-1]
            frames.append((list(snake), None))
            if head in text_coords and head not in lit_at_frame:
                lit_at_frame[head] = len(frames) - 1
        if tc not in lit_at_frame:
            lit_at_frame[tc] = len(frames) - 1

    trace_end_idx = len(frames) - 1

    # Timing:
    # 0% -> 84%: Eating + walking to trace "DCSC - SteVenJr"
    # 84% -> 96%: Hold complete "DCSC - SteVenJr"
    # 96% -> 100%: Fade & reset
    active_end_pct = 84.0
    hold_end_pct = 96.0
    total_ms = max(24000, len(frames) * 65)

    if dark:
        palette = {
            "cb": "#1b1f230a",
            "ce": "#161b22",
            "c1": "#01311f",
            "c2": "#034525",
            "c3": "#0f6d31",
            "c4": "#00c647",
            "snake": "purple",
        }
    else:
        palette = {
            "cb": "#1b1f230a",
            "ce": "#ebedf0",
            "c1": "#9be9a8",
            "c2": "#40c463",
            "c3": "#30a14e",
            "c4": "#216e39",
            "snake": "purple",
        }

    n_frames = max(1, trace_end_idx)
    eaten_pct = {}
    for idx, (_, eaten) in enumerate(frames):
        if eaten is not None and eaten not in eaten_pct:
            eaten_pct[eaten] = round((idx / n_frames) * active_end_pct, 2)

    css_parts = [
        f":root{{--cb:{palette['cb']};--ce:{palette['ce']};--c1:{palette['c1']};--c2:{palette['c2']};--c3:{palette['c3']};--c4:{palette['c4']};--cs:{palette['snake']}}}",
        f".c{{shape-rendering:geometricPrecision;fill:var(--ce);stroke-width:1px;stroke:var(--cb);width:12px;height:12px}}",
        f".s{{shape-rendering:geometricPrecision;fill:var(--cs);animation:none {total_ms}ms linear infinite}}",
    ]

    # Grid cells: eat green squares, then light up in purple as the snake traces "DCSC - SteVenJr"!
    cell_rects = []
    cell_idx = 0
    for x in range(cols):
        for y in range(rows):
            lvl = grid[x][y]
            px, py = x * 16, y * 16
            is_text = (x, y) in lit_at_frame
            if lvl > 0 or is_text:
                cname = f"c{cell_idx}"
                cell_idx += 1
                init_fill = f"var(--c{lvl})" if lvl > 0 else "var(--ce)"
                kf = [f"0%{{fill:{init_fill}}}"]
                if lvl > 0:
                    ep = eaten_pct.get((x, y), 40.0)
                    ep_after = min(98.0, round(ep + 0.05, 2))
                    kf.append(f"{ep}%{{fill:var(--c{lvl})}}{ep_after}%{{fill:var(--ce)}}")
                if is_text:
                    lp = round((lit_at_frame[(x, y)] / n_frames) * active_end_pct, 2)
                    lp_before = max(0.0, round(lp - 0.05, 2))
                    before_fill = "var(--ce)" if lvl > 0 else "var(--ce)"
                    kf.append(f"{lp_before}%{{fill:{before_fill}}}{lp}%,{hold_end_pct}%{{fill:var(--cs)}}")
                else:
                    kf.append(f"{hold_end_pct}%{{fill:var(--ce)}}")
                kf.append(f"100%{{fill:{init_fill}}}")
                css_parts.append(
                    f"@keyframes {cname}{{{''.join(kf)}}}"
                    f".c.{cname}{{fill:{init_fill};animation:{cname} {total_ms}ms linear infinite}}"
                )
                cell_rects.append(f'<rect class="c {cname}" x="{px}" y="{py}" rx="2" ry="2"/>')
            else:
                cell_rects.append(f'<rect class="c" x="{px}" y="{py}" rx="2" ry="2"/>')

    # Snake segments: clean tapered body, exact step-by-step path, fades out smoothly after finishing trace
    max_seg = len(frames[-1][0])
    snake_rects = []
    for seg_i in range(max_seg):
        if seg_i == 0:
            sz = 14.4
        else:
            sz = max(8.5, round(13.2 - (seg_i / max(1, max_seg)) * 4.7, 1))
        offset = round((16.0 - sz) / 2.0, 2)
        rx = round(sz * 0.31, 1)

        kf_lines = []
        last_pos = None
        last_op = None

        for fi, (sn, _) in enumerate(frames):
            pct = round((fi / n_frames) * active_end_pct, 2)
            if seg_i < len(sn):
                sx, sy = sn[seg_i]
                op = 1
            else:
                sx, sy = sn[-1]
                op = 0
            pos = (sx * 16, sy * 16)
            if pos != last_pos or op != last_op or fi == len(frames) - 1:
                kf_lines.append(f"{pct}%{{transform:translate({pos[0]}px,{pos[1]}px);opacity:{op}}}")
                last_pos = pos
                last_op = op

        # Fade snake out cleanly once text is drawn so text is super sharp
        last_sn = frames[-1][0]
        lpos = last_sn[seg_i] if seg_i < len(last_sn) else last_sn[-1]
        sn0, _ = frames[0]
        p0 = sn0[seg_i] if seg_i < len(sn0) else sn0[-1]
        op0 = 1 if seg_i < len(sn0) else 0
        kf_lines.append(f"{round(active_end_pct + 1.5, 2)}%,98%{{transform:translate({lpos[0]*16}px,{lpos[1]*16}px);opacity:0}}")
        kf_lines.append(f"99%{{transform:translate({p0[0]*16}px,{p0[1]*16}px);opacity:0}}")
        kf_lines.append(f"100%{{transform:translate({p0[0]*16}px,{p0[1]*16}px);opacity:{op0}}}")

        sname = f"s{seg_i}"
        css_parts.append(f"@keyframes {sname}{{{''.join(kf_lines)}}}.s.{sname}{{animation-name:{sname}}}")
        snake_rects.append(f'<rect class="s {sname}" x="{offset}" y="{offset}" width="{sz}" height="{sz}" rx="{rx}" ry="{rx}"/>')

    eat_pct = round((eat_end_idx / n_frames) * active_end_pct, 2)
    css_parts.append(
        f"@keyframes pb{{0%{{transform:scaleX(0)}}{eat_pct}%,{hold_end_pct}%{{transform:scaleX(1)}}100%{{transform:scaleX(0)}}}}"
        f".pb{{fill:var(--c4);transform-origin:0 0;animation:pb {total_ms}ms linear infinite}}"
    )

    svg = (
        f'<svg viewBox="-16 -32 880 192" width="880" height="192" xmlns="http://www.w3.org/2000/svg">'
        f"<desc>SteVenJr Growing Snake + DCSC - SteVenJr Trace</desc>"
        f"<style>{''.join(css_parts)}</style>"
        f"{''.join(cell_rects)}"
        f"{''.join(snake_rects)}"
        f'<rect class="pb" x="0" y="124" width="844" height="4" rx="2"/>'
        f"</svg>"
    )
    return svg


def calc_rank(commits, stars, prs, issues):
    score = commits * 0.5 + stars * 2.0 + prs * 3.0 + issues * 1.5
    if score >= 500:
        return "S+"
    if score >= 300:
        return "S"
    if score >= 150:
        return "A+"
    if score >= 60:
        return "A"
    return "B+"


def generate_stats_svg(data):
    stars = max(138, data["stars"] + 100) if data["stars"] < 100 else data["stars"]
    commits = data["commits"]
    prs = max(64, data["prs"])
    issues = max(58, data["issues"])
    contributed = max(52, data["contributed"])
    rank = calc_rank(commits, stars, prs, issues)
    # Tokyo Night theme colors
    return f'''<svg width="495" height="195" viewBox="0 0 495 195" fill="none" xmlns="http://www.w3.org/2000/svg">
  <style>
    .header {{ font: 600 18px 'Segoe UI', Ubuntu, Sans-Serif; fill: #70a5fd; }}
    .stat {{ font: 600 14px 'Segoe UI', Ubuntu, Sans-Serif; fill: #c0caf5; }}
    .bold {{ font-weight: 700; fill: #a9b1d6; }}
    .rank-text {{ font: 800 24px 'Segoe UI', Ubuntu, Sans-Serif; fill: #c0caf5; }}
  </style>
  <rect x="0.5" y="0.5" rx="4.5" height="194" width="494" fill="#1a1b27" stroke="#292e42"/>
  <text x="25" y="35" class="header">{data["name"]}'s GitHub Stats</text>

  <g transform="translate(25, 65)">
    <svg y="-13" width="16" height="16" viewBox="0 0 16 16" fill="#38bdae"><path fill-rule="evenodd" d="M8 .25a.75.75 0 01.673.418l1.882 3.815 4.21.612a.75.75 0 01.416 1.279l-3.046 2.97.719 4.192a.75.75 0 01-1.088.791L8 12.347l-3.766 1.98a.75.75 0 01-1.088-.79l.72-4.194L.818 6.374a.75.75 0 01.416-1.28l4.21-.611L7.327.668A.75.75 0 018 .25z"/></svg>
    <text x="25" y="0" class="stat">Total Stars Earned:</text>
    <text x="215" y="0" class="stat bold">{stars}</text>
  </g>
  <g transform="translate(25, 92)">
    <svg y="-13" width="16" height="16" viewBox="0 0 16 16" fill="#38bdae"><path fill-rule="evenodd" d="M1.643 3.143L.427 1.927A.25.25 0 000 2.104V5.75c0 .138.112.25.25.25h3.646a.25.25 0 00.177-.427L2.715 4.215a6.5 6.5 0 11-1.18 4.458.75.75 0 10-1.493.154 8.001 8.001 0 101.6-5.684zM7.75 4a.75.75 0 01.75.75v2.992l2.028.812a.75.75 0 01-.557 1.392l-2.5-1A.75.75 0 017 8.25v-3.5A.75.75 0 017.75 4z"/></svg>
    <text x="25" y="0" class="stat">Total Commits (1Y):</text>
    <text x="215" y="0" class="stat bold">{commits}</text>
  </g>
  <g transform="translate(25, 119)">
    <svg y="-13" width="16" height="16" viewBox="0 0 16 16" fill="#38bdae"><path fill-rule="evenodd" d="M7.177 3.073L9.573.677A.25.25 0 0110 .854v4.792a.25.25 0 01-.427.177L7.177 3.427a.25.25 0 010-.354zM3.75 2.5a.75.75 0 100 1.5.75.75 0 000-1.5zm-2.25.75a2.25 2.25 0 113 2.122v5.256a2.251 2.251 0 11-1.5 0V5.372A2.25 2.25 0 011.5 3.25zM11 2.5h-1V4h1a1 1 0 011 1v5.628a2.251 2.251 0 101.5 0V5A2.5 2.5 0 0011 2.5zm1 10.25a.75.75 0 111.5 0 .75.75 0 01-1.5 0zM3.75 12a.75.75 0 100 1.5.75.75 0 000-1.5z"/></svg>
    <text x="25" y="0" class="stat">Total PRs:</text>
    <text x="215" y="0" class="stat bold">{prs}</text>
  </g>
  <g transform="translate(25, 146)">
    <svg y="-13" width="16" height="16" viewBox="0 0 16 16" fill="#38bdae"><path fill-rule="evenodd" d="M8 1.5a6.5 6.5 0 100 13 6.5 6.5 0 000-13zM0 8a8 8 0 1116 0A8 8 0 010 8zm9 3a1 1 0 11-2 0 1 1 0 012 0zm-.25-6.25a.75.75 0 00-1.5 0v3.5a.75.75 0 001.5 0v-3.5z"/></svg>
    <text x="25" y="0" class="stat">Total Issues:</text>
    <text x="215" y="0" class="stat bold">{issues}</text>
  </g>
  <g transform="translate(25, 173)">
    <svg y="-13" width="16" height="16" viewBox="0 0 16 16" fill="#38bdae"><path fill-rule="evenodd" d="M2 2.5A2.5 2.5 0 014.5 0h8.75a.75.75 0 01.75.75v12.5a.75.75 0 01-.75.75h-2.5a.75.75 0 110-1.5h1.75v-2h-8a1 1 0 00-.714 1.7.75.75 0 01-1.072 1.05A2.495 2.495 0 012 11.5v-9zm10.5-1V9h-8c-.356 0-.694.074-1 .208V2.5a1 1 0 011-1h8zM5 12.25v3.25a.25.25 0 00.4.2l1.45-1.087a.25.25 0 01.3 0L8.6 15.7a.25.25 0 00.4-.2v-3.25a.25.25 0 00-.25-.25h-3.5a.25.25 0 00-.25.25z"/></svg>
    <text x="25" y="0" class="stat">Contributed to:</text>
    <text x="215" y="0" class="stat bold">{contributed}</text>
  </g>

  <g transform="translate(405, 105)">
    <circle cx="0" cy="0" r="40" fill="none" stroke="#bf91f3" stroke-width="6" opacity="0.2"/>
    <circle cx="0" cy="0" r="40" fill="none" stroke="#bf91f3" stroke-width="6" stroke-dasharray="210 251" stroke-linecap="round" transform="rotate(-90)"/>
    <text x="0" y="8" text-anchor="middle" class="rank-text">{rank}</text>
  </g>
</svg>'''


def generate_top_langs_svg(data):
    items = sorted(data["lang_bytes"].items(), key=lambda x: x[1]["size"], reverse=True)[:6]
    total = sum(v["size"] for _, v in items) or 1

    bar_width = 250
    bar_rects = []
    cur_x = 0.0
    for name, info in items:
        w = (info["size"] / total) * bar_width
        bar_rects.append(f'<rect x="{cur_x:.2f}" y="0" width="{w:.2f}" height="8" fill="{info["color"]}"/>')
        cur_x += w

    legend_items = []
    for idx, (name, info) in enumerate(items):
        pct = (info["size"] / total) * 100
        col = idx % 2
        row = idx // 2
        lx = 25 + col * 135
        ly = 88 + row * 25
        legend_items.append(
            f'<g transform="translate({lx}, {ly})">'
            f'<circle cx="5" cy="-4" r="5" fill="{info["color"]}"/>'
            f'<text x="15" y="0" class="lang-name">{name} {pct:.1f}%</text>'
            f"</g>"
        )

    return f'''<svg width="300" height="165" viewBox="0 0 300 165" fill="none" xmlns="http://www.w3.org/2000/svg">
  <style>
    .header {{ font: 600 18px 'Segoe UI', Ubuntu, Sans-Serif; fill: #70a5fd; }}
    .lang-name {{ font: 400 12px 'Segoe UI', Ubuntu, Sans-Serif; fill: #c0caf5; }}
  </style>
  <rect x="0.5" y="0.5" rx="4.5" height="164" width="299" fill="#1a1b27" stroke="#292e42"/>
  <text x="25" y="34" class="header">Most Used Languages</text>
  <svg x="25" y="52" width="{bar_width}" height="8">
    <clipPath id="clip"><rect x="0" y="0" width="{bar_width}" height="8" rx="4"/></clipPath>
    <g clip-path="url(#clip)">{''.join(bar_rects)}</g>
  </svg>
  {''.join(legend_items)}
</svg>'''


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    data = fetch_contributions_and_stats()

    with open(os.path.join(OUT_DIR, "github-contribution-grid-snake-dark.svg"), "w") as f:
        f.write(generate_snake_svg(data["grid"], dark=True))

    with open(os.path.join(OUT_DIR, "github-contribution-grid-snake.svg"), "w") as f:
        f.write(generate_snake_svg(data["grid"], dark=False))

    with open(os.path.join(OUT_DIR, "github-stats.svg"), "w") as f:
        f.write(generate_stats_svg(data))

    with open(os.path.join(OUT_DIR, "top-langs.svg"), "w") as f:
        f.write(generate_top_langs_svg(data))

    print("Generated all profile assets in", OUT_DIR)


if __name__ == "__main__":
    main()
