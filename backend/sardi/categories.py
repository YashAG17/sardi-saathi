"""The kinds of help Sardi Saathi handles. One place to add a new category.

Each stock line and each case has exactly one category. A case for N people needs N units.
"""
CATEGORIES = {
    "blankets":     {"label": "Blankets",       "unit": "blankets",
                     "words": ("kambal", "kambl", "blanket", "razai", "rajai", "rajaai", "रजाई", "कंबल", "कम्बल")},
    "warm_clothes": {"label": "Warm clothes",   "unit": "sets",
                     "words": ("kapde", "kapda", "kapre", "clothes", "jacket", "sweater", "swetar", "shawl",
                               "topi", "moze", "socks", "jersey", "कपड़े", "कपडे", "स्वेटर")},
    "food":         {"label": "Food",           "unit": "meals",
                     "words": ("khana", "khaana", "khane", "khaane", "bhookh", "bhukh", "bhooke", "bhukhe", "roti", "food", "meal",
                               "hungry", "ration", "chai", "doodh", "खाना", "भूख", "रोटी")},
    "medicine":     {"label": "Medicine",       "unit": "kits",
                     "words": ("dawai", "dawa", "davai", "medicine", "bukhar", "fever", "khansi", "cough", "doctor",
                               "beemar", "bimar", "sick", "injury", "chot", "दवा", "दवाई", "बुखार")},
    "shelter":      {"label": "Shelter / bed",  "unit": "beds",
                     "words": ("shelter", "rehne ki jagah", "rahne ki jagah", "chhat", "rain basera", "night shelter",
                               "jagah chahiye", "sone ki jagah", "bed", "रैन बसेरा", "आश्रय")},
    "hygiene":      {"label": "Hygiene kit",    "unit": "kits",
                     "words": ("sabun", "soap", "sanitary", "pad", "toothbrush", "hygiene", "nahane", "साबुन")},
    "baby_care":    {"label": "Baby care",      "unit": "kits",
                     "words": ("baby", "bachcha chhota", "navjaat", "diaper", "doodh ki bottle", "infant", "शिशु")},
}
NEEDS = tuple(CATEGORIES) + ("other",)


def label(key):
    return CATEGORIES.get(key, {}).get("label", "Other")


def unit(key):
    return CATEGORIES.get(key, {}).get("unit", "items")


def amount(n, key):
    """'3 blankets', '1 blanket', '1 set'."""
    u = unit(key)
    return "%s %s" % (n, u[:-1] if str(n) == "1" and u.endswith("s") else u)
