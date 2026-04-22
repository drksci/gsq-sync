"""Short launch messages for the home screen."""

from __future__ import annotations

import datetime as _dt
import random as _random

_MORNING = [
    "Morning run. Refresh first, then narrow the field.",
    "Fresh start. Pick a type and we can move straight into detail.",
    "The local index is ready. Live CKAN can fill in the rest.",
]

_AFTERNOON = [
    "Good window for a targeted refresh and preview pass.",
    "Catalogue is ready. Follow what matters and leave the rest.",
    "A quick search now beats a broad sync later.",
]

_EVENING = [
    "Evening session. Good time for longer downloads.",
    "Everything is set up for a calm batch run.",
    "Preview first, sync second, archive forever.",
]

_LATE = [
    "Late shift. The queue is still awake.",
    "After-hours refreshes count too.",
    "Quiet network, steady progress.",
]

_GENERAL = [
    "Press Space to follow a report type and keep it pinned.",
    "Press Enter to download the selected type.",
    "Use Right to open the selected collection.",
    "Use / to filter the catalogue instantly.",
    "Keep the local mirror lean and intentional.",
    "A quick refresh now can save a long sync later.",
    "The catalogue is large. Precision beats brute force.",
]

_MOTD_SEASONS = (
    "Steady pace.",
    "Small wins compound.",
    "Tidy catalogue, tidy sync.",
    "Clear intent beats broad churn.",
    "Local first, live when needed.",
)

_MOTD_ACTIONS = (
    "Refresh first, then decide what earns bandwidth.",
    "Let the queue work while you inspect the next collection.",
    "A pinned type should feel calm and predictable.",
    "The cleanest sync is the one you meant to start.",
    "Good indexes make good workflows.",
    "The best mirror is the one you can trust at a glance.",
    "Follow the signal, not the noise.",
    "Open the detail view when totals stop being enough.",
    "Recent changes deserve first glance treatment.",
    "Queue only what you would be happy to review later.",
    "A smaller download list usually finishes sooner and better.",
    "Compact status beats hidden work.",
    "If the queue is quiet, it is probably time to refresh.",
    "Use the table first and the network second.",
    "The mirror should explain itself while it works.",
    "Pin what matters, browse the rest on demand.",
    "A responsive home screen invites better decisions.",
    "Human-sized feedback keeps long tasks feeling short.",
    "Useful totals turn waiting into confidence.",
    "A good detail screen saves a second guess.",
    "Live progress should answer the next question before you ask it.",
    "Fast filters are better than long scrolls.",
    "The right collection at the right time beats syncing everything.",
    "A quiet footer can still say plenty.",
    "Treat remote bytes like a budget worth noticing.",
    "Local bytes are proof, not promise.",
    "The nicest workflow is usually the clearest one.",
    "Collection screens should reward curiosity.",
    "Strong defaults make repeated work gentler.",
    "Every queue deserves a clean way back out.",
    "A good status line is a tiny map.",
    "Recent changes belong near the top.",
    "The next useful action should be one key away.",
    "Index once, inspect often.",
    "Keep the table doing the heavy lifting.",
    "Downloads are calmer when scope is obvious.",
    "A bright accent is enough when the information is right.",
    "If a row looks alive, the app feels alive.",
    "The best refresh is the one that tells you what changed.",
    "Space, enter, right: three keys is plenty when the flow is honest.",
    "A little structure goes a long way in dense catalogues.",
    "Rows should explain whether they are ready, queued, or merely known.",
    "An index is a promise to future-you.",
    "If it feels frozen, the app owes you a clearer signal.",
    "Useful detail beats decorative chrome.",
    "The queue view should feel like a control room, not a mystery.",
    "Filtering is often faster than remembering exact names.",
    "The best mirrors stay boring in the best way.",
    "Progress looks better when it has context.",
    "Clear labels can do as much work as clear code.",
    "A sensible default path saves a surprising amount of thought.",
    "Followed items should stay easy to find.",
    "A collection can be rich without being noisy.",
    "Sync state is part of the product.",
    "A black canvas makes strong data stand out.",
    "The shortest path to the next report should also be the clearest.",
    "Refresh, inspect, queue, review.",
    "The first screen sets the trust level for everything after it.",
    "A little alignment makes dense data feel calmer.",
    "Workflows become intuitive when nothing fights focus.",
    "A healthy queue screen is a healthy mirror.",
    "Recent activity is only useful if it stays compact.",
    "The best download button is the one attached to a clear row.",
    "A quick glance should tell you whether to wait or act.",
    "Collections earn their place when they answer what home cannot.",
    "Interactive tables are only good if they stay responsive.",
    "Progress bars are strongest when they mean something concrete.",
    "Small bits of polish add up to trust.",
    "If the catalogue feels spacious, selection gets easier.",
    "Use the collection view when the totals turn interesting.",
    "A pinned group is a promise of future attention.",
    "A well-lit status rail can replace a lot of guessing.",
    "The right amount of motion is just enough to say alive.",
)

_GENERATED = [f"{season} {action}" for season in _MOTD_SEASONS for action in _MOTD_ACTIONS]
MOTDS = [*_MORNING, *_AFTERNOON, *_EVENING, *_LATE, *_GENERAL, *_GENERATED]


def _time_of_day() -> str:
    hour = _dt.datetime.now().hour
    if hour < 5:
        return "late"
    if hour < 11:
        return "morning"
    if hour < 17:
        return "afternoon"
    if hour < 22:
        return "evening"
    return "late"


def pick(seed: int | None = None) -> str:
    """Return a short launch message."""
    rng = _random.Random(seed) if seed is not None else _random
    bucket = {
        "morning": _MORNING,
        "afternoon": _AFTERNOON,
        "evening": _EVENING,
        "late": _LATE,
    }[_time_of_day()]
    return rng.choice([*bucket, *_GENERAL])
