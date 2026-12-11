import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.preprocessing import StandardScaler

TABULAR_FEATURE_NAMES = [
    "log_amount",
    "is_round_100",
    "is_round_1000",
    "is_credit",
    "day_of_month",
    "has_upi",
    "has_neft",
    "has_pos",
    "has_ach",
]


class TextColumnSelector(BaseEstimator, TransformerMixin):
    """Select cleaned narration text series from a DataFrame."""

    def fit(self, X, y=None):
        return self

    def transform(self, X):
        return X["clean_text"].fillna("").astype(str).tolist()


class TabularFeatureExtractor(BaseEstimator, TransformerMixin):
    """Extract numeric and payment-rail contextual features from transaction records."""

    def fit(self, X, y=None):
        return self

    def transform(self, X) -> np.ndarray:
        amounts = pd.to_numeric(X["amount"], errors="coerce").fillna(0.0).abs().to_numpy(dtype=float)
        log_amt = np.log1p(amounts)
        is_round_100 = ((amounts >= 100.0) & (np.isclose(amounts % 100.0, 0.0))).astype(float)
        is_round_1000 = ((amounts >= 1000.0) & (np.isclose(amounts % 1000.0, 0.0))).astype(float)
        is_credit = (X["direction"].astype(str).str.lower() == "credit").astype(float).to_numpy()
        dom = pd.to_numeric(X["day_of_month"], errors="coerce").fillna(15.0).to_numpy(dtype=float)

        raw = X["raw_text"].fillna("").astype(str).str.lower()
        has_upi = raw.str.contains(r"\bupi\b", regex=True).astype(float).to_numpy()
        has_neft = raw.str.contains(r"\b(?:neft|imps|rtgs)\b", regex=True).astype(float).to_numpy()
        has_pos = raw.str.contains(r"\b(?:pos|card|ecom)\b", regex=True).astype(float).to_numpy()
        has_ach = raw.str.contains(r"\b(?:ach|nach|ecs|mandate)\b", regex=True).astype(float).to_numpy()

        return np.column_stack([
            log_amt,
            is_round_100,
            is_round_1000,
            is_credit,
            dom,
            has_upi,
            has_neft,
            has_pos,
            has_ach,
        ])


def build_sparse_feature_pipeline() -> FeatureUnion:
    """Combined word n-gram, character n-gram, and scaled tabular feature pipeline."""
    return FeatureUnion([
        (
            "word_tfidf",
            Pipeline([
                ("sel", TextColumnSelector()),
                ("tfidf", TfidfVectorizer(ngram_range=(1, 2), min_df=2, max_features=3500, sublinear_tf=True)),
            ]),
        ),
        (
            "char_tfidf",
            Pipeline([
                ("sel", TextColumnSelector()),
                ("tfidf", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=3, max_features=4500, sublinear_tf=True)),
            ]),
        ),
        (
            "tabular",
            Pipeline([
                ("ext", TabularFeatureExtractor()),
                ("scaler", StandardScaler()),
            ]),
        ),
    ])
