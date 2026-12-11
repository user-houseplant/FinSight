import os

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import json
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import shap
from sklearn.calibration import CalibratedClassifierCV
from sklearn.decomposition import TruncatedSVD
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import LabelEncoder
from sklearn.svm import LinearSVC
from xgboost import XGBClassifier

from app.ml.dataset_builder import build_benchmark_dataframe
from app.ml.features import TABULAR_FEATURE_NAMES, TabularFeatureExtractor, build_sparse_feature_pipeline
from app.services.categorizer import classify_transaction
from app.services.merchant_normalizer import normalize_merchant

ARTIFACTS_DIR = Path(__file__).resolve().parent / "artifacts"
BUNDLE_PATH = ARTIFACTS_DIR / "categorizer_bundle.joblib"
REPORT_PATH = ARTIFACTS_DIR / "categorization_benchmark.json"


def _evaluate_rule_baseline(df: pd.DataFrame) -> dict:
    start = time.perf_counter()
    preds = []
    for row in df.itertuples(index=False):
        norm = normalize_merchant(row.raw_text)
        res = classify_transaction(
            raw_description=row.raw_text,
            clean_description=norm.clean_description,
            direction=row.direction,
            amount=row.amount,  # type: ignore[arg-type]
            normalized_merchant=norm,
            use_ml=False,
        )
        preds.append(res.category_slug)
    elapsed = time.perf_counter() - start
    y_true = df["category_slug"].tolist()
    return {
        "model_name": "RuleKeywordBaseline",
        "accuracy": round(float(accuracy_score(y_true, preds)), 4),
        "macro_f1": round(float(f1_score(y_true, preds, average="macro", zero_division=0)), 4),
        "weighted_f1": round(float(f1_score(y_true, preds, average="weighted", zero_division=0)), 4),
        "eval_time_sec": round(elapsed, 3),
    }


def _make_dense_xgb_features(X_train_sparse, X_test_sparse, n_svd: int = 36):
    # Split off the last len(TABULAR_FEATURE_NAMES) scaled tabular columns so SHAP
    # names both text SVD components and interpretable tabular features cleanly.
    n_tab = len(TABULAR_FEATURE_NAMES)
    X_tr_text = X_train_sparse[:, :-n_tab]
    X_tr_tab = X_train_sparse[:, -n_tab:].toarray() if hasattr(X_train_sparse, "toarray") else np.asarray(X_train_sparse[:, -n_tab:])

    X_te_text = X_test_sparse[:, :-n_tab]
    X_te_tab = X_test_sparse[:, -n_tab:].toarray() if hasattr(X_test_sparse, "toarray") else np.asarray(X_test_sparse[:, -n_tab:])

    svd = TruncatedSVD(n_components=n_svd, random_state=42)
    X_tr_svd = svd.fit_transform(X_tr_text)
    X_te_svd = svd.transform(X_te_text)

    X_tr_dense = np.hstack([X_tr_svd, X_tr_tab])
    X_te_dense = np.hstack([X_te_svd, X_te_tab])
    return X_tr_dense, X_te_dense, svd


def train_and_benchmark() -> dict:
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    df = build_benchmark_dataframe(samples_per_template=24, seed=2026)

    label_encoder = LabelEncoder()
    y = label_encoder.fit_transform(df["category_slug"])
    groups = df["merchant_group"].to_numpy()

    cv = StratifiedGroupKFold(n_splits=5)

    results: list[dict] = []
    results.append(_evaluate_rule_baseline(df))
    print("Evaluated RuleKeywordBaseline", flush=True)

    model_specs = [
        ("LogisticRegression", "sparse"),
        ("CalibratedLinearSVC", "sparse"),
        ("RandomForest", "dense"),
        ("XGBoost", "dense"),
    ]

    for model_name, repr_kind in model_specs:
        oof_preds = np.zeros(len(df), dtype=int)
        t0 = time.perf_counter()

        for train_idx, val_idx in cv.split(df, y, groups):
            df_tr, df_va = df.iloc[train_idx], df.iloc[val_idx]
            y_tr = y[train_idx]

            feat_pipe = build_sparse_feature_pipeline()
            X_tr_sp = feat_pipe.fit_transform(df_tr)
            X_va_sp = feat_pipe.transform(df_va)

            if model_name == "LogisticRegression":
                clf = LogisticRegression(max_iter=1000, C=2.5, class_weight="balanced")
                clf.fit(X_tr_sp, y_tr)
                oof_preds[val_idx] = clf.predict(X_va_sp)
            elif model_name == "CalibratedLinearSVC":
                base = LinearSVC(C=1.0, class_weight="balanced", random_state=42)
                clf = CalibratedClassifierCV(base, cv=3, method="sigmoid")
                clf.fit(X_tr_sp, y_tr)
                oof_preds[val_idx] = clf.predict(X_va_sp)
            elif repr_kind == "dense":
                X_tr_dn, X_va_dn, _ = _make_dense_xgb_features(X_tr_sp, X_va_sp)
                if model_name == "RandomForest":
                    clf = RandomForestClassifier(
                        n_estimators=100,
                        max_depth=16,
                        class_weight="balanced_subsample",
                        random_state=42,
                        n_jobs=1,
                    )
                    clf.fit(X_tr_dn, y_tr)
                    oof_preds[val_idx] = clf.predict(X_va_dn)
                else:
                    clf = XGBClassifier(
                        n_estimators=75,
                        max_depth=4,
                        learning_rate=0.12,
                        subsample=0.85,
                        colsample_bytree=0.85,
                        eval_metric="mlogloss",
                        random_state=42,
                        n_jobs=1,
                    )
                    clf.fit(X_tr_dn, y_tr)
                    oof_preds[val_idx] = clf.predict(X_va_dn)

        elapsed = time.perf_counter() - t0
        print(f"Evaluated {model_name} in {elapsed:.2f}s", flush=True)
        results.append({
            "model_name": model_name,
            "accuracy": round(float(accuracy_score(y, oof_preds)), 4),
            "macro_f1": round(float(f1_score(y, oof_preds, average="macro", zero_division=0)), 4),
            "weighted_f1": round(float(f1_score(y, oof_preds, average="weighted", zero_division=0)), 4),
            "eval_time_sec": round(elapsed, 3),
        })

    # Select winning ML model (exclude deterministic rule baseline so ML covers unseen merchants)
    ml_candidates = [r for r in results if r["model_name"] != "RuleKeywordBaseline"]
    winner = max(ml_candidates, key=lambda r: r["macro_f1"])

    # Fit final production sparse linear model (Calibrated Linear or LogisticRegression) +
    # final XGBoost + SHAP explainer on full dataset for hybrid inference & tabular SHAP attribution.
    full_feat_pipe = build_sparse_feature_pipeline()
    X_full_sp = full_feat_pipe.fit_transform(df)

    # Fit LogisticRegression for fast, calibrated token-level linear attribution
    logreg_final = LogisticRegression(max_iter=1000, C=2.5, class_weight="balanced")
    logreg_final.fit(X_full_sp, y)

    if winner["model_name"] == "CalibratedLinearSVC":
        primary_clf = CalibratedClassifierCV(
            LinearSVC(C=1.0, class_weight="balanced", random_state=42),
            cv=3,
            method="sigmoid",
        )
        primary_clf.fit(X_full_sp, y)
        primary_kind = "sparse"
    else:
        primary_clf = logreg_final
        primary_kind = "sparse"

    # Also train XGBoost + SHAP TreeExplainer for tabular/SVD feature attribution
    n_tab = len(TABULAR_FEATURE_NAMES)
    X_text_full = X_full_sp[:, :-n_tab]
    X_tab_full = X_full_sp[:, -n_tab:].toarray() if hasattr(X_full_sp, "toarray") else np.asarray(X_full_sp[:, -n_tab:])
    svd_final = TruncatedSVD(n_components=36, random_state=42)
    X_svd_full = svd_final.fit_transform(X_text_full)
    X_dense_full = np.hstack([X_svd_full, X_tab_full])

    xgb_final = XGBClassifier(
        n_estimators=75,
        max_depth=4,
        learning_rate=0.12,
        subsample=0.85,
        colsample_bytree=0.85,
        eval_metric="mlogloss",
        random_state=42,
        n_jobs=1,
    )
    xgb_final.fit(X_dense_full, y)

    explainer = shap.TreeExplainer(xgb_final)
    shap_sample = X_dense_full[: min(60, len(X_dense_full))]
    shap_vals = explainer.shap_values(shap_sample)
    # Handle both list-of-arrays and 3D ndarray across SHAP versions
    if isinstance(shap_vals, list):
        mean_abs_shap = np.mean([np.abs(sv).mean(axis=0) for sv in shap_vals], axis=0)
    else:
        arr = np.asarray(shap_vals)
        mean_abs_shap = np.abs(arr).mean(axis=(0, 2)) if arr.ndim == 3 else np.abs(arr).mean(axis=0)

    tabular_shap_importance = {
        name: round(float(val), 4)
        for name, val in zip(TABULAR_FEATURE_NAMES, mean_abs_shap[-n_tab:], strict=True)
    }

    # Build sparse feature names for linear token attributions
    word_vec = full_feat_pipe.named_transformers["word_tfidf"].named_steps["tfidf"]
    char_vec = full_feat_pipe.named_transformers["char_tfidf"].named_steps["tfidf"]
    sparse_feature_names = (
        [f"word:{t}" for t in word_vec.get_feature_names_out()]
        + [f"char:{t}" for t in char_vec.get_feature_names_out()]
        + [f"ctx:{t}" for t in TABULAR_FEATURE_NAMES]
    )

    bundle = {
        "feature_pipeline": full_feat_pipe,
        "primary_clf": primary_clf,
        "primary_model_name": winner["model_name"] if primary_kind == "sparse" else "LogisticRegression",
        "logreg_explainer": logreg_final,
        "svd": svd_final,
        "xgb_clf": xgb_final,
        "label_encoder": label_encoder,
        "sparse_feature_names": sparse_feature_names,
    }
    joblib.dump(bundle, BUNDLE_PATH, compress=3)

    report = {
        "validation_strategy": "StratifiedGroupKFold (5 folds grouped by merchant_group — evaluates unseen merchants)",
        "dataset_rows": int(len(df)),
        "distinct_merchants": int(df["merchant_group"].nunique()),
        "categories_count": int(df["category_slug"].nunique()),
        "winning_model": winner["model_name"],
        "models": sorted(results, key=lambda r: r["macro_f1"], reverse=True),
        "tabular_shap_mean_abs": dict(sorted(tabular_shap_importance.items(), key=lambda kv: kv[1], reverse=True)),
    }
    REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    summary = train_and_benchmark()
    print(json.dumps(summary, indent=2))
