# FinSight – Personal Finance Intelligence Platform

FinSight is an end-to-end personal finance intelligence platform built with **React + TypeScript + Tailwind CSS + Recharts**, **FastAPI + SQLAlchemy 2.0 + Alembic**, **PostgreSQL 16** (with SQLite support for local dev/testing), and evaluated **Scikit-learn + XGBoost + Statsmodels + SHAP** pipelines.

## Architecture & Implemented Modules (Phases 1–7)

1. **Foundation & Privacy Isolation (`backend/app/api/v1/auth.py`, `workspace.py`, `accounts.py`)**
   - Argon2id password hashing, JWT access tokens + `HttpOnly` refresh cookies, and security response headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`).
   - Strict `user_id` tenant isolation and `demo` vs. `real` workspace separation, plus 1-click permanent deletion of uploaded financial data (`DELETE /api/v1/workspace/purge-real-data`).
2. **CSV Ingestion, Deduplication & Merchant Normalization (`csv_parser.py`, `merchant_normalizer.py`)**
   - Two-step preview & commit import supporting Indian & international bank formats, formula-injection sanitization on CSV export, and SHA-256 `dedup_hash` deduplication preserving legitimate same-day purchases.
   - Payment rail scrubbing (`UPI/`, `NEFT`, `IMPS`, `POS`), canonical brand mapping, and `rapidfuzz` similarity clustering, plus a 12-month Demo Dataset seeder (`POST /api/v1/workspace/seed-demo`).
3. **Deterministic Financial Engine & Interactive Analytics (`analytics_engine.py`, `OverviewPage.tsx`, `AnalyticsPage.tsx`)**
   - Exact `Decimal` accounting excluding `internal_transfer` rows and netting `refund` credits.
   - MoM deltas, Essential vs. Discretionary splits, Fixed vs. Variable splits, Merchant Pareto rankings, and Day-of-Week spending patterns.
4. **ML Transaction Categorization & Explainability (`backend/app/ml/train_categorizer.py`, `ml_categorizer.py`)**
   - Evaluated via **5-fold `StratifiedGroupKFold` grouped by `merchant_group`** on 1,944 labeled narrations (81 distinct merchant families):
     - `CalibratedLinearSVC`: **71.33% Macro-F1** (73.35% Accuracy) — *selected ML model*
     - `LogisticRegression`: **66.84% Macro-F1** (70.01% Accuracy)
     - `RandomForest`: **61.37% Macro-F1** (61.78% Accuracy)
     - `XGBoost`: **55.15% Macro-F1** (55.35% Accuracy)
   - SHAP `TreeExplainer` contextual feature attribution + per-transaction `"Why"` factor explanations + user-learned `UserMerchantRule` overrides.
5. **Recurring Expense Intelligence (`recurring_detector.py`, `RecurringPage.tsx`)**
   - Interval/amount clustering across weekly, biweekly, monthly, quarterly, and annual cycles with disjoint-date price-hike detection (e.g., `+30.1%` subscription increase) and 30/60/90-day upcoming schedule.
6. **Cash Flow Forecasting Arena (`forecasting_engine.py`, `forecast_benchmark.py`, `ForecastingPage.tsx`)**
   - 4-fold rolling walk-forward evaluation across 5 models (`HybridRecurringXGBoost` achieved **₹517.81 Daily MAE** and **₹3,286.61 30D Balance Error** vs. **₹25,434.89** for Moving Average and **₹28,648.60** for Holt-Winters ETS).
   - Generates 30/60/90/180-day projections with 80% confidence bands, deficit risk alerts, and `<45`-day cold-start fallback.
7. **Financial Planning, What-If Simulator & Explainable Insights (`planning_engine.py`, `insights_engine.py`, `PlanningPage.tsx`)**
   - Savings goal feasibility & ETA calculations, interactive What-If simulator (discretionary cuts, `+10%` cost shocks, `₹50,000` purchase affordability, subscription cancellation), and audit-backed Insights with calculation evidence payloads.

## Local Development

### 1. Backend
```bash
cd backend
./.venv/bin/alembic upgrade head
./.venv/bin/uvicorn app.main:app --reload --port 8000
```

Run the full 21-test suite:
```bash
cd backend
./.venv/bin/pytest -v
```

### 2. Frontend
```bash
cd frontend
npm run dev
```

## Deployment (Vercel + Render)
- **Backend + PostgreSQL 16**: Deploy using [render.yaml](render.yaml) (set `CORS_ORIGINS` to your Vercel URL).
- **Frontend**: Deploy `frontend/` to Vercel with `VITE_API_BASE_URL=https://<your-render-service>.onrender.com/api/v1`; SPA routing is configured in [frontend/vercel.json](frontend/vercel.json).
