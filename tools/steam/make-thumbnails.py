#!/usr/bin/env python3
"""Render 1280x720 YouTube thumbnails and the branded trailer poster into docs/img/."""

from __future__ import annotations

import argparse
import base64
import os
import shutil
import subprocess
import tempfile
from pathlib import Path


def repo_root() -> Path:
    return Path(__file__).resolve().parent.parent.parent


def data_uri(path: Path, mime: str) -> str:
    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def build_svgs(root: Path) -> list[tuple[str, str]]:
    mascot = data_uri(root / "packaging/steam/assets/src/mascot.svg", "image/svg+xml")
    logo_png = data_uri(
        root / "packaging/steam/assets/library-logo-1280x720.png", "image/png"
    )
    fjord_img = data_uri(
        root / "docs/img/shots/showcase/fjord-shelf-ride.png", "image/png"
    )
    harbour_img = data_uri(
        root / "docs/img/shots/showcase/harbour-crit-ride.png", "image/png"
    )
    jungle_img = data_uri(
        root / "docs/img/shots/showcase/jungle-temple-run.png", "image/png"
    )
    together_img = data_uri(
        root / "docs/img/shots/showcase/ride-together.png", "image/png"
    )
    pr_img = data_uri(
        root / "docs/img/shots/showcase/pr-celebration.png", "image/png"
    )

    worlds_split = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720" width="1280" height="720">
  <defs>
    <clipPath id="panelL"><polygon points="0,0 475,0 365,720 0,720"/></clipPath>
    <clipPath id="panelC"><polygon points="487,0 915,0 805,720 377,720"/></clipPath>
    <clipPath id="panelR"><polygon points="927,0 1280,0 1280,720 817,720"/></clipPath>
    <linearGradient id="topScrim" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#060D1A" stop-opacity="0.90"/>
      <stop offset="58%" stop-color="#060D1A" stop-opacity="0.48"/>
      <stop offset="100%" stop-color="#060D1A" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="botScrim" x1="0" y1="1" x2="0" y2="0">
      <stop offset="0%" stop-color="#060D1A" stop-opacity="0.92"/>
      <stop offset="55%" stop-color="#060D1A" stop-opacity="0.42"/>
      <stop offset="100%" stop-color="#060D1A" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="goldPill" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#FFD85E"/>
      <stop offset="100%" stop-color="#F59E0B"/>
    </linearGradient>
  </defs>

  <rect width="1280" height="720" fill="#0B1324"/>

  <g clip-path="url(#panelL)">
    <image href="{fjord_img}" x="-390" y="-12" width="1280" height="800" preserveAspectRatio="xMidYMid slice"/>
  </g>
  <g clip-path="url(#panelC)">
    <image href="{harbour_img}" x="0" y="-16" width="1280" height="800" preserveAspectRatio="xMidYMid slice"/>
  </g>
  <g clip-path="url(#panelR)">
    <image href="{jungle_img}" x="400" y="-12" width="1280" height="800" preserveAspectRatio="xMidYMid slice"/>
  </g>

  <line x1="481" y1="-10" x2="371" y2="730" stroke="#0B1324" stroke-width="16"/>
  <line x1="481" y1="-10" x2="371" y2="730" stroke="#FFFFFF" stroke-width="5" opacity="0.95"/>
  <line x1="921" y1="-10" x2="811" y2="730" stroke="#0B1324" stroke-width="16"/>
  <line x1="921" y1="-10" x2="811" y2="730" stroke="#FFFFFF" stroke-width="5" opacity="0.95"/>

  <rect x="0" y="0" width="1280" height="295" fill="url(#topScrim)"/>
  <rect x="0" y="470" width="1280" height="250" fill="url(#botScrim)"/>

  <image href="{logo_png}" x="250" y="-70" width="780" height="439"/>

  <g font-family="Barlow Semi Condensed" font-weight="700">
    <rect x="52" y="544" width="430" height="66" rx="12" fill="url(#goldPill)" stroke="#091120" stroke-width="4"/>
    <text x="267" y="591" font-size="42" letter-spacing="1.5" fill="#091120" text-anchor="middle">FREE &amp; OPEN SOURCE</text>

    <rect x="52" y="622" width="548" height="48" rx="10" fill="#091224" fill-opacity="0.90" stroke="#55B0FF" stroke-width="2.5"/>
    <text x="326" y="655" font-size="27" letter-spacing="1.4" fill="#F8FAFC" text-anchor="middle">SMART TRAINERS  ·  14 WORLDS  ·  $0/MO</text>
  </g>
</svg>
"""

    peloton_hero = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720" width="1280" height="720">
  <defs>
    <linearGradient id="leftScrim" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#071020" stop-opacity="0.94"/>
      <stop offset="40%" stop-color="#071020" stop-opacity="0.82"/>
      <stop offset="66%" stop-color="#071020" stop-opacity="0.22"/>
      <stop offset="84%" stop-color="#071020" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="wordBlue" x1="0" y1="0" x2="0.25" y2="1">
      <stop offset="0%" stop-color="#A8E1FF"/>
      <stop offset="48%" stop-color="#55B0FF"/>
      <stop offset="100%" stop-color="#2A74C8"/>
    </linearGradient>
    <linearGradient id="wordGold" x1="0" y1="0" x2="0.25" y2="1">
      <stop offset="0%" stop-color="#FFD35C"/>
      <stop offset="50%" stop-color="#F58A24"/>
      <stop offset="100%" stop-color="#D45314"/>
    </linearGradient>
    <linearGradient id="accentBar" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#55B0FF"/>
      <stop offset="100%" stop-color="#FFD35C"/>
    </linearGradient>
  </defs>

  <image href="{together_img}" x="90" y="-12" width="1420" height="800" preserveAspectRatio="xMidYMid slice"/>
  <rect width="1280" height="720" fill="url(#leftScrim)"/>

  <image href="{mascot}" x="46" y="42" width="146" height="146"/>
  <g transform="translate(212, 112) skewX(-9) translate(-212, -112)" font-family="Barlow Semi Condensed" font-weight="700">
    <text x="212" y="112" font-size="70" letter-spacing="1" stroke="#0B1220" stroke-width="11" paint-order="stroke" stroke-linejoin="round" fill="url(#wordBlue)">Penguin</text>
    <text x="212" y="176" font-size="70" letter-spacing="1" stroke="#0B1220" stroke-width="11" paint-order="stroke" stroke-linejoin="round" fill="url(#wordGold)">Pass</text>
  </g>

  <rect x="52" y="218" width="445" height="6" rx="3" fill="url(#accentBar)"/>

  <g font-family="Barlow Semi Condensed" font-weight="700">
    <text x="50" y="346" font-size="136" letter-spacing="1" fill="#060B15" opacity="0.72" transform="translate(5 7)">FREE</text>
    <text x="50" y="346" font-size="136" letter-spacing="1" stroke="#091120" stroke-width="14" paint-order="stroke" stroke-linejoin="round" fill="#FFD35C">FREE</text>

    <text x="52" y="446" font-size="86" letter-spacing="1" fill="#060B15" opacity="0.72" transform="translate(4 6)">INDOOR</text>
    <text x="52" y="446" font-size="86" letter-spacing="1" stroke="#091120" stroke-width="12" paint-order="stroke" stroke-linejoin="round" fill="#FFFFFF">INDOOR</text>

    <text x="52" y="534" font-size="86" letter-spacing="1" fill="#060B15" opacity="0.72" transform="translate(4 6)">CYCLING</text>
    <text x="52" y="534" font-size="86" letter-spacing="1" stroke="#091120" stroke-width="12" paint-order="stroke" stroke-linejoin="round" fill="#FFFFFF">CYCLING</text>

    <rect x="52" y="578" width="490" height="58" rx="11" fill="#0B162C" fill-opacity="0.92" stroke="#55B0FF" stroke-width="3"/>
    <text x="297" y="618" font-size="30" letter-spacing="1.2" fill="#E2EEFF" text-anchor="middle">SMART TRAINERS  ·  NO SUBSCRIPTION</text>
  </g>
</svg>
"""

    pr_action = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720" width="1280" height="720">
  <defs>
    <radialGradient id="topLeftGlow" cx="0.22" cy="0.18" r="0.58">
      <stop offset="0%" stop-color="#060E1D" stop-opacity="0.88"/>
      <stop offset="65%" stop-color="#060E1D" stop-opacity="0.40"/>
      <stop offset="100%" stop-color="#060E1D" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="botLeftScrim" x1="0" y1="1" x2="0.45" y2="0.35">
      <stop offset="0%" stop-color="#060D1A" stop-opacity="0.95"/>
      <stop offset="58%" stop-color="#060D1A" stop-opacity="0.62"/>
      <stop offset="100%" stop-color="#060D1A" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="goldBadge" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#FFE066"/>
      <stop offset="100%" stop-color="#F59E0B"/>
    </linearGradient>
  </defs>

  <image href="{pr_img}" x="-40" y="-20" width="1390" height="868" preserveAspectRatio="xMidYMid slice"/>
  <rect width="1280" height="720" fill="url(#topLeftGlow)"/>
  <rect width="1280" height="720" fill="url(#botLeftScrim)"/>

  <image href="{logo_png}" x="18" y="-62" width="620" height="349"/>

  <g font-family="Barlow Semi Condensed" font-weight="700">
    <g transform="translate(54, 434) skewX(-7) translate(-54, -434)">
      <rect x="54" y="424" width="236" height="94" rx="14" fill="url(#goldBadge)" stroke="#091120" stroke-width="6"/>
      <text x="172" y="497" font-size="76" letter-spacing="1" fill="#091120" text-anchor="middle">$0 / MO</text>
    </g>

    <text x="54" y="596" font-size="74" letter-spacing="1" fill="#060B15" opacity="0.78" transform="translate(4 6)">REAL CLIMBS. REAL POWER.</text>
    <text x="54" y="596" font-size="74" letter-spacing="1" stroke="#091120" stroke-width="11" paint-order="stroke" stroke-linejoin="round" fill="#FFFFFF">REAL CLIMBS. REAL POWER.</text>

    <rect x="54" y="618" width="546" height="48" rx="10" fill="#091224" fill-opacity="0.90" stroke="#93C5FD" stroke-width="2.5"/>
    <text x="327" y="651" font-size="25" letter-spacing="1.6" fill="#BFDBFE" text-anchor="middle">LINUX  ·  STEAM DECK  ·  WINDOWS  ·  MACOS</text>
  </g>
</svg>
"""

    return [
        ("trailer-thumb-worlds-split", worlds_split),
        ("trailer-thumb-peloton-hero", peloton_hero),
        ("trailer-thumb-pr-action", pr_action),
    ]


def main() -> None:
    root = repo_root()
    parser = argparse.ArgumentParser(
        description="Render 1280x720 YouTube thumbnails and trailer-poster.jpg."
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=root / "docs/img",
        help="Directory for trailer-thumb-*.jpg",
    )
    parser.add_argument(
        "--poster",
        type=Path,
        default=root / "docs/img/trailer-poster.jpg",
        help="Destination path for the branded trailer poster JPG",
    )
    parser.add_argument(
        "--poster-variant",
        default="trailer-thumb-worlds-split",
        help="Thumbnail stem to copy to --poster",
    )
    args = parser.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    args.poster.parent.mkdir(parents=True, exist_ok=True)

    env = os.environ.copy()
    env["FONTCONFIG_FILE"] = str(root / "docs/img/ui/fonts.conf")

    rendered: dict[str, Path] = {}
    with tempfile.TemporaryDirectory(prefix="pp-thumbs-") as tmp:
        tmp_dir = Path(tmp)
        for stem, svg in build_svgs(root):
            svg_path = tmp_dir / f"{stem}.svg"
            png_path = tmp_dir / f"{stem}.png"
            jpg_path = args.out_dir / f"{stem}.jpg"
            svg_path.write_text(svg, encoding="utf-8")
            subprocess.run(
                ["rsvg-convert", "-w", "1280", "-h", "720", "-o", str(png_path), str(svg_path)],
                check=True,
                env=env,
            )
            subprocess.run(
                [
                    "ffmpeg",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-y",
                    "-i",
                    str(png_path),
                    "-q:v",
                    "2",
                    str(jpg_path),
                ],
                check=True,
            )
            rendered[stem] = jpg_path
            print(f"wrote {jpg_path} ({jpg_path.stat().st_size // 1024} KB)")

    chosen = rendered.get(args.poster_variant)
    if chosen is None:
        raise SystemExit(
            f"unknown --poster-variant {args.poster_variant!r}; "
            f"choose one of {', '.join(rendered)}"
        )
    shutil.copyfile(chosen, args.poster)
    print(f"poster: {args.poster} (from {chosen.name})")


if __name__ == "__main__":
    main()
