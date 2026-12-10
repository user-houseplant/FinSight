import hashlib
import random
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.intelligence import FinancialGoal, Insight, SimulationScenario
from app.models.ledger import Category, Merchant, RecurringGroup, Transaction
from app.models.user import Account, UploadBatch, User
from app.services.categorizer import classify_transaction
from app.services.merchant_normalizer import normalize_merchant


def _month_iter(end_date: date, months: int) -> list[tuple[int, int]]:
    items: list[tuple[int, int]] = []
    year, month = end_date.year, end_date.month
    for _ in range(months):
        items.append((year, month))
        month -= 1
        if month == 0:
            month = 12
            year -= 1
    items.reverse()
    return items


def _safe_day(year: int, month: int, day: int) -> date:
    if month == 12:
        last_day = 31
    else:
        last_day = (date(year, month + 1, 1) - timedelta(days=1)).day
    return date(year, month, min(day, last_day))


def seed_demo_workspace(db: Session, user: User, reset: bool = False) -> dict[str, int]:
    """
    Generate an isolated, deterministic 12-month synthetic INR personal finance dataset
    for the given user (`is_demo=True`). Never touches real user transactions.
    """
    existing_tx_count = (
        db.query(Transaction)
        .filter(Transaction.user_id == user.id, Transaction.is_demo.is_(True))
        .count()
    )
    if existing_tx_count > 0 and not reset:
        return {"accounts_created": 0, "transactions_created": 0}

    if reset:
        db.execute(delete(Insight).where(Insight.user_id == user.id, Insight.is_demo.is_(True)))
        db.execute(delete(SimulationScenario).where(SimulationScenario.user_id == user.id, SimulationScenario.is_demo.is_(True)))
        db.execute(delete(FinancialGoal).where(FinancialGoal.user_id == user.id, FinancialGoal.is_demo.is_(True)))
        db.execute(delete(Transaction).where(Transaction.user_id == user.id, Transaction.is_demo.is_(True)))
        db.execute(delete(RecurringGroup).where(RecurringGroup.user_id == user.id, RecurringGroup.is_demo.is_(True)))
        db.execute(delete(UploadBatch).where(UploadBatch.user_id == user.id, UploadBatch.is_demo.is_(True)))
        db.execute(delete(Account).where(Account.user_id == user.id, Account.is_demo.is_(True)))
        db.flush()

    rng = random.Random(42)  # Deterministic demo ledger
    today = date.today()

    savings_acc = Account(
        user_id=user.id,
        name="HDFC Salary Savings (Demo)",
        account_type="savings",
        institution="HDFC Bank",
        currency="INR",
        current_balance=Decimal("248650.00"),
        balance_as_of_date=today,
        is_demo=True,
    )
    cc_acc = Account(
        user_id=user.id,
        name="HDFC Regalia Card (Demo)",
        account_type="credit_card",
        institution="HDFC Bank",
        currency="INR",
        current_balance=Decimal("-18420.00"),
        balance_as_of_date=today,
        is_demo=True,
    )
    db.add_all([savings_acc, cc_acc])
    db.flush()

    batch = UploadBatch(
        user_id=user.id,
        account_id=savings_acc.id,
        filename="finsight_demo_12m_inr.csv",
        file_sha256=hashlib.sha256(f"demo-{user.id}".encode()).hexdigest(),
        bank_format="hdfc_india",
        total_rows=0,
        inserted_rows=0,
        duplicate_rows=0,
        status="completed",
        is_demo=True,
    )
    db.add(batch)
    db.flush()

    categories_by_slug = {
        cat.slug: cat for cat in db.scalars(select(Category)).all()
    }
    merchants_by_key = {
        m.normalized_key: m for m in db.scalars(select(Merchant)).all()
    }

    raw_events: list[tuple[date, Account, str, Decimal, str]] = []
    months = _month_iter(today, 12)

    for idx, (yr, mo) in enumerate(months):
        # Fixed monthly income & commitments
        raw_events.append((_safe_day(yr, mo, 1), savings_acc, "NEFT CR-HDFC0009911-NEXUS TECH INDIA PVT LTD-SALARY", Decimal("115000.00"), "credit"))
        raw_events.append((_safe_day(yr, mo, 3), savings_acc, "NEFT-ICIC0000451-LANDLORD RENT KORAMANGALA", Decimal("28000.00"), "debit"))
        raw_events.append((_safe_day(yr, mo, 5), savings_acc, "ACH-DR-HDFC HOME LOAN EMI 009182", Decimal("14500.00"), "debit"))
        raw_events.append((_safe_day(yr, mo, 7), savings_acc, "UPI/9012345611/ZERODHA COIN/zerodha@icici/SIP", Decimal("15000.00"), "debit"))

        # Utilities with slight summer seasonality
        elec_base = Decimal("2100.00") if mo in (3, 4, 5, 6) else Decimal("1450.00")
        elec_amt = elec_base + Decimal(str(rng.randint(-180, 290)))
        raw_events.append((_safe_day(yr, mo, 10), savings_acc, "UPI/8823100291/BESCOM ELECTRICITY/bescom@sbi", elec_amt, "debit"))
        raw_events.append((_safe_day(yr, mo, 12), savings_acc, "UPI/7712908812/AIRTEL FIBER/airtel@okicici", Decimal("1179.00"), "debit"))

        # Subscriptions (Netflix hikes from 499 -> 649 in last 4 months for price-creep detection!)
        netflix_amt = Decimal("649.00") if idx >= 8 else Decimal("499.00")
        raw_events.append((_safe_day(yr, mo, 14), cc_acc, "POS 4386XXXX1920 NETFLIX.COM MUMBAI", netflix_amt, "debit"))
        raw_events.append((_safe_day(yr, mo, 18), cc_acc, "POS 4386XXXX1920 SPOTIFY INDIA", Decimal("119.00"), "debit"))

        # Credit card internal bill payment transfer
        raw_events.append((_safe_day(yr, mo, 22), savings_acc, "HDFC BANK CREDIT CARD BILL PAYMENT", Decimal("18500.00"), "debit"))
        raw_events.append((_safe_day(yr, mo, 22), cc_acc, "CREDIT CARD PAYMENT RECEIVED - SELF TRANSFER", Decimal("18500.00"), "credit"))

        # Weekly groceries (Blinkit / BigBasket)
        for wk_day in (4, 11, 19, 26):
            merchant_str = rng.choice([
                "UPI/4123987123/BLINKIT/blinkit@okhdfcbank",
                "UPI/4123987124/BIGBASKET/bigbasket@okicici",
                "UPI/4123987125/ZEPTO/zepto@ybl",
            ])
            amt = Decimal(str(rng.randint(650, 2150)))
            raw_events.append((_safe_day(yr, mo, wk_day), savings_acc, merchant_str, amt, "debit"))

        # Food & Dining (spike slightly in latest month to surface explainable insights!)
        dining_count = 9 if idx == 11 else rng.randint(5, 7)
        for _ in range(dining_count):
            d_day = rng.randint(2, 28)
            merchant_str = rng.choice([
                "UPI/5521901122/SWIGGY/swiggy@okaxis",
                "UPI/5521901123/ZOMATO/zomato@okicici",
                "POS 4386XXXX1920 THIRD WAVE COFFEE BLR",
                "POS 4386XXXX1920 STARBUCKS COFFEE BLR",
            ])
            amt = Decimal(str(rng.randint(240, 1150)))
            raw_events.append((_safe_day(yr, mo, d_day), cc_acc, merchant_str, amt, "debit"))

        # Transport (Uber)
        for _ in range(rng.randint(4, 6)):
            u_day = rng.randint(2, 27)
            amt = Decimal(str(rng.randint(180, 620)))
            raw_events.append((_safe_day(yr, mo, u_day), savings_acc, "UPI/3391002819/UBER INDIA/uber@okaxis", amt, "debit"))

        # Shopping & Healthcare
        if idx % 2 == 0 or idx == 11:
            raw_events.append((
                _safe_day(yr, mo, rng.randint(8, 25)),
                cc_acc,
                rng.choice(["POS 4386XXXX1920 AMAZON INDIA PAY", "UPI/6182910012/FLIPKART/flipkart@okaxis"]),
                Decimal(str(rng.randint(1400, 5800))),
                "debit",
            ))
        if idx % 3 == 1:
            raw_events.append((
                _safe_day(yr, mo, rng.randint(6, 20)),
                savings_acc,
                "UPI/7182901122/APOLLO PHARMACY/apollo@okicici",
                Decimal(str(rng.randint(480, 1850))),
                "debit",
            ))

        # Occasional seasonal travel & refund
        if idx in (4, 10):
            raw_events.append((_safe_day(yr, mo, 16), cc_acc, "POS 4386XXXX1920 INDIGO AIRLINES BLR", Decimal("7850.00"), "debit"))
        if idx == 10:
            raw_events.append((_safe_day(yr, mo, 21), cc_acc, "ZOMATO ORDER REFUND CREDIT", Decimal("640.00"), "credit"))

    # Filter out future dates beyond today
    raw_events = [ev for ev in raw_events if ev[0] <= today]

    occ_counts: dict[tuple[str, str, str], int] = {}
    inserted = 0

    for txn_dt, acc, raw_desc, amt, direction in raw_events:
        norm = normalize_merchant(raw_desc)
        merchant = merchants_by_key.get(norm.normalized_key)
        if merchant is None:
            default_cat = categories_by_slug.get(norm.suggested_category_slug or "")
            merchant = Merchant(
                canonical_name=norm.canonical_name,
                normalized_key=norm.normalized_key,
                default_category_id=default_cat.id if default_cat else None,
            )
            db.add(merchant)
            db.flush()
            merchants_by_key[norm.normalized_key] = merchant

        cls = classify_transaction(
            raw_description=raw_desc,
            clean_description=norm.clean_description,
            direction=direction,
            amount=amt,
            normalized_merchant=norm,
            day_of_month=txn_dt.day,
        )
        cat = categories_by_slug.get(cls.category_slug) or categories_by_slug.get("other")

        occ_key = (str(acc.id), txn_dt.isoformat(), f"{raw_desc}|{amt:.2f}|{direction}")
        occ_idx = occ_counts.get(occ_key, 0)
        occ_counts[occ_key] = occ_idx + 1
        dedup_hash = hashlib.sha256(f"demo|{user.id}|{occ_key}|{occ_idx}".encode()).hexdigest()

        tx = Transaction(
            user_id=user.id,
            account_id=acc.id,
            batch_id=batch.id,
            txn_date=txn_dt,
            raw_description=raw_desc,
            clean_description=norm.clean_description,
            merchant_id=merchant.id,
            amount=amt,
            direction=direction,
            txn_type=cls.txn_type,
            category_id=cat.id if cat else None,
            predicted_category_id=cat.id if cat else None,
            prediction_confidence=cls.confidence,
            is_category_overridden=False,
            dedup_hash=dedup_hash,
            is_demo=True,
            metadata_json={
                "explanation": cls.explanation,
                "ml_model": cls.model_name,
                "top_factors": cls.top_factors,
            },
        )
        db.add(tx)
        inserted += 1

    batch.total_rows = inserted
    batch.inserted_rows = inserted

    # Seed realistic Demo Savings Goals
    existing_goals = db.query(FinancialGoal).filter(FinancialGoal.user_id == user.id, FinancialGoal.is_demo.is_(True)).count()
    if existing_goals == 0:
        db.add_all([
            FinancialGoal(
                user_id=user.id,
                name="Emergency Cash Reserve",
                target_amount=Decimal("350000.00"),
                current_amount=Decimal("185000.00"),
                target_date=_safe_day(today.year + 1, today.month, 1),
                monthly_contribution=Decimal("20000.00"),
                priority=1,
                status="active",
                is_demo=True,
            ),
            FinancialGoal(
                user_id=user.id,
                name="Laptop & Travel Fund",
                target_amount=Decimal("100000.00"),
                current_amount=Decimal("32000.00"),
                target_date=_safe_day(today.year + (1 if today.month > 6 else 0), ((today.month + 5) % 12) + 1, 15),
                monthly_contribution=Decimal("12000.00"),
                priority=2,
                status="active",
                is_demo=True,
            ),
        ])

    db.commit()
    return {"accounts_created": 2, "transactions_created": inserted}
