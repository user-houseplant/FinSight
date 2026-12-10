from dataclasses import dataclass, field
from decimal import Decimal
from uuid import UUID

from app.models.ledger import UserMerchantRule
from app.services.merchant_normalizer import NormalizedMerchant
from app.services.ml_categorizer import predict_category_ml

_TRANSFER_KEYWORDS = (
    "transfer to own", "self transfer", "own account", "credit card bill",
    "cc payment", "card payment", "hdfc card", "icici card", "sbi card",
    "axis card", "amex payment", "imps self", "neft self", "upi-self",
    "to savings", "from savings", "internal transfer",
)
_REFUND_KEYWORDS = (
    "refund", "reversal", "rev-", "cashback", "chargeback", "return credit",
)
_INCOME_KEYWORDS = (
    "salary", "payroll", "stipend", "bonus", "dividend", "interest credit",
    "int.pd", "int pd", "freelance", "consulting fee", "neft cr", "inward",
)

# Keyword rules for deterministic baseline & fallback
_CATEGORY_KEYWORD_RULES: list[tuple[tuple[str, ...], str, float]] = [
    (("salary", "payroll", "stipend", "dividend", "interest credit", "int.pd"), "salary-income", 0.92),
    (("rent", "lease", "landlord", "nobroker", "society maint", "mygate"), "rent-housing", 0.88),
    (("emi", "loan", "instalment", "installment", "mortgage", "bajaj finserv"), "emi-loans", 0.88),
    (("electricity", "water bill", "gas bill", "broadband", "internet", "recharge", "mobile bill", "bescom", "dth"), "utilities", 0.85),
    (("grocery", "groceries", "supermarket", "mart", "vegetables", "dairy", "milk"), "groceries", 0.82),
    (("restaurant", "cafe", "coffee", "bakery", "dining", "pizza", "biryani", "burger", "tea"), "food-dining", 0.80),
    (("flight", "airline", "train", "railway", "cab", "taxi", "metro", "fuel", "petrol", "diesel", "hotel", "toll"), "transport-travel", 0.82),
    (("pharmacy", "chemist", "hospital", "clinic", "doctor", "medical", "diagnostic", "health", "gym"), "healthcare", 0.83),
    (("subscription", "membership", "renewal", "streaming", "cloud storage"), "subscriptions", 0.82),
    (("movie", "cinema", "concert", "theatre", "gaming", "bowling"), "entertainment", 0.80),
    (("sip", "mutual fund", "stocks", "demat", "ppf", "nps", "investment"), "investments", 0.88),
    (("mall", "apparel", "fashion", "electronics", "store", "retail"), "shopping", 0.76),
]


@dataclass(frozen=True)
class ClassificationResult:
    txn_type: str  # income | expense | internal_transfer | refund
    category_slug: str
    confidence: float
    explanation: str
    model_name: str = "RuleEngine"
    top_factors: list[dict[str, float | str]] = field(default_factory=list)


def classify_transaction(
    raw_description: str,
    clean_description: str,
    direction: str,
    amount: Decimal | float,
    normalized_merchant: NormalizedMerchant,
    user_rules: list[UserMerchantRule] | None = None,
    category_id_to_slug: dict[UUID, str] | None = None,
    day_of_month: int = 15,
    use_ml: bool = True,
) -> ClassificationResult:
    """
    Classify transaction type and category using:
    1) User-learned merchant overrides
    2) Explicit transfer / refund / income type detection & canonical merchants
    3) Calibrated ML classifier with feature attribution (when enabled & trained)
    4) Deterministic keyword fallback
    """
    amt_dec = amount if isinstance(amount, Decimal) else Decimal(str(amount))
    haystack = f"{raw_description} {clean_description}".lower()

    # 1. Explicit user-learned merchant rules first
    if user_rules and category_id_to_slug:
        for rule in user_rules:
            matched = (
                (rule.match_type == "exact_merchant" and rule.match_value == normalized_merchant.normalized_key)
                or (rule.match_type == "contains" and rule.match_value.lower() in haystack)
            )
            if matched and rule.category_id in category_id_to_slug:
                cat_slug = category_id_to_slug[rule.category_id]
                txn_type = rule.txn_type_override or (
                    "transfer" if cat_slug == "transfers" else ("income" if direction == "credit" else "expense")
                )
                return ClassificationResult(
                    txn_type="internal_transfer" if txn_type == "transfer" else txn_type,
                    category_slug=cat_slug,
                    confidence=0.99,
                    explanation=f"Matched your saved rule for {normalized_merchant.canonical_name}",
                    model_name="UserMerchantRule",
                    top_factors=[{"feature": f"saved rule ({normalized_merchant.canonical_name})", "contribution": 1.0}],
                )

    # 2. Identify non-standard transaction types (transfers, refunds, credits)
    if any(kw in haystack for kw in _TRANSFER_KEYWORDS):
        return ClassificationResult(
            txn_type="internal_transfer",
            category_slug="transfers",
            confidence=0.92,
            explanation="Detected internal or credit card transfer narration",
            model_name="TypeRule",
            top_factors=[{"feature": "internal/card transfer narration", "contribution": 0.92}],
        )

    if direction == "credit":
        if any(kw in haystack for kw in _REFUND_KEYWORDS):
            cat_slug = normalized_merchant.suggested_category_slug or "shopping"
            return ClassificationResult(
                txn_type="refund",
                category_slug=cat_slug,
                confidence=0.90,
                explanation=f"Detected refund/cashback credit from {normalized_merchant.canonical_name}",
                model_name="TypeRule",
                top_factors=[{"feature": "refund/cashback keyword", "contribution": 0.90}],
            )
        if any(kw in haystack for kw in _INCOME_KEYWORDS) or amt_dec >= Decimal("10000.00"):
            return ClassificationResult(
                txn_type="income",
                category_slug="salary-income",
                confidence=0.88 if any(kw in haystack for kw in _INCOME_KEYWORDS) else 0.72,
                explanation="Detected recurring/salary or credit inflow",
                model_name="TypeRule",
                top_factors=[{"feature": "credit inflow pattern", "contribution": 0.85}],
            )
        if normalized_merchant.suggested_category_slug:
            return ClassificationResult(
                txn_type="refund",
                category_slug=normalized_merchant.suggested_category_slug,
                confidence=0.72,
                explanation=f"Credit from merchant {normalized_merchant.canonical_name}",
                model_name="TypeRule",
                top_factors=[{"feature": f"merchant credit ({normalized_merchant.canonical_name})", "contribution": 0.72}],
            )
        return ClassificationResult(
            txn_type="income",
            category_slug="salary-income",
            confidence=0.58,
            explanation="Unlabelled credit inflow (low confidence)",
            model_name="TypeRule",
        )

    # 3. High-precision canonical merchant match
    if use_ml and normalized_merchant.suggested_category_slug:
        return ClassificationResult(
            txn_type="expense",
            category_slug=normalized_merchant.suggested_category_slug,
            confidence=0.94,
            explanation=f"Matched canonical merchant '{normalized_merchant.canonical_name}'",
            model_name="CanonicalDictionary",
            top_factors=[{"feature": f"canonical merchant ({normalized_merchant.canonical_name})", "contribution": 0.94}],
        )

    # 4. Trained ML classifier for unseen / long-tail merchants & descriptions
    if use_ml:
        ml_pred = predict_category_ml(
            raw_description=raw_description,
            clean_description=clean_description,
            direction=direction,
            amount=amt_dec,
            day_of_month=day_of_month,
        )
        if ml_pred is not None:
            txn_type = "internal_transfer" if ml_pred.category_slug == "transfers" else (
                "income" if ml_pred.category_slug == "salary-income" and direction == "credit" else "expense"
            )
            return ClassificationResult(
                txn_type=txn_type,
                category_slug=ml_pred.category_slug,
                confidence=ml_pred.confidence,
                explanation=ml_pred.explanation,
                model_name=ml_pred.model_name,
                top_factors=ml_pred.top_factors,
            )

    # 5. Keyword baseline / fallback (also used when benchmarking RuleKeywordBaseline)
    if normalized_merchant.suggested_category_slug:
        return ClassificationResult(
            txn_type="expense",
            category_slug=normalized_merchant.suggested_category_slug,
            confidence=0.93,
            explanation=f"Matched known merchant '{normalized_merchant.canonical_name}'",
            model_name="RuleKeywordBaseline",
        )

    for keywords, cat_slug, conf in _CATEGORY_KEYWORD_RULES:
        if any(kw in haystack for kw in keywords):
            return ClassificationResult(
                txn_type="expense",
                category_slug=cat_slug,
                confidence=conf,
                explanation=f"Matched keyword pattern for {cat_slug}",
                model_name="RuleKeywordBaseline",
                top_factors=[{"feature": f"keyword rule ({cat_slug})", "contribution": conf}],
            )

    if amt_dec >= Decimal("15000.00") and amt_dec % Decimal("500.00") == Decimal("0.00"):
        return ClassificationResult(
            txn_type="expense",
            category_slug="rent-housing",
            confidence=0.52,
            explanation="Large round debit; flagged for review",
            model_name="RuleKeywordBaseline",
        )

    return ClassificationResult(
        txn_type="expense",
        category_slug="other",
        confidence=0.40,
        explanation="Unrecognized merchant; flagged for review",
        model_name="RuleKeywordBaseline",
    )
