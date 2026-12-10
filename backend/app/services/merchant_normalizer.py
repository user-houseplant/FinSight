import re
from dataclasses import dataclass

from rapidfuzz import fuzz, process, utils

_NOISE_TOKENS = {
    "UPI", "NEFT", "IMPS", "RTGS", "POS", "ATM", "WDL", "DR", "CR", "BIL", "INB",
    "ACH", "NACH", "ECS", "MMT", "INT", "TXN", "REF", "NO", "PAY", "PAYMENT",
    "PAID", "TO", "FROM", "VIA", "BY", "IN", "INDIA", "PVT", "LTD", "PRIVATE",
    "LIMITED", "ONLINE", "ORDER", "ORDERS", "BLR", "MUM", "DEL", "HYD", "CHE",
    "GGN", "PUN", "KOL", "BANGALORE", "BENGALURU", "MUMBAI", "DELHI",
}

_VPA_RE = re.compile(r"\b[a-zA-Z0-9._-]+@[a-zA-Z0-9.-]+\b")
_IFSC_RE = re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b")
_CARD_MASK_RE = re.compile(r"\b(?:\d{4,6}[X*]{4,8}\d{2,4}|[X*]{4,12}\d{2,4})\b", re.IGNORECASE)
_LONG_NUM_RE = re.compile(r"\b\d{5,}\b")
_SEP_RE = re.compile(r"[/\\|_]+")

# (substring_patterns, canonical_name, normalized_key, default_category_slug)
CANONICAL_PATTERNS: list[tuple[tuple[str, ...], str, str, str]] = [
    (("swiggy instamart", "instamart"), "Swiggy Instamart", "swiggy_instamart", "groceries"),
    (("swiggy",), "Swiggy", "swiggy", "food-dining"),
    (("zomato",), "Zomato", "zomato", "food-dining"),
    (("blinkit", "grofers"), "Blinkit", "blinkit", "groceries"),
    (("zepto",), "Zepto", "zepto", "groceries"),
    (("bigbasket", "bbnow"), "BigBasket", "bigbasket", "groceries"),
    (("dmart", "avenue supermarts"), "DMart", "dmart", "groceries"),
    (("starbucks", "tata starbucks"), "Starbucks", "starbucks", "food-dining"),
    (("third wave",), "Third Wave Coffee", "third_wave_coffee", "food-dining"),
    (("blue tokai",), "Blue Tokai", "blue_tokai", "food-dining"),
    (("dominos", "jubilant food"), "Domino's Pizza", "dominos", "food-dining"),
    (("mcdonald",), "McDonald's", "mcdonalds", "food-dining"),
    (("kfc",), "KFC", "kfc", "food-dining"),
    (("amazon prime", "prime video"), "Amazon Prime", "amazon_prime", "subscriptions"),
    (("amazon", "amzn"), "Amazon", "amazon", "shopping"),
    (("flipkart",), "Flipkart", "flipkart", "shopping"),
    (("myntra",), "Myntra", "myntra", "shopping"),
    (("ajio",), "AJIO", "ajio", "shopping"),
    (("nykaa",), "Nykaa", "nykaa", "shopping"),
    (("decathlon",), "Decathlon", "decathlon", "shopping"),
    (("uber",), "Uber", "uber", "transport-travel"),
    (("ola", "ani technologies"), "Ola", "ola", "transport-travel"),
    (("rapido",), "Rapido", "rapido", "transport-travel"),
    (("indigo", "interglobe"), "IndiGo Airlines", "indigo", "transport-travel"),
    (("irctc",), "IRCTC", "irctc", "transport-travel"),
    (("makemytrip", "mmt"), "MakeMyTrip", "makemytrip", "transport-travel"),
    (("indian oil", "iocl", "hpcl", "bpcl", "shell"), "Fuel Station", "fuel_station", "transport-travel"),
    (("netflix",), "Netflix", "netflix", "subscriptions"),
    (("spotify",), "Spotify", "spotify", "subscriptions"),
    (("youtube", "google youtube"), "YouTube Premium", "youtube", "subscriptions"),
    (("apple services", "apple.com", "itunes", "icloud"), "Apple Services", "apple_services", "subscriptions"),
    (("hotstar", "jiohotstar", "disney"), "JioHotstar", "hotstar", "subscriptions"),
    (("bookmyshow",), "BookMyShow", "bookmyshow", "entertainment"),
    (("pvr", "inox"), "PVR INOX", "pvr_inox", "entertainment"),
    (("bescom", "tata power", "adani elec", "msedcl", "electricity"), "Electricity Utility", "electricity_utility", "utilities"),
    (("airtel", "bharti airtel"), "Airtel", "airtel", "utilities"),
    (("jiofiber", "jio postpaid", "reliance jio", "jio "), "Jio", "jio", "utilities"),
    (("act fibernet", "atria convergence"), "ACT Fibernet", "act_fibernet", "utilities"),
    (("indane", "bharat gas", "hp gas", "mahanagar gas"), "Gas Utility", "gas_utility", "utilities"),
    (("apollo",), "Apollo Pharmacy", "apollo_pharmacy", "healthcare"),
    (("1mg", "tata 1mg"), "Tata 1mg", "tata_1mg", "healthcare"),
    (("pharmeasy",), "PharmEasy", "pharmeasy", "healthcare"),
    (("cult.fit", "curefit"), "Cult.fit", "cult_fit", "healthcare"),
    (("zerodha",), "Zerodha", "zerodha", "investments"),
    (("groww",), "Groww", "groww", "investments"),
    (("kuvera", "mutual fund", "sip "), "Mutual Fund SIP", "mutual_fund_sip", "investments"),
    (("nobroker", "house rent", "landlord", "rent "), "Rent Payment", "rent_payment", "rent-housing"),
    (("home loan", "car loan", "bajaj finserv", "emi "), "Loan EMI", "loan_emi", "emi-loans"),
]


@dataclass(frozen=True)
class NormalizedMerchant:
    canonical_name: str
    normalized_key: str
    clean_description: str
    suggested_category_slug: str | None


def clean_narration(raw_description: str) -> str:
    """Scrub payment rail prefixes, VPA handles, IFSC codes, and long reference numbers."""
    text = raw_description.strip()
    text = _VPA_RE.sub(" ", text)
    text = _IFSC_RE.sub(" ", text)
    text = _CARD_MASK_RE.sub(" ", text)
    text = _SEP_RE.sub(" ", text)
    text = re.sub(r"[-–—]+", " ", text)
    text = _LONG_NUM_RE.sub(" ", text)

    tokens: list[str] = []
    seen_lower: set[str] = set()
    for raw_tok in text.split():
        tok = re.sub(r"^[^a-zA-Z0-9]+|[^a-zA-Z0-9.&]+$", "", raw_tok)
        if not tok:
            continue
        upper = tok.upper()
        if upper in _NOISE_TOKENS:
            continue
        if tok.isdigit() and len(tok) >= 3:
            continue
        lower = tok.lower()
        if lower in seen_lower:
            continue
        seen_lower.add(lower)
        tokens.append(tok)

    cleaned = " ".join(tokens).strip()
    return cleaned if cleaned else raw_description.strip()[:120]


def make_normalized_key(name: str) -> str:
    key = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    return key[:120] or "unknown_merchant"


def normalize_merchant(
    raw_description: str,
    existing_merchants: dict[str, tuple[str, str | None]] | None = None,
) -> NormalizedMerchant:
    """
    Normalize a raw bank narration into a canonical merchant name and key.

    `existing_merchants` maps `normalized_key -> (canonical_name, default_category_slug)`.
    """
    cleaned = clean_narration(raw_description)
    search_space = f"{raw_description.lower()} {cleaned.lower()}"

    for patterns, canonical_name, norm_key, cat_slug in CANONICAL_PATTERNS:
        if any(pat in search_space for pat in patterns):
            return NormalizedMerchant(
                canonical_name=canonical_name,
                normalized_key=norm_key,
                clean_description=cleaned,
                suggested_category_slug=cat_slug,
            )

    if existing_merchants:
        choices = {key: val[0] for key, val in existing_merchants.items()}
        match = process.extractOne(
            cleaned,
            choices,
            scorer=fuzz.token_sort_ratio,
            processor=utils.default_process,
            score_cutoff=86,
        )
        if match is not None:
            _matched_name, _score, matched_key = match
            canonical_name, cat_slug = existing_merchants[matched_key]
            return NormalizedMerchant(
                canonical_name=canonical_name,
                normalized_key=matched_key,
                clean_description=cleaned,
                suggested_category_slug=cat_slug,
            )

    # Title-case fallback using up to first 4 meaningful words
    words = cleaned.split()[:4]
    fallback_name = " ".join(w.capitalize() for w in words)
    fallback_name = fallback_name[:120] or "Unknown Merchant"
    return NormalizedMerchant(
        canonical_name=fallback_name,
        normalized_key=make_normalized_key(fallback_name),
        clean_description=cleaned,
        suggested_category_slug=None,
    )
