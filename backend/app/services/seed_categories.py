from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.ledger import Category

SYSTEM_CATEGORIES: list[dict[str, str]] = [
    {"name": "Salary & Income", "slug": "salary-income", "essential_type": "income", "color_hex": "#10b981"},
    {"name": "Rent & Housing", "slug": "rent-housing", "essential_type": "essential", "color_hex": "#0f766e"},
    {"name": "Groceries", "slug": "groceries", "essential_type": "essential", "color_hex": "#14b8a6"},
    {"name": "Utilities", "slug": "utilities", "essential_type": "essential", "color_hex": "#0284c7"},
    {"name": "EMI & Loans", "slug": "emi-loans", "essential_type": "essential", "color_hex": "#4f46e5"},
    {"name": "Healthcare", "slug": "healthcare", "essential_type": "essential", "color_hex": "#e11d48"},
    {"name": "Food & Dining", "slug": "food-dining", "essential_type": "discretionary", "color_hex": "#f97316"},
    {"name": "Transport & Travel", "slug": "transport-travel", "essential_type": "discretionary", "color_hex": "#f59e0b"},
    {"name": "Shopping", "slug": "shopping", "essential_type": "discretionary", "color_hex": "#ec4899"},
    {"name": "Entertainment", "slug": "entertainment", "essential_type": "discretionary", "color_hex": "#8b5cf6"},
    {"name": "Subscriptions", "slug": "subscriptions", "essential_type": "discretionary", "color_hex": "#6366f1"},
    {"name": "Investments", "slug": "investments", "essential_type": "essential", "color_hex": "#059669"},
    {"name": "Transfers", "slug": "transfers", "essential_type": "transfer", "color_hex": "#64748b"},
    {"name": "Other", "slug": "other", "essential_type": "discretionary", "color_hex": "#94a3b8"},
]


def seed_system_categories(db: Session) -> None:
    """Ensure built-in FinSight categories exist without duplicating rows."""
    existing_slugs = set(db.scalars(select(Category.slug)).all())
    added = False
    for item in SYSTEM_CATEGORIES:
        if item["slug"] not in existing_slugs:
            db.add(Category(**item, is_system=True))
            added = True
    if added:
        db.commit()
