import json
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

ARTIFACTS_DIR = Path(__file__).resolve().parent.parent / "ml" / "artifacts"
BUNDLE_PATH = ARTIFACTS_DIR / "categorizer_bundle.joblib"
REPORT_PATH = ARTIFACTS_DIR / "categorization_benchmark.json"


@dataclass(frozen=True)
class MLPrediction:
    category_slug: str
    confidence: float
    model_name: str
    top_factors: list[dict[str, float | str]]
    explanation: str


@lru_cache(maxsize=1)
def load_ml_bundle() -> dict | None:
    if not BUNDLE_PATH.exists():
        return None
    return joblib.load(BUNDLE_PATH)


def clear_ml_bundle_cache() -> None:
    load_ml_bundle.cache_clear()


def load_benchmark_report() -> dict | None:
    if not REPORT_PATH.exists():
        return None
    return json.loads(REPORT_PATH.read_text(encoding="utf-8"))


def _format_feature_label(raw_name: str) -> str:
    if raw_name.startswith("word:"):
        return f"keyword '{raw_name[5:]}'"
    if raw_name.startswith("char:"):
        return f"pattern '{raw_name[5:]}'"
    if raw_name.startswith("ctx:"):
        mapping = {
            "log_amount": "transaction amount scale",
            "is_round_100": "round ₹100 amount",
            "is_round_1000": "round ₹1,000 amount",
            "is_credit": "credit inflow direction",
            "day_of_month": "day of month",
            "has_upi": "UPI payment rail",
            "has_neft": "NEFT/IMPS bank transfer",
            "has_pos": "POS/card terminal",
            "has_ach": "ACH/NACH mandate",
        }
        return mapping.get(raw_name[4:], raw_name[4:])
    return raw_name


def predict_category_ml(
    raw_description: str,
    clean_description: str,
    direction: str,
    amount: Decimal | float,
    day_of_month: int = 15,
) -> MLPrediction | None:
    bundle = load_ml_bundle()
    if bundle is None:
        return None

    row_df = pd.DataFrame([{
        "raw_text": raw_description,
        "clean_text": clean_description,
        "amount": float(abs(amount)),
        "direction": direction,
        "day_of_month": day_of_month,
    }])

    feat_pipe = bundle["feature_pipeline"]
    X_sp = feat_pipe.transform(row_df)

    primary_clf = bundle["primary_clf"]
    probs = primary_clf.predict_proba(X_sp)[0]
    pred_idx = int(np.argmax(probs))
    confidence = float(probs[pred_idx])
    category_slug = str(bundle["label_encoder"].inverse_transform([pred_idx])[0])

    # Token & contextual feature attribution via linear class weights
    logreg = bundle["logreg_explainer"]
    feature_names: list[str] = bundle["sparse_feature_names"]
    row_vec = X_sp.toarray()[0] if hasattr(X_sp, "toarray") else np.asarray(X_sp)[0]
    contribs = row_vec * logreg.coef_[pred_idx]

    # Prefer human-readable word & ctx features first, then char n-grams
    nonzero_indices = np.where(contribs > 0.02)[0]
    ranked = sorted(nonzero_indices, key=lambda i: float(contribs[i]), reverse=True)

    selected: list[dict[str, float | str]] = []
    seen_labels: set[str] = set()
    for idx in ranked:
        raw_feat = feature_names[int(idx)]
        # Skip char n-grams if we already have word/context signals unless sparse
        if raw_feat.startswith("char:") and len(selected) >= 2:
            continue
        label = _format_feature_label(raw_feat)
        if label in seen_labels:
            continue
        seen_labels.add(label)
        selected.append({
            "feature": label,
            "contribution": round(float(contribs[int(idx)]), 3),
        })
        if len(selected) >= 4:
            break

    model_name = str(bundle.get("primary_model_name", "MLClassifier"))
    if selected:
        top_names = ", ".join(str(item["feature"]) for item in selected[:2])
        explanation = f"{model_name} predicted '{category_slug}' ({round(confidence * 100)}%) driven by {top_names}"
    else:
        explanation = f"{model_name} predicted '{category_slug}' ({round(confidence * 100)}%)"

    return MLPrediction(
        category_slug=category_slug,
        confidence=round(confidence, 4),
        model_name=model_name,
        top_factors=selected,
        explanation=explanation,
    )
