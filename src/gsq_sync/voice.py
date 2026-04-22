"""User-facing copy for every visible string in the app.

One place. One voice. If a string is shown to the user, it comes from here.
"""

from __future__ import annotations

import random as _random
from typing import Any

# ── Button labels (deterministic — same button = same words) ──────────────────
BUTTONS = {
    "start":           "Sync now",
    "pause":           "Pause",
    "resume":          "Resume",
    "cancel":          "Cancel",
    "confirm":         "Continue",
    "quit":            "Quit",
    "quit_confirm":    "Quit now",
    "rescan":          "Refresh",
    "follow":          "Follow",
    "unfollow":        "Unfollow",
    "browse":          "Browse",
    "retry":           "Try again",
    "skip":            "Skip",
    "proceed_anyway":  "Continue anyway",
    "delete":          "Delete",
    "delete_confirm":  "Delete now",
    "ok":              "OK",
    "details":         "Tell me more",
    "close":           "Close",
}

# ── Dialog titles ─────────────────────────────────────────────────────────────
TITLES = {
    "preflight":       "Preflight check",
    "insufficient":    "Not enough space",
    "quit_mid_sync":   "Quit while syncing?",
    "delete_reports":  "Delete downloaded reports?",
    "overwrite":       "Replace existing file?",
    "error":           "Something went wrong",
    "warning":         "Heads up",
    "success":         "All set",
    "nothing_new":     "Nothing new to download",
    "offline":         "Catalogue unavailable",
    "first_run":       "Welcome to gsq-sync",
}

# ── Error wrappers (pool — random pick for variety) ───────────────────────────
ERRORS = {
    "network_down": [
        "The network is unavailable. Check your connection and try again.",
        "Couldn't reach the catalogue service. Verify the connection and retry.",
        "The connection dropped before the request completed.",
        "No response from CKAN. Try again in a moment.",
    ],
    "ckan_api_error": [
        "CKAN returned an API error: {detail}",
        "The catalogue API responded with an error: {detail}",
        "The server returned status {status}. Please try again shortly.",
        "The GSQ catalogue couldn't complete that request: {detail}",
    ],
    "download_failed": [
        "Download failed for {name}. Retrying.",
        "Couldn't download {name}: {detail}. Putting it back in the queue.",
        "That file didn't complete cleanly: {name} ({detail})",
        "{name} failed to download. Trying again.",
    ],
    "disk_full": [
        "Not enough free disk space: {free} available, {need} required.",
        "The target drive is low on space. Only {free} remaining.",
        "Storage is nearly full. Free up some space and try again.",
        "There isn't enough room for this download set.",
    ],
    "permission_denied": [
        "You don't have permission to write to {path}.",
        "The OS denied access to {path}. Check folder permissions.",
        "Can't write to {path}. Choose another location or update permissions.",
    ],
    "file_corrupt": [
        "{name} appears to be corrupted. Downloading it again.",
        "Checksum mismatch for {name}. Retrying.",
        "{name} didn't validate cleanly, so it's been queued for a fresh download.",
    ],
    "rate_limited": [
        "CKAN asked us to slow down. Waiting {seconds}s.",
        "Rate limited by the catalogue. Pausing for {seconds}s.",
        "Request throttled. Retrying in {seconds}s.",
    ],
    "timeout": [
        "{name} took too long to respond.",
        "Timed out while downloading {name}.",
        "{name} exceeded the timeout window. Try again later.",
    ],
    "auth_failed": [
        "Authentication failed for the catalogue request.",
        "Those credentials weren't accepted. Check the API key and try again.",
    ],
    "unknown": [
        "Unexpected error: {detail}",
        "Something unexpected happened: {detail}",
        "That didn't complete successfully: {detail}",
    ],
}

# ── Warnings ──────────────────────────────────────────────────────────────────
WARNINGS = {
    "low_disk":        "Free space is getting low: {free} remaining.",
    "slow_network":    "The connection is slow right now, so this may take a while.",
    "partial_scan":    "The refresh only completed partially. Retry when you're ready.",
    "stale_metadata":  "Catalogue metadata is {age} old. A refresh is recommended.",
    "many_errors":     "There have been {n} recent errors. It may be worth checking the logs.",
    "unsaved_changes": "There are unfinished changes here. Finish those first?",
}

# ── Confirm prompts (body text — titles come from TITLES) ─────────────────────
CONFIRMS = {
    "start_sync":
        "About to download {files} files · {size} total.\n"
        "Estimated time: {eta} · destination: {path}.\n"
        "Continue?",
    "insufficient_disk":
        "Need {need}, but only {free} is available.\n"
        "That leaves a shortfall of {shortage}.\n"
        "Continue anyway, or choose another location?",
    "quit_mid_sync":
        "There are {active} active downloads and {pending} queued.\n"
        "Progress will be saved so the sync can resume later.\n"
        "Quit anyway?",
    "delete_reports":
        "This will delete {count} reports ({size}) from {path}.\n"
        "This action can't be undone.\n"
        "Continue?",
    "overwrite":
        "{name} already on disk ({size}).\n"
        "Remote's {remote_size} — {action_hint}.\n"
        "Replace the local copy?",
    "first_run":
        "No config found, so we'll start with the default setup.\n"
        "Default sync folder: {path}.\n"
        "Use that location or choose another?",
}

# ── Success messages ──────────────────────────────────────────────────────────
SUCCESS = {
    "sync_complete": [
        "Sync complete: {count} reports, {size}, {elapsed}.",
        "Finished downloading {count} reports in {elapsed}.",
        "Everything landed cleanly: {count} reports, {size}.",
        "All set. Downloaded {count} reports in {elapsed}.",
    ],
    "scan_complete": [
        "Refresh complete: {new} new, {updated} updated.",
        "Catalogue refresh found {new} new items.",
        "Refresh finished: {new} new, {updated} changed.",
    ],
    "resume_complete": [
        "Resumed {count} partial downloads.",
        "Picked up {count} incomplete downloads and continued them.",
    ],
    "index_written": [
        "The index spreadsheet is ready.",
        "Finished writing `index.xlsx`.",
    ],
}

# ── Empty / zero states ───────────────────────────────────────────────────────
EMPTY = {
    "no_reports":      "No reports matched that search yet.",
    "no_new":          "You're already up to date for that selection.",
    "no_followed":     "No followed report types yet. Pick one from the list to pin it.",
    "no_history":      "No activity yet. This looks like a fresh start.",
    "no_errors":       "No recent errors.",
}

# ── Status / live log line prefixes ───────────────────────────────────────────
STATUS = {
    "scanning":        "Checking CKAN for report changes...",
    "downloading":     "Downloading {name}...",
    "resuming":        "Resuming {name} at {pct}%...",
    "writing_index":   "Writing `index.xlsx`...",
    "writing_bibtex":  "Writing BibTeX for {id}...",
    "paused":          "Paused.",
    "rate_sleeping":   "Waiting {seconds}s before retrying...",
    "connecting":      "Connecting to the GSQ catalogue...",
    "idle":            "Ready.",
}

# ── Log line glyphs (prefix each entry in the live log) ───────────────────────
GLYPHS = {
    "ok":      "✓",   # success
    "active":  "↻",   # in-flight
    "warn":    "⚠",   # warning
    "err":     "✗",   # error
    "new":     "★",   # new since last scan
    "skip":    "—",   # skipped
    "pause":   "⏸",   # paused
    "done":    "✓",   # batch complete
}


# ── Picker helpers ────────────────────────────────────────────────────────────
def say(category: str, key: str, **fmt: Any) -> str:
    """Format a message. Pool values get random pick; scalars format directly."""
    table = {
        "error":   ERRORS,
        "success": SUCCESS,
        "warning": WARNINGS,
        "confirm": CONFIRMS,
        "empty":   EMPTY,
        "status":  STATUS,
        "title":   TITLES,
        "button":  BUTTONS,
    }.get(category)
    if table is None:
        raise KeyError(f"unknown category: {category}")
    entry = table.get(key)
    if entry is None:
        return f"[missing:{category}.{key}]"
    text = _random.choice(entry) if isinstance(entry, list) else entry
    try:
        return text.format(**fmt) if fmt else text
    except KeyError as e:
        return f"{text}  (missing fmt key: {e})"


def glyph(kind: str) -> str:
    return GLYPHS.get(kind, "·")


if __name__ == "__main__":
    import json
    counts = {
        "buttons":   len(BUTTONS),
        "titles":    len(TITLES),
        "errors":    sum(len(v) for v in ERRORS.values()),
        "warnings":  len(WARNINGS),
        "confirms":  len(CONFIRMS),
        "success":   sum(len(v) for v in SUCCESS.values()),
        "empty":     len(EMPTY),
        "status":    len(STATUS),
    }
    print(json.dumps(counts, indent=2))
    print("\nSamples:")
    print(" error:  ", say("error", "download_failed", name="scan.pdf", detail="EOF"))
    print(" confirm:", say("confirm", "start_sync", files="1.4M", size="1.6 TiB",
                            eta="5h 50m", path="~/gsq-data").replace("\n", " · "))
    print(" success:", say("success", "sync_complete", count="1.2k", size="48 GiB",
                            elapsed="2h 14m"))
    print(" empty:  ", say("empty", "no_new"))
