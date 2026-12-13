[![GitHub License](https://img.shields.io/github/license/drksci/gsq-sync)](https://github.com/drksci/gsq-sync/blob/main/LICENSE)
[![Supported Platforms](https://img.shields.io/badge/platform-macOS%20|%20Windows%20|%20Linux-blue)](https://github.com/drksci/gsq-sync/releases)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-yellow)](https://www.python.org/downloads/)
[![Latest Release](https://img.shields.io/github/v/release/drksci/gsq-sync?include_prereleases)](https://github.com/drksci/gsq-sync/releases)

# gsq-sync

<p align="center">
  <a href="https://drksci.com"><picture><source media="(prefers-color-scheme: dark)" srcset="https://drksci.com/badge/by-drksci-dark.svg"><img src="https://drksci.com/badge/by-drksci.svg" alt="by drksci" height="20"></picture></a>
</p>

A retro-flavoured CLI tool that mirrors the Queensland Geological Survey's open data catalogue to your disk. 104,806 geoscience reports, Textual TUI, live search, delta-sync, BibTeX sidecars, and all the vintage vibes.

**This tool is not affiliated with the Geological Survey of Queensland (GSQ).** It's a third-party mirror service for accessing publicly available open data.

---

## Quick start

### Option 1: Download (recommended)
Grab a pre-built binary from [Releases](https://github.com/drksci/gsq-sync/releases) (macOS arm64, Windows x64, Linux x64), copy it somewhere on your `PATH` or Desktop, and run it.

### Option 2: Via uv (if you have Python 3.11+)
```bash
uv tool install gsq-sync
gsq-sync
```

### Option 3: From source
```bash
git clone https://github.com/drksci/gsq-sync
cd gsq-sync
uv sync
uv run gsq-sync
```

First launch opens setup: pick a sync folder, and you're in. Welcome splash screen guaranteed to get at least one laugh.

---

## What it does

`gsq-sync` downloads the entire GSQ open data collection and keeps it in sync. No faff, no API keys, just data:

- **Full-text search** across 104k+ reports (Ctrl+F in your report type, or `?` for global search)
- **Live preview** — PDFs, Word docs (with embedded images), XML, JSON, hex dump fallback
- **Smart delta sync** — only re-downloads files that changed (size + ETag tracking)
- **Resume-friendly** — `.part` files and HTTP Range support; network hiccups won't wreck your day
- **Retro TUI** — Windows 95 synth sounds (toggle with `GSQ_SYNC_MUTE=1`), ASCII block-char progress bars, Eureka-flag splash screen, 365 random welcome MOTOs
- **Structured output** — `index.xlsx` with 3 tabs (reports, files, retrieval log), BibTeX sidecars per report, `.meta.json` for every download
- **Auto-update** — checks GitHub Releases on startup; grabs new versions without bothering you

---

## Layout on disk

```
{sync_root}/
├── index.xlsx                            # searchable report index + retrieval log
├── .gsqsync/
│   ├── store.db                          # local sqlite cache
│   ├── stats.json                        # lifetime sync stats
│   └── debug.log                         # rotates daily
├── queensland-government-mining-journal/
│   └── {report-id}/
│       ├── {filename}.pdf
│       ├── {report-id}.bibtex.txt
│       └── .meta.json                    # size, ETag, download date
└── reports/
    └── {report-id}/...
```

---

## Key bindings

| Key | Action |
|-----|--------|
| `↑` `↓` | Navigate list |
| `F` | Follow selected report type |
| `S` | Start/resume sync |
| `/` | Search in current type |
| `?` | Search all reports |
| `Enter` | Preview selected report |
| `Tab` | Full-screen preview mode |
| `R` | Rescan for new reports |
| `U` | Check for app updates |
| `Q` | Quit |

---

## Config & environment

Config lives in your OS app-data folder:

- **macOS**: `~/Library/Application Support/gsq-sync/`
- **Windows**: `%APPDATA%\gsq-sync\`
- **Linux**: `~/.local/share/gsq-sync/`

Files: `config.json` (sync root, followed types, filters, concurrency) and `stats.json` (lifetime totals).

Override behaviour with environment variables:

```bash
GSQ_SYNC_MUTE=1              # disable Win95 sound effects
GSQ_SYNC_DEBUG=1             # verbose logging to console
GSQ_SYNC_REPO=owner/repo     # custom GitHub repo for updates
```

---

## Screenshots

Here's what the TUI looks like:

**Splash screen & main menu:**
```
╔════════════════════════════════════════╗
║   .-""""""""""-.                       ║
║  /              \      gsq-sync        ║
║ |  🏆 EUREKA 🏆  |                     ║
║  \              /     v1.2.0           ║
║   `.'"""""""""".'                      ║
║                                        ║
║ Q u e e n s l a n d   G e o s c i e   ║
║                                        ║
║ 104,806 open geoscience reports        ║
║                                        ║
║ [ > ] Follow a type  [ S ] Start sync  ║
║ [ / ] Search  [ ? ] Search all  [ Q ]  ║
╚════════════════════════════════════════╝
```

**Report list with search:**
```
queensland-government-mining-journal
  Search: mineral /
  
  ▶ mineral-resources-commentary-2023      ∙ 3 files
    > mineral-potential-map-v2              ∙ 1 file
      mining-lease-holdings                 ∙ 47 files
  
  ⬇ 2.3 GB / 104,806 reports
```

**Live preview (PDF text excerpt):**
```
minerals-of-qld-2024.pdf
─────────────────────────────────────
Queensland's Key Mineral Deposits

Australia is blessed with abundant mineral
resources, and Queensland leads the nation...
[Enter for full screen] [ESC to close]
```

---

## Troubleshooting

**Q: App says "pdftotext not found" when previewing PDFs.**  
A: Install Poppler on your system:
- **macOS**: `brew install poppler`
- **Windows**: Download from [poppler-windows](https://github.com/oschwartz10612/poppler-windows/releases/)
- **Linux**: `sudo apt install poppler-utils` (Ubuntu/Debian) or equivalent

**Q: "Permission denied" when syncing to a folder.**  
A: The sync folder needs read/write access. Check you've got permissions on the parent directory, or pick a different folder in setup.

**Q: Auto-update check is failing.**  
A: Your network might be blocking GitHub. Check your firewall/proxy settings. You can manually download the latest release from [GitHub Releases](https://github.com/drksci/gsq-sync/releases).

**Q: How much disk space do I need?**  
A: The full GSQ catalogue (all 104k reports, all formats) is roughly **80–120 GB** depending on what types you follow. You don't have to sync everything — the app lets you pick which report types to mirror. A single type is typically 200 MB–5 GB.

---

## Developing

### Stack
- **Python** 3.11+
- **Textual** — TUI framework
- **httpx** — async HTTP
- **aiosqlite** — async local cache
- **xlsxwriter** — index spreadsheet
- **PyInstaller** — cross-platform binary builds
- **uv** — dependency management

### Run tests
```bash
uv run pytest
```

### Regenerate assets (icon, sounds)
```bash
uv run python scripts/gen_icon.py
uv run python scripts/gen_sounds.py
```

### Build a single-file binary
```bash
uv run pyinstaller pyinstaller.spec
# Output: dist/gsq-sync (or .exe on Windows)
```

### CI
Push a tag like `v1.2.3` to trigger `.github/workflows/release.yml`, which builds and publishes macOS arm64 + Windows x64 binaries.

---

## Data & licensing

Report data is sourced from the [Queensland Geological Survey open data portal](https://geoscience.data.qld.gov.au) and is published under the **Creative Commons Attribution 4.0 International (CC-BY 4.0)** licence (or equivalent). Always refer to GSQ's official terms for the most current licensing details.

---

by [d/rksci](https://drksci.com) · [GitHub](https://github.com/drksci/gsq-sync)

## Support

gsq-sync keeps 104,806 geoscience reports a keystroke away. The goal is keeping the mirror in step as the catalogue changes, and keeping the splash screen funny. Shout a beer to keep both going.

<p><a href="https://ko-fi.com/Z6F22BJVPR"><picture><source media="(prefers-color-scheme: dark)" srcset="https://drksci.com/badge/shout-a-beer-dark.svg"><img src="https://drksci.com/badge/shout-a-beer.svg" alt="Shout a beer on Ko-fi" height="20"></picture></a></p>
