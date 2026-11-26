"""The Instagram accounts Scout studies.

Edit this list to add or remove brands. `group` controls how the dashboard
clusters them; `color` is the accent used for that brand everywhere in the UI.
"""

HOME_BRAND = {
    "handle": "getsmartcaffeine",
    "name": "Get Smart Caffeine",
    "group": "home",
    "color": "#FF5A1F",
}

ACCOUNTS = [
    # Already on our list
    {"handle": "wham.energy", "name": "Wham Energy", "group": "on-our-list", "color": "#FF2E63"},
    {"handle": "hackdaily.life", "name": "Hack Daily", "group": "on-our-list", "color": "#08D9D6"},
    {"handle": "gud.gum", "name": "Gud Gum", "group": "on-our-list", "color": "#FFC93C"},
    {"handle": "neurogumindia", "name": "NeuroGum India", "group": "on-our-list", "color": "#6A4CFF"},
    # Top 5 to study
    {"handle": "magicmind", "name": "Magic Mind", "group": "top-5", "color": "#00C2A8"},
    {"handle": "neutonic", "name": "Neutonic", "group": "top-5", "color": "#FF7AC6"},
    {"handle": "bloomsupps", "name": "Bloom Nutrition", "group": "top-5", "color": "#B36BFF"},
    {"handle": "holy.energy", "name": "HOLY Energy", "group": "top-5", "color": "#FF4D4D"},
    {"handle": "takethesis", "name": "Thesis", "group": "top-5", "color": "#3D8BFF"},
    # Honourable mentions
    {"handle": "ragecoffee", "name": "Rage Coffee", "group": "honourable", "color": "#E8A33D"},
    {"handle": "hvmn", "name": "Ketone-IQ (HVMN)", "group": "honourable", "color": "#2EC4B6"},
    # Mouth melt / strip brands
    {"handle": "wellbeing.nutrition", "name": "Wellbeing Nutrition", "group": "strips", "color": "#7BC74D"},
    {"handle": "nustrips", "name": "NuStrips", "group": "strips", "color": "#F15BB5"},
    {"handle": "lovewellness", "name": "Love Wellness", "group": "strips", "color": "#FF8FAB"},
    {"handle": "strippies", "name": "STRIPPIES", "group": "strips", "color": "#00BBF9"},
    {"handle": "revvies", "name": "Revvies", "group": "strips", "color": "#FEE440"},
]

GROUPS = {
    "home": "Get Smart Caffeine",
    "on-our-list": "Already on our list",
    "top-5": "Top 5 to study",
    "honourable": "Honourable mentions",
    "strips": "Mouth melt / strip brands",
}


def all_accounts():
    """Home brand first, so Scout learns what GSC posts before studying anyone else."""
    return [HOME_BRAND] + ACCOUNTS


def by_handle(handle):
    for acc in all_accounts():
        if acc["handle"] == handle:
            return acc
    return None
