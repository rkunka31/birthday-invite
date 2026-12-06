"""Streaming services shown as quick-launch tiles.

Each service lists the app bundle IDs to try first, then words to match
against the names of apps installed on the Apple TV. Name matching covers
apps whose bundle ID we don't know for sure (Fibe TV, TSN).

To add a service, add an entry here and a tile style in web/app.css.
"""

SERVICES = [
    {
        "id": "netflix",
        "label": "Netflix",
        "bundle_ids": ["com.netflix.Netflix"],
        "name_match": ["netflix"],
        "aliases": ["netflix"],
    },
    {
        "id": "appletv",
        "label": "Apple TV",
        "bundle_ids": ["com.apple.TVWatchList"],
        "name_match": ["tv"],
        "aliases": ["apple tv plus", "apple tv+", "apple tv", "tv app", "apple"],
    },
    {
        "id": "disney",
        "label": "Disney+",
        "bundle_ids": ["com.disney.disneyplus"],
        "name_match": ["disney"],
        "aliases": ["disney plus", "disney+", "disney"],
    },
    {
        "id": "fibe",
        "label": "Fibe TV",
        "bundle_ids": [],
        "name_match": ["fibe"],
        "aliases": ["bell fibe", "fibe tv", "fibe", "fiber", "fibre", "live tv", "cable"],
    },
    {
        "id": "prime",
        "label": "Prime Video",
        "bundle_ids": ["com.amazon.aiv.AIVApp"],
        "name_match": ["prime video", "prime"],
        "aliases": ["amazon prime video", "amazon prime", "prime video", "prime", "amazon"],
    },
    {
        "id": "tsn",
        "label": "TSN",
        "bundle_ids": [],
        "name_match": ["tsn"],
        "aliases": ["tsn plus", "tsn premium", "tsn", "t s n"],
    },
]

SERVICES_BY_ID = {s["id"]: s for s in SERVICES}


def find_service(text: str):
    """Return the service whose alias matches the start of text, longest alias first."""
    text = text.strip().lower()
    best = None
    for service in SERVICES:
        for alias in service["aliases"]:
            if text == alias or text.startswith(alias + " "):
                if best is None or len(alias) > len(best[1]):
                    best = (service, alias)
    return best


def resolve_app(service: dict, apps: list) -> str | None:
    """Pick the bundle ID to launch for a service, given installed apps.

    apps is a list of (bundle_id, name). Returns None if nothing matches and
    no bundle ID is configured.
    """
    installed = {bundle for bundle, _ in apps}
    for bundle in service["bundle_ids"]:
        if bundle in installed:
            return bundle
    for word in service["name_match"]:
        for bundle, name in apps:
            if (name or "").strip().lower() == word:
                return bundle
    for word in service["name_match"]:
        if len(word) < 3:
            continue
        for bundle, name in apps:
            if word in (name or "").lower():
                return bundle
    if service["bundle_ids"]:
        return service["bundle_ids"][0]
    return None


def match_installed(name: str, apps: list) -> str | None:
    """Find an installed app by spoken name, e.g. "youtube"."""
    name = name.strip().lower()
    if not name:
        return None
    for bundle, app_name in apps:
        if (app_name or "").lower() == name:
            return bundle
    for bundle, app_name in apps:
        if name in (app_name or "").lower():
            return bundle
    squashed = name.replace(" ", "")
    for bundle, app_name in apps:
        if squashed and squashed in (app_name or "").lower().replace(" ", ""):
            return bundle
    return None
