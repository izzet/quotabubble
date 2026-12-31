# Scripts

## Marketing images and video

Rebuild everything, or name the parts you want:

```sh
uv run python scripts/make_assets.py
uv run python scripts/make_assets.py demo social
```

| Target | Writes | Used for |
|---|---|---|
| `screenshots` | `assets/` and `website/public/`: `screenshot-compact.png`, `screenshot-expanded.png` | README, website |
| `social` | `assets/og.png`, `website/public/og.png` (1200x630) | link previews |
| | `build/social/square.png` (1080x1080), `github-preview.png` (1280x640) | posts, the repository's social preview (upload by hand) |
| `store` | `build/store-screenshots/`: four 1920x1080 images and `captions.txt` | Microsoft Store listing (upload by hand) |
| `demo` | `website/public/demo.mp4`, `website/public/demo-poster.png`, `assets/demo.gif` | website, README |

Rebuild after a change to how the bubble or the Settings dialog looks.

For Store images without the text labels:

```sh
uv run python scripts/make_store_screenshots.py --plain
```

- Render on Windows. The layouts use Segoe UI, so other systems give different text.
- `demo` needs `ffmpeg` on PATH.
- All usage figures are made up. Shared sample data is in `media_common.py`; the demo's
  time-lapse, timing and captions are at the top of `make_demo.py`.
- The demo's captions state figures ("about an hour left"). Check them after changing its data;
  `tests/scripts/test_media.py` covers the main ones.

## Other scripts

- `make_icon.py`: the app icons, run by the release build.
- `generate_design_assets.py`: code generated from `design-tokens.json`.
- `build_msix.py`, `update_winget.py`: packaging.
- `check_pr_title.py`: the pull request title check.
