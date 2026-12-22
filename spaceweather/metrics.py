"""What each metric is called, how to format it, and what its value means."""


def number(digits, unit):
    return lambda v: "{:.{}f} {}".format(v, digits, unit).strip()


def flare_class(flux):
    """X-ray flux in W/m^2 -> flare class, e.g. 2.5e-5 -> M2.5."""
    for letter, floor in (("X", 1e-4), ("M", 1e-5), ("C", 1e-6), ("B", 1e-7)):
        if flux >= floor:
            return "{}{:.1f}".format(letter, flux / floor)
    return "A{:.1f}".format(flux / 1e-8)


def bands(*limits):
    """bands((5, "low"), (None, "high")): first label whose limit exceeds the value."""
    return lambda v: next(label for limit, label in limits if limit is None or v < limit)


# Kp comes in thirds, so 4.67 is "5-", the bottom of G1. G4 runs up to 9-.
kp_meaning = bands(
    (3.5, "Quiet"), (4.5, "Active, below storm level"), (5.5, "G1 minor storm"),
    (6.5, "G2 moderate storm"), (7.5, "G3 strong storm"), (8.9, "G4 severe storm"),
    (None, "G5 extreme storm"),
)

# metric: (label, formatter, meaning, minutes until the reading counts as stale)
METRICS = {
    "kp": ("Kp index (geomagnetic activity, 0-9; timed from start of 3 h period)", number(2, ""), kp_meaning, 8 * 60),
    "dst": ("Dst index (ring current)", number(0, "nT"), bands(
        (-250, "Severe storm"), (-100, "Intense storm"), (-50, "Moderate storm"),
        (-30, "Weak storm"), (None, "Quiet")), 4 * 60),
    "wind_speed": ("Solar wind speed", number(0, "km/s"), bands(
        (400, "Slow"), (500, "Moderate"), (700, "Fast"), (None, "Very fast")), 30),
    "wind_density": ("Solar wind density", number(1, "protons/cm³"), bands(
        (10, "Typical"), (20, "Elevated"), (None, "High")), 30),
    "bt": ("Magnetic field strength (Bt)", number(1, "nT"), bands(
        (10, "Typical"), (20, "Elevated"), (None, "Strong")), 30),
    "bz": ("Magnetic field north/south (Bz)", number(1, "nT"), bands(
        (-10, "Strongly south: storms likely if sustained"),
        (-5, "South: can drive activity if sustained"),
        (0, "Slightly south"), (None, "North: little coupling with Earth's field")), 30),
    "xray": ("Solar X-ray level (flare class)", flare_class, bands(
        (1e-6, "Background"), (1e-5, "C-class: minor"),
        (1e-4, "M-class: radio blackouts possible"),
        (None, "X-class: strong radio blackouts")), 30),
    "protons": ("Protons ≥10 MeV", number(2, "pfu"), bands(
        (10, "Below storm level"), (100, "S1 minor radiation storm"),
        (1e3, "S2 moderate radiation storm"), (1e4, "S3 strong radiation storm"),
        (1e5, "S4 severe radiation storm"), (None, "S5 extreme radiation storm")), 60),
    "f107": ("F10.7 radio flux (solar activity)", number(0, "sfu"), bands(
        (100, "Low"), (150, "Moderate"), (None, "High")), 48 * 60),
}

SCALES = {
    "scale_r": ("R", "Radio blackouts"),
    "scale_s": ("S", "Solar radiation storms"),
    "scale_g": ("G", "Geomagnetic storms"),
}
SCALE_WORDS = ["none", "minor", "moderate", "strong", "severe", "extreme"]

# Graphs, in page order. "gap": minutes without data before the line breaks.
# "agg": how long ranges are condensed; "max" keeps short spikes visible.
CHARTS = [
    {"id": "kp", "title": "Kp index", "type": "bar", "unit": "", "digits": 2, "gap": 0,
     "domain": [0, 9], "ticks": [0, 3, 6, 9], "ref": {"value": 5, "label": "G1 storm, 5"},
     "series": [{"metric": "kp", "label": "Kp"}]},
    {"id": "field", "title": "Magnetic field", "unit": "nT", "digits": 1, "gap": 15, "zero": True,
     "series": [{"metric": "bz", "label": "Bz (negative = south)"},
                {"metric": "bt", "label": "Bt (total strength)"}]},
    {"id": "speed", "title": "Solar wind speed", "unit": "km/s", "digits": 0, "gap": 15,
     "series": [{"metric": "wind_speed", "label": "Speed"}]},
    {"id": "density", "title": "Solar wind density", "unit": "protons/cm³", "digits": 1, "gap": 15,
     "series": [{"metric": "wind_density", "label": "Density"}]},
    {"id": "xray", "title": "Solar X-ray level (flare class)", "unit": "", "digits": 1, "gap": 15,
     "agg": "max", "log": True, "flare": True, "domain": [1e-8, 1e-3],
     "ref": {"value": 1e-5, "label": "Radio blackouts possible, M1.0"},
     "series": [{"metric": "xray", "label": "X-rays"}]},
    {"id": "protons", "title": "Protons ≥10 MeV", "unit": "pfu", "digits": 2, "gap": 30,
     "agg": "max", "log": True, "domain": [0.1, 100],
     "ref": {"value": 10, "label": "S1 radiation storm, 10"},
     "series": [{"metric": "protons", "label": "Protons"}]},
    {"id": "dst", "title": "Dst index", "unit": "nT", "digits": 0, "gap": 180, "zero": True,
     "ref": {"value": -50, "label": "Moderate storm, -50"},
     "series": [{"metric": "dst", "label": "Dst"}]},
    {"id": "f107", "title": "F10.7 daily radio flux", "unit": "sfu", "digits": 0, "gap": 4320,
     "series": [{"metric": "f107", "label": "F10.7"}]},
]
RANGES = {24: "24 hours", 72: "3 days", 168: "7 days", 720: "30 days"}
