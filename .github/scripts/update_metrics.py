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
        bg_top = "#101015"
        bg_bot = "#09090d"
        stroke = "#24242c"
        rim = "#ffffff"
        rim_op = "0.24"
        label_col = "#8e8e98"
        value_col = "#f5f5f7"
        sub_col = "#6e6e78"
        dot_col = "#f5f5f7"
        dot_op = "0.35"
    else:
        bg_top = "#ffffff"
        bg_bot = "#f3f3f7"
        stroke = "#d8d8e2"
        rim = "#09090b"
        rim_op = "0.08"
        label_col = "#52525b"
        value_col = "#09090b"
        sub_col = "#71717a"
        dot_col = "#09090b"
        dot_op = "0.28"

    card_xml: list[str] = []
    width = 232
    height = 100
    gap = 24
    y = 10
    for idx, (label, value, subtitle) in enumerate(cards):
        x = idx * (width + gap)
        cx = x + width - 20
        cy = y + 20
        card_xml.append(
            f'  <g>\n'
            f'    <rect x="{x + 0.5}" y="{y + 0.5}" width="{width - 1}" height="{height - 1}" rx="14" fill="url(#card-bg)" stroke="{stroke}" stroke-width="1"/>\n'
            f'    <line x1="{x + 18}" y1="{y + 1}" x2="{x + width - 18}" y2="{y + 1}" stroke="{rim}" stroke-opacity="{rim_op}" stroke-width="1"/>\n'
            f'    <circle cx="{cx}" cy="{cy}" r="2.2" fill="{dot_col}" fill-opacity="{dot_op}"/>\n'
            f'    <text x="{x + 20}" y="{y + 25}" class="mono" font-size="10" font-weight="600" letter-spacing="1.2" fill="{label_col}">{escape(label)}</text>\n'
            f'    <text x="{x + 20}" y="{y + 62}" class="sans" font-size="31" font-weight="700" letter-spacing="-0.8" fill="{value_col}">{escape(value)}</text>\n'
            f'    <text x="{x + 20}" y="{y + 84}" class="mono" font-size="10.5" font-weight="400" fill="{sub_col}">{escape(subtitle)}</text>\n'
            f'  </g>'
        )

    summary = " | ".join(f"{label}: {value}" for label, value, _ in cards)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="120" viewBox="0 0 1000 120" role="img" aria-label="{escape(summary)}">\n'
        f'  <defs>\n'
        f'    <linearGradient id="card-bg" x1="0%" y1="0%" x2="0%" y2="100%">\n'
        f'      <stop offset="0%" stop-color="{bg_top}"/>\n'
        f'      <stop offset="100%" stop-color="{bg_bot}"/>\n'
        f'    </linearGradient>\n'
        f'    <style>\n'
        f"      .sans {{ font-family: 'Segoe UI', -apple-system, BlinkMacSystemFont, 'Inter', Helvetica, Arial, sans-serif; }}\n"
        f"      .mono {{ font-family: 'JetBrains Mono', 'SFMono-Regular', Consolas, Menlo, monospace; }}\n"
        f'    </style>\n'
        f'  </defs>\n'
        + "\n".join(card_xml)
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
