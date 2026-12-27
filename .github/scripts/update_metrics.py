import json
import os
import pathlib
import urllib.error
import urllib.request
from xml.sax.saxutils import escape

USERNAME = "HM-dev3"
API_BASE = "https://api.github.com"
OUT_DIR = pathlib.Path(__file__).resolve().parents[2] / "assets"


def fetch_json(url: str, token: str | None) -> object:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"{USERNAME}-profile-metrics",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_paginated(url: str, token: str | None) -> list[dict]:
    items: list[dict] = []
    page = 1
    sep = "&" if "?" in url else "?"
    while True:
        chunk = fetch_json(f"{url}{sep}per_page=100&page={page}", token)
        if not isinstance(chunk, list) or not chunk:
            break
        items.extend(chunk)
        if len(chunk) < 100:
            break
        page += 1
    return items


def format_metric(value: int, suffix_under_1k: str = "") -> str:
    if value >= 1_000_000:
        formatted = f"{value / 1_000_000:.1f}".rstrip("0").rstrip(".")
        return f"{formatted}M+"
    if value >= 1_000:
        formatted = f"{value / 1_000:.1f}".rstrip("0").rstrip(".")
        return f"{formatted}K+"
    return f"{value}{suffix_under_1k}"


def render_svg(cards: list[tuple[str, str, str]], dark: bool) -> str:
    if dark:
        label_col = "#8ea3bc"
        value_col = "#f4f7fb"
        sub_col = "#7a8b9f"
        star_col = "#d6f1ff"
        div_col = "#d6f1ff"
        div_op = "0.18"
    else:
        label_col = "#475569"
        value_col = "#0d1117"
        sub_col = "#64748b"
        star_col = "#2d5e88"
        div_col = "#0d1117"
        div_op = "0.14"

    col_w = 250
    col_xml: list[str] = []

    for idx, (label, value, subtitle) in enumerate(cards):
        cx = idx * col_w + col_w / 2
        if idx > 0:
            dx = idx * col_w
            col_xml.append(
                f'  <rect x="{dx - 0.5}" y="22" width="1" height="52" fill="url(#vdiv)" fill-opacity="{div_op}"/>'
            )

        # Small crisp accent 4-point star next to column label (centered row approximation)
        star_x = cx - 84
        star_y = 24
        star_pts = (
            f"{star_x:.1f},{star_y - 4.0:.1f} {star_x + 1.1:.1f},{star_y - 1.1:.1f} "
            f"{star_x + 4.0:.1f},{star_y:.1f} {star_x + 1.1:.1f},{star_y + 1.1:.1f} "
            f"{star_x:.1f},{star_y + 4.0:.1f} {star_x - 1.1:.1f},{star_y + 1.1:.1f} "
            f"{star_x - 4.0:.1f},{star_y:.1f} {star_x - 1.1:.1f},{star_y - 1.1:.1f}"
        )
        col_xml.append(
            f'  <g>\n'
            f'    <text x="{cx:.1f}" y="27" text-anchor="middle" class="mono" font-size="9.5" font-weight="600" letter-spacing="1.4" fill="{label_col}">{escape(label)}</text>\n'
            f'    <text x="{cx:.1f}" y="62" text-anchor="middle" class="sans" font-size="34" font-weight="700" letter-spacing="-1" fill="{value_col}">{escape(value)}</text>\n'
            f'    <text x="{cx:.1f}" y="82" text-anchor="middle" class="mono" font-size="10" font-weight="400" fill="{sub_col}">{escape(subtitle)}</text>\n'
            f'  </g>'
        )

    summary = " | ".join(f"{label}: {value}" for label, value, _ in cards)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="96" viewBox="0 0 1000 96" role="img" aria-label="{escape(summary)}">\n'
        f'  <defs>\n'
        f'    <linearGradient id="vdiv" x1="0" y1="0" x2="0" y2="1">\n'
        f'      <stop offset="0%" stop-color="{div_col}" stop-opacity="0"/>\n'
        f'      <stop offset="50%" stop-color="{div_col}" stop-opacity="1"/>\n'
        f'      <stop offset="100%" stop-color="{div_col}" stop-opacity="0"/>\n'
        f'    </linearGradient>\n'
        f'    <style>\n'
        f"      .sans {{ font-family: 'Inter', 'Segoe UI', -apple-system, BlinkMacSystemFont, Helvetica, Arial, sans-serif; font-variant-numeric: tabular-nums; }}\n"
        f"      .mono {{ font-family: 'JetBrains Mono', 'SFMono-Regular', Consolas, Menlo, monospace; }}\n"
        f'    </style>\n'
        f'  </defs>\n'
        + "\n".join(col_xml)
        + "\n</svg>\n"
    )


def main() -> None:
    token = os.environ.get("GITHUB_TOKEN") or None
    user = fetch_json(f"{API_BASE}/users/{USERNAME}", token)
    repos = fetch_paginated(f"{API_BASE}/users/{USERNAME}/repos", token)

    public_products = [
        repo
        for repo in repos
        if not repo.get("private")
        and not repo.get("fork")
        and repo.get("name", "").lower() != USERNAME.lower()
    ]

    total_stars = sum(int(repo.get("stargazers_count", 0)) for repo in public_products)
    total_downloads = 0
    for repo in public_products:
        name = repo["name"]
        try:
            releases = fetch_paginated(f"{API_BASE}/repos/{USERNAME}/{name}/releases", token)
        except urllib.error.HTTPError:
            continue
        for rel in releases:
            for asset in rel.get("assets", []):
                total_downloads += int(asset.get("download_count", 0))

    followers = int(user.get("followers", 0)) if isinstance(user, dict) else 0
    product_count = len(public_products)

    cards = [
        ("TOTAL STARS", format_metric(total_stars), f"Across {product_count} public repos"),
        ("RELEASE DOWNLOADS", format_metric(total_downloads), "Verified release assets"),
        ("GITHUB FOLLOWERS", format_metric(followers), "Developers & users"),
        ("SHIPPED PRODUCTS", str(product_count), "Android · Win · Linux · Web"),
    ]

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "metrics-dark.svg").write_text(render_svg(cards, dark=True), encoding="utf-8")
    (OUT_DIR / "metrics-light.svg").write_text(render_svg(cards, dark=False), encoding="utf-8")
    print(f"stars={total_stars} downloads={total_downloads} followers={followers} products={product_count}")


if __name__ == "__main__":
    main()
