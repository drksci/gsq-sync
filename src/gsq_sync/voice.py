"""Big Lez-style copy for every user-facing string in the app.

One place. One voice. If a string is shown to the user, it comes from here.
"""

from __future__ import annotations

import random as _random
from typing import Any

# ── Button labels (deterministic — same button = same words) ──────────────────
BUTTONS = {
    "start":           "Send it cunt",
    "pause":           "Chuck a sickie",
    "resume":          "Back on the tools",
    "cancel":          "Yeah nah",
    "confirm":         "Fark it, do it",
    "quit":            "Piss off",
    "quit_confirm":    "Yeah piss off",
    "rescan":          "Have a sniff",
    "follow":          "Keep tabs",
    "unfollow":        "Stop stalkin",
    "browse":          "Pick a spot",
    "retry":           "Have another go",
    "skip":            "Rack off this one",
    "proceed_anyway":  "Send it anyway cunt",
    "delete":          "Nuke it",
    "delete_confirm":  "Yeah nuke it",
    "ok":              "Sweet",
    "details":         "Tell me more",
    "close":           "Shut it",
}

# ── Dialog titles ─────────────────────────────────────────────────────────────
TITLES = {
    "preflight":       "Oi — sanity check cunt",
    "insufficient":    "Strewth, ya disk's cooked",
    "quit_mid_sync":   "Really? Mid-sync ya dog?",
    "delete_reports":  "Deletin for real?",
    "overwrite":       "File's already there mate",
    "error":           "Fark.",
    "warning":         "Heads up cunt.",
    "success":         "Sick as.",
    "nothing_new":     "Ya already got the lot.",
    "offline":         "CKAN's havin a moment.",
    "first_run":       "Righto, fresh install ay.",
}

# ── Error wrappers (pool — random pick for variety) ───────────────────────────
ERRORS = {
    "network_down": [
        "Internet's farked cunt. Check ya wi-fi.",
        "Can't raise CKAN mate — modem turned into a brick?",
        "Network's deader than disco. Give it a squiz.",
        "No signal dog. Router needs a kick.",
    ],
    "ckan_api_error": [
        "CKAN spat the dummy. {detail}",
        "API chucked a wobbly: {detail}",
        "Server said fark off cunt ({status}). Tryin again shortly.",
        "GSQ's backend's havin a sook: {detail}",
    ],
    "download_failed": [
        "File {name} got rooted on the way down. Retryin.",
        "Download carked it — {detail}. Back to the queue.",
        "That one shat itself: {name} ({detail})",
        "Oi, {name} didn't land clean. Giving it another crack.",
    ],
    "disk_full": [
        "Disk's chockers mate — {free} free, need {need}.",
        "No room at the inn cunt. {free} left.",
        "Ya hard drive's about to explode. Free up some space ya hoarder.",
        "Storage is stuffed. Get the broom out.",
    ],
    "permission_denied": [
        "Ya don't have the keys for {path} cunt. Check permissions.",
        "OS said nah to {path}. Sort ya perms.",
        "Locked out of {path} — sudo or bail.",
    ],
    "file_corrupt": [
        "{name}'s come through munted. Redoin it.",
        "Hash don't match on {name} — dodgy. Retrying.",
        "Checksum's cooked on {name}. Fresh pull queued.",
    ],
    "rate_limited": [
        "CKAN said slow down cunt. Chillin {seconds}s.",
        "Easy tiger — rate limited. Sippin a tinny for {seconds}s.",
        "Throttled ay. Havin a smoko for {seconds}s.",
    ],
    "timeout": [
        "{name} took too bloody long. Giving up on that one.",
        "Timeout on {name} — CKAN's asleep maybe.",
        "{name} fell off the perch. Retry later.",
    ],
    "auth_failed": [
        "CKAN told us to get rooted — auth busted.",
        "Credentials ain't it cunt. Check ya API key.",
    ],
    "unknown": [
        "Somethin's farked: {detail}",
        "Yeah nah — {detail}",
        "That ain't right: {detail}",
    ],
}

# ── Warnings ──────────────────────────────────────────────────────────────────
WARNINGS = {
    "low_disk":        "Oi, disk's gettin thin — {free} left. Reckon ya want to clear some?",
    "slow_network":    "Bandwidth's crawlin ay. Gonna take a while.",
    "partial_scan":    "Scan only got halfway cunt — retry when ya ready.",
    "stale_metadata":  "Metadata's gettin whiffy ({age} old). Rescan recommended.",
    "many_errors":     "Fark load of errors ({n}) — might be a bigger issue.",
    "unsaved_changes": "Got unfinished business ay. Finish up first?",
}

# ── Confirm prompts (body text — titles come from TITLES) ─────────────────────
CONFIRMS = {
    "start_sync":
        "Bouta pull {files} files · {size} total.\n"
        "Reckon {eta} · landin in {path}.\n"
        "Send it cunt?",
    "insufficient_disk":
        "Need {need}, got {free}.\n"
        "That's {shortage} short ya dog.\n"
        "Send it anyway and watch it cark it? Or pick another spot?",
    "quit_mid_sync":
        "Ya got {active} active downloads n {pending} queued.\n"
        "State'll be saved — resumable later.\n"
        "Still pissin off?",
    "delete_reports":
        "Bouta delete {count} reports ({size}) from {path}.\n"
        "Gone for good cunt. Sure?",
    "overwrite":
        "{name} already on disk ({size}).\n"
        "Remote's {remote_size} — {action_hint}.\n"
        "Clobber the local copy?",
    "first_run":
        "No config found — fresh install.\n"
        "Default sync folder: {path}.\n"
        "Sweet as, or pick somewhere else?",
}

# ── Success messages ──────────────────────────────────────────────────────────
SUCCESS = {
    "sync_complete": [
        "Done n dusted cunt. {count} reports, {size}, {elapsed}.",
        "Ya beauty — {count} down in {elapsed}. Put the kettle on.",
        "Smashed it. {count} reports, {size}. Onya.",
        "All sorted ay. {count} reports in {elapsed}.",
    ],
    "scan_complete": [
        "Scan's done — {new} new, {updated} updated.",
        "Had a squiz — {new} fresh ones for ya.",
        "Scout's back: {new} new, {updated} changed.",
    ],
    "resume_complete": [
        "Back in business — picked up {count} half-done ones.",
        "Resumed {count} partials cunt, no worries.",
    ],
    "index_written": [
        "Index.xlsx fresh outta the oven.",
        "Spreadsheet's ready, open that bad boy.",
    ],
}

# ── Empty / zero states ───────────────────────────────────────────────────────
EMPTY = {
    "no_reports":      "Nothin in the catalogue for that filter cunt.",
    "no_new":          "Ya already got the lot. Sit tight for the next scan.",
    "no_followed":     "Ain't followin any types yet — pick one from the list.",
    "no_history":      "First run ay. Fresh slate.",
    "no_errors":       "Clean as a whistle. Zero errors.",
}

# ── Status / live log line prefixes ───────────────────────────────────────────
STATUS = {
    "scanning":        "Havin a sniff around CKAN...",
    "downloading":     "Pullin {name}...",
    "resuming":        "Back on {name} @ {pct}%...",
    "writing_index":   "Cookin the index.xlsx...",
    "writing_bibtex":  "Jottin the bibtex for {id}...",
    "paused":          "On the piss. Paused.",
    "rate_sleeping":   "Takin a breather ({seconds}s)...",
    "connecting":      "Knockin on CKAN's door...",
    "idle":            "Waitin for orders cunt.",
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
    "done":    "🍺",   # batch complete (earned it)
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
