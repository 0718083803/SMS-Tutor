"""Small, expandable subject glossary for natural Shona tutoring."""
from __future__ import annotations

SHONA_GLOSSARY = [
    {
        "english": "photosynthesis",
        "shona": "nzira inoshandiswa nemiti kugadzira chikafu vachishandisa chiedza, mvura necarbon dioxide",
        "subject": "science",
        "example": "Miti inoshandisa photosynthesis kugadzira chikafu uye inobudisa oxygen.",
        "reply": "Photosynthesis inzira inoshandiswa nemiti kugadzira chikafu kubva kuchiedza, mvura necarbon dioxide; inobudisa oxygen.",
        "aliases": ["photosynthesis", "carbon dioxide"],
    },
    {
        "english": "nitrogen",
        "shona": "chinhu chinodiwa nemiti kugadzira mapuroteni nekukura zvakanaka",
        "subject": "science",
        "example": "Miti inoda nitrogen kuti ikure uye igadzire mashizha akasvibira.",
        "reply": "Miti inoda nitrogen kuti igadzire mapuroteni anobatsira pakukura.",
        "aliases": ["nitrogen", "mapuroteni"],
    },
    {
        "english": "evaporation and water vapour",
        "shona": "mvura painopisa, inoshanduka kuita mhute inokwira mudenga",
        "subject": "science",
        "example": "Mvura iri mupoto painopisa inoshanduka kuita mhute.",
        "reply": "Mvura painopisa, inoshanduka kuita mhute inokwira mudenga.",
        "aliases": ["evaporation", "water vapour", "mhute", "mvura ikapisa", "yoshanduka kuita mhute"],
    },
    {
        "english": "Moon phases",
        "shona": "kuchinja kwechikamu cheMwedzi chatinoona nokuti Zuva rinovhenekera zvikamu zvakasiyana",
        "subject": "science",
        "example": "Mwedzi unoratidzika wakasiyana patinoona zvikamu zvawo zvakavhenekerwa.",
        "reply": "Mwedzi unoratidzika wakasiyana nokuti tinoona zvikamu zvawo zvakasiyana zvakavhenekerwa neZuva.",
        "aliases": ["moon phases", "lunar phases", "mwedzi", "chinja chimiro"],
    },
    {
        "english": "speed",
        "shona": "chinhambwe chinofambwa nechinhu munguva yakatarwa",
        "subject": "maths",
        "example": "Speed = chinhambwe chakafambwa chakakamurwa nenguva.",
        "aliases": ["speed", "kumhanya", "makiromita", "distance", "time"],
    },
    {
        "english": "percentage",
        "shona": "chikamu kubva pazana",
        "subject": "maths",
        "example": "25% zvinoreva zvikamu 25 kubva pazana.",
        "reply": "Percentage inoreva chikamu kubva pazana.",
        "aliases": ["percentage", "percent", "muzana"],
    },
    {
        "english": "area",
        "shona": "hukuru hwenzvimbo yakafukidzwa nechimiro",
        "subject": "maths",
        "example": "Area inoyera nzvimbo iri mukati mechimiro.",
        "aliases": ["area", "nzvimbo iri mukati"],
    },
    {
        "english": "perimeter",
        "shona": "hurefu hwemuganhu unotenderedza chimiro",
        "subject": "maths",
        "example": "Perimeter inowanikwa nokuwedzera mativi ose echimiro.",
        "aliases": ["perimeter", "muganhu", "mativi ose"],
    },
    {
        "english": "seasons and Earth's axial tilt",
        "shona": "Mwaka unoshanduka nokuti Pasi rakarerekera paaxis yaro. Parinotenderera Zuva, nzvimbo dzinowana chiedza nekupisa kwakasiyana.",
        "subject": "geography",
        "example": "Pasi rakarerekera paaxis yaro; parinotenderera Zuva, nzvimbo dzinowana chiedza nekupisa kwakasiyana.",
        "reply": "Mwaka unoshanduka nokuti Pasi rakarerekera paaxis yaro. Parinotenderera Zuva, nzvimbo dzinowana chiedza nekupisa kwakasiyana.",
        "aliases": ["seasons", "mwaka", "earth's axis", "earth axis", "kushanduka kwemwaka"],
    },
    {
        "english": "rainfall",
        "shona": "mvura inodonha kubva mumakore",
        "subject": "geography",
        "example": "Mhepo inodziya inokwira, yotonhora, uye mhute inoungana kuita madonhwe emvura.",
        "reply": "Madonhwe emvura anoungana mumakore, anorema, ozodonha semvura.",
        "aliases": ["rainfall", "kunaya kwemvura", "mvura inonaya"],
    },
    {
        "english": "deforestation",
        "shona": "kutemwa kana kubviswa kwemiti yakawanda munzvimbo",
        "subject": "geography",
        "example": "Kutemwa kwemiti kunosiya ivhu risina kudzivirirwa kumvura nemhepo.",
        "reply": "Kutemwa kwemiti kunosiya ivhu risina kudzivirirwa; mvura nemhepo zvinorikukura, mhuka dzorasa nzvimbo dzadzo.",
        "aliases": ["deforestation", "kutemwa kwemiti", "miti yakawanda"],
    },
    {
        "english": "erosion",
        "shona": "kukukurwa kwevhu kana matombo nemvura kana mhepo",
        "subject": "geography",
        "example": "Mvura inoyerera inogona kutakura ivhu richienda kurwizi.",
        "reply": "Erosion (kukukurwa kwevhu) inoitika kana mvura kana mhepo zvichibvisa ivhu kana matombo.",
        "aliases": ["erosion", "kukukurwa", "ivhu", "mhepo"],
    },
]


def format_shona_glossary(text: str) -> str:
    """Return only glossary entries relevant to the question or answer."""
    lowered = text.lower()
    matches = [
        entry for entry in SHONA_GLOSSARY
        if any(alias in lowered for alias in entry["aliases"])
    ]
    if not matches:
        return ""
    entries = "\n".join(
        f"- {entry['english']} ({entry['subject']}): {entry['shona']}. "
        f"Example: {entry['example']}"
        for entry in matches
    )
    return "Verified terminology: use these explanations consistently and do not add unsupported facts.\n" + entries


def answer_shona_question(text: str) -> tuple[str, str] | None:
    """Return a short grounded glossary answer for a recognized Shona concept."""
    lowered = text.lower()
    if "area" in lowered and "perimeter" in lowered:
        return (
            "Area inzvimbo iri mukati mechimiro; perimeter ihurefu hwemuganhu unotenderedza chimiro.",
            "maths",
        )
    matches = [
        entry for entry in SHONA_GLOSSARY
        if entry.get("reply")
        and any(alias in lowered for alias in entry["aliases"])
    ]
    if not matches:
        return None
    entry = max(
        matches,
        key=lambda item: max(
            (len(alias) for alias in item["aliases"] if alias in lowered),
            default=0,
        ),
    )
    return entry["reply"], entry["subject"]


def shona_next_detail(text: str) -> str | None:
    """Return a short, glossary-grounded next detail for a known Shona topic."""
    lowered = text.lower()
    matches = [
        entry for entry in SHONA_GLOSSARY
        if any(alias in lowered for alias in entry["aliases"])
    ]
    if not matches:
        return None
    entry = max(
        matches,
        key=lambda item: max(
            (len(alias) for alias in item["aliases"] if alias in lowered),
            default=0,
        ),
    )
    return entry["example"]
