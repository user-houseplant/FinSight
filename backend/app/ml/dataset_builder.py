import random
from dataclasses import dataclass

import pandas as pd

from app.services.merchant_normalizer import clean_narration


@dataclass(frozen=True)
class MerchantTemplate:
    merchant_group: str
    category_slug: str
    narrations: tuple[str, ...]
    amount_range: tuple[int, int]
    direction: str = "debit"
    day_range: tuple[int, int] = (1, 28)
    round_step: int = 1


# Diverse merchant families across categories so StratifiedGroupKFold tests unseen brands!
TEMPLATES: list[MerchantTemplate] = [
    # Food & Dining
    MerchantTemplate("swiggy", "food-dining", ("UPI/{ref}/SWIGGY/swiggy@okaxis", "SWIGGY ORDER FOOD DELIVERY"), (180, 950)),
    MerchantTemplate("zomato", "food-dining", ("UPI/{ref}/ZOMATO/zomato@okicici", "ZOMATO MEDIA ORDER ONLINE"), (200, 1100)),
    MerchantTemplate("starbucks", "food-dining", ("POS {card} STARBUCKS COFFEE BLR", "TATA STARBUCKS CAFE"), (280, 750)),
    MerchantTemplate("third_wave", "food-dining", ("POS {card} THIRD WAVE COFFEE ROASTERS", "UPI/{ref}/THIRD WAVE CAFE"), (220, 650)),
    MerchantTemplate("blue_tokai", "food-dining", ("UPI/{ref}/BLUE TOKAI COFFEE", "POS {card} BLUE TOKAI CAFE"), (240, 700)),
    MerchantTemplate("dominos", "food-dining", ("POS {card} DOMINOS PIZZA INDIA", "UPI/{ref}/JUBILANT FOODWORKS DOMINOS"), (350, 1200)),
    MerchantTemplate("brik_oven", "food-dining", ("POS {card} BRIK OVEN KITCHEN BLR", "UPI/{ref}/BRIK OVEN PIZZA"), (600, 1900)),
    MerchantTemplate("truffles", "food-dining", ("POS {card} TRUFFLES RESTAURANT BLR", "UPI/{ref}/TRUFFLES BURGER"), (450, 1500)),
    MerchantTemplate("haldirams", "food-dining", ("UPI/{ref}/HALDIRAMS SNACKS RESTAURANT", "POS {card} HALDIRAMS"), (180, 850)),
    MerchantTemplate("darshini_tiffins", "food-dining", ("UPI/{ref}/UDUPI TIFFIN CORNER", "UPI/{ref}/SRI SAGAR HOTEL"), (80, 320)),
    MerchantTemplate("chaayos", "food-dining", ("UPI/{ref}/CHAAYOS TEA CAFE", "POS {card} CHAAYOS"), (160, 480)),
    MerchantTemplate("barbeque_nation", "food-dining", ("POS {card} BARBEQUE NATION HOSPITALITY", "BARBEQUE NATION DINING"), (1400, 3800)),

    # Groceries
    MerchantTemplate("blinkit", "groceries", ("UPI/{ref}/BLINKIT/blinkit@okhdfcbank", "BLINKIT GROFERS GROCERY"), (320, 1800)),
    MerchantTemplate("zepto", "groceries", ("UPI/{ref}/ZEPTO/zepto@ybl", "ZEPTO KIRANA GROCERIES"), (280, 1650)),
    MerchantTemplate("bigbasket", "groceries", ("UPI/{ref}/BIGBASKET/bigbasket@okicici", "BIGBASKET DAILY GROCERY"), (750, 3400)),
    MerchantTemplate("instamart", "groceries", ("UPI/{ref}/SWIGGY INSTAMART/instamart@okaxis", "INSTAMART GROCERY"), (350, 1750)),
    MerchantTemplate("dmart", "groceries", ("POS {card} AVENUE SUPERMARTS DMART", "UPI/{ref}/DMART SUPERMARKET"), (1100, 4800)),
    MerchantTemplate("reliance_fresh", "groceries", ("POS {card} RELIANCE SMART SUPERMARKET", "UPI/{ref}/RELIANCE FRESH"), (450, 2200)),
    MerchantTemplate("nilgiris", "groceries", ("POS {card} NILGIRIS DAIRY MART", "UPI/{ref}/NILGIRIS SUPERMARKET"), (250, 1400)),
    MerchantTemplate("nandini_milk", "groceries", ("UPI/{ref}/NANDINI MILK PARLOUR", "UPI/{ref}/LOCAL VEGETABLE DAIRY MART"), (120, 650)),
    MerchantTemplate("natures_basket", "groceries", ("POS {card} NATURES BASKET GROCERY", "GODREJ NATURES BASKET"), (850, 3200)),

    # Rent & Housing
    MerchantTemplate("landlord_neft", "rent-housing", ("NEFT-{ifsc}-LANDLORD HOUSE RENT", "NEFT-{ifsc}-MONTHLY APARTMENT RENT"), (18000, 45000), day_range=(1, 6), round_step=500),
    MerchantTemplate("nobroker_rent", "rent-housing", ("UPI/{ref}/NOBROKER PAY RENT", "NOBROKER HOUSING RENT"), (16000, 42000), day_range=(1, 7), round_step=500),
    MerchantTemplate("mygate_maint", "rent-housing", ("UPI/{ref}/MYGATE SOCIETY MAINTENANCE", "APARTMENT MAINTENANCE CHARGES"), (2500, 7500), day_range=(1, 10), round_step=100),
    MerchantTemplate("cred_rent", "rent-housing", ("POS {card} CRED RENT PAY", "FLAT LEASE DEPOSIT RENT"), (20000, 48000), day_range=(1, 5), round_step=1000),
    MerchantTemplate("urban_company_home", "rent-housing", ("UPI/{ref}/URBAN COMPANY PLUMBING REPAIR", "HOUSEHOLD MAINTENANCE REPAIR"), (500, 2800)),

    # Utilities
    MerchantTemplate("bescom", "utilities", ("UPI/{ref}/BESCOM ELECTRICITY BILL", "BESCOM POWER UTILITY"), (950, 3800), day_range=(5, 16)),
    MerchantTemplate("tata_power", "utilities", ("UPI/{ref}/TATA POWER ELECTRICITY", "TATA POWER UTILITY BILL"), (1100, 4100), day_range=(5, 16)),
    MerchantTemplate("airtel", "utilities", ("UPI/{ref}/AIRTEL FIBER BROADBAND", "BHARTI AIRTEL POSTPAID RECHARGE"), (699, 1799), day_range=(8, 20)),
    MerchantTemplate("jio", "utilities", ("UPI/{ref}/JIOFIBER INTERNET BILL", "RELIANCE JIO MOBILE RECHARGE"), (399, 1499), day_range=(8, 22)),
    MerchantTemplate("act_fibernet", "utilities", ("UPI/{ref}/ACT FIBERNET BROADBAND", "ATRIA CONVERGENCE INTERNET"), (899, 1599), day_range=(5, 18)),
    MerchantTemplate("indane_gas", "utilities", ("UPI/{ref}/INDANE LPG GAS CYLINDER", "BHARAT GAS UTILITY BILL"), (850, 1150)),
    MerchantTemplate("bwssb_water", "utilities", ("UPI/{ref}/BWSSB WATER SUPPLY BILL", "MUNICIPAL WATER UTILITY"), (350, 1200), day_range=(5, 18)),

    # Transport & Travel
    MerchantTemplate("uber", "transport-travel", ("UPI/{ref}/UBER INDIA RIDES", "UBER TRIP CAB"), (140, 820)),
    MerchantTemplate("ola", "transport-travel", ("UPI/{ref}/OLA CABS ANI TECH", "OLA RIDE TAXI"), (130, 760)),
    MerchantTemplate("rapido", "transport-travel", ("UPI/{ref}/RAPIDO BIKE TAXI", "RAPIDO AUTO RIDE"), (60, 260)),
    MerchantTemplate("namma_metro", "transport-travel", ("UPI/{ref}/BMRCL METRO CARD RECHARGE", "DELHI METRO RAIL SMART CARD"), (100, 500), round_step=50),
    MerchantTemplate("indigo", "transport-travel", ("POS {card} INDIGO AIRLINES FLIGHT", "INTERGLOBE AVIATION AIRLINE"), (3800, 14500)),
    MerchantTemplate("irctc", "transport-travel", ("UPI/{ref}/IRCTC RAILWAYS TICKET", "IRCTC TRAIN BOOKING"), (450, 3200)),
    MerchantTemplate("makemytrip", "transport-travel", ("POS {card} MAKEMYTRIP HOTEL FLIGHT", "UPI/{ref}/MMT TRAVEL BOOKING"), (2400, 16000)),
    MerchantTemplate("iocl_fuel", "transport-travel", ("POS {card} INDIAN OIL PETROL PUMP", "UPI/{ref}/HPCL FUEL STATION"), (500, 3500), round_step=50),
    MerchantTemplate("fastag", "transport-travel", ("UPI/{ref}/NHAI FASTAG TOLL RECHARGE", "NETC FASTAG HIGHWAY TOLL"), (200, 1000), round_step=100),

    # Shopping
    MerchantTemplate("amazon", "shopping", ("POS {card} AMAZON INDIA RETAIL", "UPI/{ref}/AMZN MKTP SHOPPING"), (499, 9500)),
    MerchantTemplate("flipkart", "shopping", ("UPI/{ref}/FLIPKART INTERNET RETAIL", "POS {card} FLIPKART SHOPPING"), (599, 12000)),
    MerchantTemplate("myntra", "shopping", ("UPI/{ref}/MYNTRA FASHION APPAREL", "POS {card} MYNTRA DESIGNS"), (899, 5500)),
    MerchantTemplate("ajio", "shopping", ("POS {card} AJIO CLOTHING STORE", "UPI/{ref}/AJIO RETAIL"), (799, 4500)),
    MerchantTemplate("croma", "shopping", ("POS {card} CROMA ELECTRONICS STORE", "INFINITI RETAIL CROMA"), (1500, 22000)),
    MerchantTemplate("decathlon", "shopping", ("POS {card} DECATHLON SPORTS INDIA", "UPI/{ref}/DECATHLON STORE"), (799, 6800)),
    MerchantTemplate("nykaa", "shopping", ("UPI/{ref}/NYKAA BEAUTY RETAIL", "POS {card} NYKAA STORE"), (550, 3800)),
    MerchantTemplate("ikea", "shopping", ("POS {card} IKEA HOME FURNISHING", "IKEA RETAIL STORE"), (1200, 14000)),
    MerchantTemplate("westside", "shopping", ("POS {card} TRENT WESTSIDE APPAREL", "ZUDIO FASHION RETAIL"), (800, 4200)),

    # Subscriptions
    MerchantTemplate("netflix", "subscriptions", ("POS {card} NETFLIX.COM SUBSCRIPTION", "NETFLIX STREAMING MONTHLY"), (199, 649), day_range=(10, 20)),
    MerchantTemplate("spotify", "subscriptions", ("POS {card} SPOTIFY INDIA PREMIUM", "UPI/{ref}/SPOTIFY RENEWAL"), (119, 179), day_range=(12, 22)),
    MerchantTemplate("youtube", "subscriptions", ("POS {card} GOOGLE YOUTUBE PREMIUM", "YOUTUBE MEMBERSHIP"), (129, 189), day_range=(8, 22)),
    MerchantTemplate("apple_icloud", "subscriptions", ("POS {card} APPLE SERVICES ICLOUD", "APPLE.COM/BILL SUBSCRIPTION"), (75, 749), day_range=(1, 25)),
    MerchantTemplate("amazon_prime", "subscriptions", ("POS {card} AMAZON PRIME MEMBERSHIP", "PRIME VIDEO SUBSCRIPTION"), (299, 1499), day_range=(1, 25)),
    MerchantTemplate("hotstar", "subscriptions", ("UPI/{ref}/JIOHOTSTAR SUBSCRIPTION", "DISNEY HOTSTAR RENEWAL"), (299, 1499)),
    MerchantTemplate("openai_sub", "subscriptions", ("POS {card} OPENAI CHATGPT SUBSCRIPTION", "CLOUD AI SUBSCRIPTION RENEWAL"), (1650, 1950)),

    # Entertainment
    MerchantTemplate("bookmyshow", "entertainment", ("UPI/{ref}/BOOKMYSHOW MOVIE TICKETS", "POS {card} BOOKMYSHOW CONCERT"), (350, 2400)),
    MerchantTemplate("pvr_inox", "entertainment", ("POS {card} PVR INOX CINEMAS", "UPI/{ref}/PVR MULTIPLEX MOVIE"), (450, 1800)),
    MerchantTemplate("steam_games", "entertainment", ("POS {card} STEAM GAMES STORE", "PLAYSTATION GAMING STORE"), (499, 3999)),
    MerchantTemplate("wonderla", "entertainment", ("POS {card} WONDERLA AMUSEMENT PARK", "BOWLING ARCADE ENTERTAINMENT"), (900, 3600)),

    # Healthcare
    MerchantTemplate("apollo", "healthcare", ("UPI/{ref}/APOLLO PHARMACY MEDICAL", "POS {card} APOLLO HOSPITALS"), (280, 4500)),
    MerchantTemplate("tata_1mg", "healthcare", ("UPI/{ref}/TATA 1MG PHARMACY LABS", "1MG DIAGNOSTICS HEALTH"), (350, 3200)),
    MerchantTemplate("pharmeasy", "healthcare", ("UPI/{ref}/PHARMEASY MEDICINES", "NETMEDS PHARMACY CHEMIST"), (240, 2200)),
    MerchantTemplate("practo", "healthcare", ("UPI/{ref}/PRACTO DOCTOR CONSULTATION", "CLINIC HEALTH CHECKUP"), (500, 2500)),
    MerchantTemplate("cult_fit", "healthcare", ("POS {card} CULT.FIT FITNESS GYM", "CUREFIT WELLNESS MEMBERSHIP"), (1499, 4500)),
    MerchantTemplate("manipal_hosp", "healthcare", ("POS {card} MANIPAL HOSPITAL CLINIC", "FORTIS DIAGNOSTIC MEDICAL"), (1200, 12000)),

    # EMI & Loans
    MerchantTemplate("hdfc_emi", "emi-loans", ("ACH-DR-HDFC HOME LOAN EMI 009182", "ACH-DR-HOUSING LOAN INSTALMENT"), (12000, 38000), day_range=(3, 8), round_step=100),
    MerchantTemplate("icici_car_emi", "emi-loans", ("ACH-DR-ICICI AUTO LOAN EMI", "NACH-CAR LOAN INSTALLMENT"), (8500, 22000), day_range=(4, 10), round_step=100),
    MerchantTemplate("bajaj_finserv", "emi-loans", ("ACH-DR-BAJAJ FINSERV CONSUMER EMI", "NACH-BAJAJ FINANCE LOAN EMI"), (2200, 9500), day_range=(2, 7), round_step=50),
    MerchantTemplate("education_loan", "emi-loans", ("ACH-DR-SBI EDUCATION LOAN EMI", "STUDENT LOAN INSTALLMENT"), (6500, 16000), day_range=(1, 10), round_step=100),

    # Investments
    MerchantTemplate("zerodha", "investments", ("UPI/{ref}/ZERODHA COIN MUTUAL FUND SIP", "ZERODHA BROKING DEMAT"), (5000, 30000), day_range=(5, 15), round_step=500),
    MerchantTemplate("groww", "investments", ("UPI/{ref}/GROWW MUTUAL FUND SIP", "GROWW INVEST STOCKS"), (3000, 25000), day_range=(5, 15), round_step=500),
    MerchantTemplate("kuvera", "investments", ("ACH-DR-KUVERA SIP MUTUAL FUND", "PPF NPS INVESTMENT DEPOSIT"), (4000, 20000), day_range=(1, 15), round_step=500),
    MerchantTemplate("icici_pru_mf", "investments", ("NACH-ICICI PRUDENTIAL MUTUAL FUND", "HDFC AMC SIP INVESTMENT"), (5000, 25000), day_range=(5, 15), round_step=500),

    # Salary & Income
    MerchantTemplate("employer_salary", "salary-income", ("NEFT CR-{ifsc}-NEXUS TECH PVT LTD-SALARY", "NEFT CR-{ifsc}-MONTHLY PAYROLL SALARY"), (55000, 195000), direction="credit", day_range=(1, 3), round_step=500),
    MerchantTemplate("consulting_income", "salary-income", ("NEFT CR-{ifsc}-CONSULTING FEE INWARD", "IMPS CR-FREELANCE DESIGN INVOICE"), (18000, 85000), direction="credit", day_range=(5, 25), round_step=500),
    MerchantTemplate("bank_interest", "salary-income", ("INT.PD QUARTERLY SAVINGS INTEREST CREDIT", "DIVIDEND PAYOUT CREDIT"), (450, 4200), direction="credit", day_range=(25, 28)),

    # Transfers
    MerchantTemplate("cc_bill_pay", "transfers", ("HDFC BANK CREDIT CARD BILL PAYMENT", "CRED CREDIT CARD PAYMENT SELF"), (6000, 45000), day_range=(15, 26), round_step=100),
    MerchantTemplate("own_account_xfer", "transfers", ("IMPS SELF TRANSFER TO OWN SAVINGS", "UPI-SELF INTERNAL TRANSFER OWN ACCOUNT"), (5000, 50000), day_range=(1, 28), round_step=500),
]


def build_benchmark_dataframe(samples_per_template: int = 32, seed: int = 2026) -> pd.DataFrame:
    """
    Build a deterministic, merchant-grouped labeled dataset of bank narrations
    for unbiased StratifiedGroupKFold model comparison.
    """
    rng = random.Random(seed)
    rows: list[dict] = []

    for tmpl in TEMPLATES:
        for _ in range(samples_per_template):
            pattern = rng.choice(tmpl.narrations)
            ref = str(rng.randint(100000000000, 999999999999))
            card = f"{rng.randint(4000, 5999)}XXXX{rng.randint(1000, 9999)}"
            ifsc = f"{rng.choice(['HDFC', 'ICIC', 'SBIN', 'UTIB'])}000{rng.randint(1000, 9999)}"
            raw_text = pattern.format(ref=ref, card=card, ifsc=ifsc)

            # Inject occasional city/noise suffix variations
            if rng.random() < 0.25:
                raw_text = f"{raw_text} {rng.choice(['BLR', 'MUM', 'DEL', 'HYD', 'IND'])}"

            lo, hi = tmpl.amount_range
            raw_amt = rng.randint(lo, hi)
            if tmpl.round_step > 1:
                raw_amt = max(lo, (raw_amt // tmpl.round_step) * tmpl.round_step)
            dom = rng.randint(tmpl.day_range[0], tmpl.day_range[1])

            rows.append({
                "raw_text": raw_text,
                "clean_text": clean_narration(raw_text),
                "amount": float(raw_amt),
                "direction": tmpl.direction,
                "day_of_month": dom,
                "category_slug": tmpl.category_slug,
                "merchant_group": tmpl.merchant_group,
            })

    df = pd.DataFrame(rows)
    return df.sample(frac=1.0, random_state=seed).reset_index(drop=True)
