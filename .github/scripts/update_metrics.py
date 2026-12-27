import json
import math
import os
import pathlib
import time
import urllib.error
import urllib.request

from PIL import Image, ImageDraw, ImageFont

USERNAME = "HM-dev3"
API_BASE = "https://api.github.com"
REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
TEMPLATES_DIR = REPO_ROOT / ".github" / "templates"
FONTS_DIR = TEMPLATES_DIR / "fonts"
OUT_DIR = REPO_ROOT / "assets"

WIDTH = 1200
HEIGHT = 236
SS = 2  # 2x supersampling for razor-sharp anti-aliased typography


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


def draw_tracked_centered(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    text: str,
    font: ImageFont.FreeTypeFont,
    tracking: float,
    fill: tuple[int, int, int, int],
) -> None:
    advances = [font.getlength(ch) for ch in text]
    total_w = sum(advances) + tracking * max(0, len(text) - 1)
    x = cx - total_w / 2.0
    for ch, adv in zip(text, advances):
        draw.text((x, cy), ch, font=font, fill=fill, anchor="lm")
        x += adv + tracking


def blend_rgb(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    return (
        int(round(a[0] + (b[0] - a[0]) * t)),
        int(round(a[1] + (b[1] - a[1]) * t)),
        int(round(a[2] + (b[2] - a[2]) * t)),
    )


def render_animated_metrics(
    cards: list[tuple[str, str, str]],
    template_path: pathlib.Path,
    out_path: pathlib.Path,
    dark: bool,
) -> None:
    font_label = ImageFont.truetype(str(FONTS_DIR / "JetBrainsMono-SemiBold.ttf"), 10 * SS)
    font_value = ImageFont.truetype(str(FONTS_DIR / "Inter-Bold.ttf"), 37 * SS)
    font_sub = ImageFont.truetype(str(FONTS_DIR / "JetBrainsMono-Regular.ttf"), 11 * SS)

    if dark:
        label_base = (132, 156, 184)
        label_hi = (214, 241, 255)
        value_base = (228, 236, 246)
        value_hi = (255, 255, 255)
        sub_base = (118, 134, 152)
        sub_hi = (158, 178, 200)
    else:
        label_base = (68, 86, 108)
        label_hi = (45, 94, 136)
        value_base = (13, 17, 23)
        value_hi = (13, 28, 48)
        sub_base = (96, 110, 128)
        sub_hi = (55, 88, 122)

    base_img = Image.open(template_path)
    n_frames = getattr(base_img, "n_frames", 1)
    durations: list[int] = []
    out_frames: list[Image.Image] = []

    for f in range(n_frames):
        base_img.seek(f)
        frame_rgba = base_img.convert("RGBA")
        if frame_rgba.size != (WIDTH, HEIGHT):
            frame_rgba = frame_rgba.resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS)
        dur = int(base_img.info.get("duration", 42)) or 42
        durations.append(dur)

        phase = (f / max(1, n_frames)) * math.tau
        overlay = Image.new("RGBA", (WIDTH * SS, HEIGHT * SS), (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)

        for idx, (label, value, subtitle) in enumerate(cards):
            cx = (idx * 300 + 150) * SS
            wp = phase - idx * 0.85
            glow = 0.5 + 0.5 * math.cos(wp)
            dy = 2.0 * math.sin(wp) * SS

            lc = (*blend_rgb(label_base, label_hi, glow), 255)
            vc = (*blend_rgb(value_base, value_hi, glow), 255)
            sc = (*blend_rgb(sub_base, sub_hi, glow), 255)

            draw_tracked_centered(draw, cx, 139 * SS + dy, label, font_label, 1.55 * SS, lc)
            draw.text((cx, 176 * SS + dy), value, font=font_value, fill=vc, anchor="mm")
            draw_tracked_centered(draw, cx, 209 * SS + dy, subtitle, font_sub, 0.25 * SS, sc)

        overlay_1x = overlay.resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS)
        composited = Image.alpha_composite(frame_rgba, overlay_1x).convert("RGB")
        out_frames.append(composited)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    quality = 80
    while quality >= 68:
        out_frames[0].save(
            out_path,
            format="WEBP",
            save_all=True,
            append_images=out_frames[1:],
            duration=durations,
            loop=0,
            quality=quality,
            method=4,
        )
        size_mb = out_path.stat().st_size / (1024 * 1024)
        print(f"wrote {out_path.name}: {n_frames} frames, {size_mb:.2f} MB (q={quality})")
        if size_mb <= 2.8:
            break
        quality -= 6


def main() -> None:
    t0 = time.monotonic()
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

    render_animated_metrics(cards, TEMPLATES_DIR / "metrics-base-dark.webp", OUT_DIR / "metrics-dark.webp", dark=True)
    render_animated_metrics(cards, TEMPLATES_DIR / "metrics-base-light.webp", OUT_DIR / "metrics-light.webp", dark=False)
    print(f"stars={total_stars} downloads={total_downloads} followers={followers} products={product_count} elapsed={time.monotonic() - t0:.1f}s")


if __name__ == "__main__":
    main()
