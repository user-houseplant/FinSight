import { useEffect, useId, useState, type FormEvent } from 'react'
import { Activity, Eye, EyeOff, Lock, ShieldCheck, TrendingUp } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { ApiError } from '../lib/api'

export function AuthPage() {
  const { login, register } = useAuth()
  const [mode, setMode] = useState<'login' | 'register'>('login')

  const nameId = useId()
  const emailId = useId()
  const passwordId = useId()
  const passwordHintId = useId()
  const currencyId = useId()

  const [fullName, setFullName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [currency, setCurrency] = useState('INR')
  const [showPassword, setShowPassword] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    document.title = mode === 'login' ? 'Sign In | FinSight' : 'Create Account | FinSight'
  }, [mode])

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const form = e.currentTarget
    if (!form.checkValidity()) {
      const firstInvalid = form.querySelector<HTMLElement>(':invalid')
      firstInvalid?.focus()
      return
    }

    setSubmitting(true)
    setError(null)
    try {
      if (mode === 'login') {
        await login(email, password)
      } else {
        await register({
          email,
          password,
          full_name: fullName,
          preferred_currency: currency,
        })
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Authentication failed')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="grid min-h-screen bg-slate-950 text-slate-100 lg:grid-cols-2">
      {/* Left Brand Panel */}
      <div className="hidden flex-col justify-between border-r border-slate-800/80 bg-gradient-to-br from-slate-900 via-slate-950 to-emerald-950/30 p-12 lg:flex">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-emerald-500/15 text-emerald-400 ring-1 ring-emerald-500/30">
            <Activity className="h-5 w-5" aria-hidden="true" />
          </div>
          <span className="text-xl font-semibold tracking-tight text-slate-50">FinSight</span>
        </div>

        <div className="max-w-md space-y-6">
          <h2 className="text-3xl leading-tight font-semibold tracking-tight text-slate-50">
            Personal financial intelligence built on real math and explainable ML.
          </h2>
          <p className="text-sm leading-relaxed text-slate-400">
            Understand spending shifts, detect recurring commitments, forecast 30–180 day cash flow, and simulate financial goals—without handing banking credentials or statements to third parties.
          </p>

          <ul className="space-y-3 text-sm text-slate-300">
            <li className="flex items-center gap-3">
              <TrendingUp className="h-4 w-4 text-emerald-400" aria-hidden="true" />
              <span>Hybrid recurring + ML cash flow forecasting with accuracy benchmarks</span>
            </li>
            <li className="flex items-center gap-3">
              <Lock className="h-4 w-4 text-emerald-400" aria-hidden="true" />
              <span>Strict per-user isolation and Demo vs. Live workspace separation</span>
            </li>
            <li className="flex items-center gap-3">
              <ShieldCheck className="h-4 w-4 text-emerald-400" aria-hidden="true" />
              <span>Every insight backed by auditable calculations and transaction evidence</span>
            </li>
          </ul>
        </div>

        <p className="text-xs text-slate-500">FinSight Platform · Phase 1 Foundation</p>
      </div>

      {/* Right Auth Form Panel */}
      <main className="flex items-center justify-center px-4 py-10 sm:px-8">
        <div className="w-full max-w-md rounded-2xl border border-slate-800 bg-slate-900/70 p-7 shadow-2xl">
          <div className="mb-6">
            <h1 className="text-2xl font-semibold tracking-tight text-slate-50">
              {mode === 'login' ? 'Sign in to FinSight' : 'Create your FinSight workspace'}
            </h1>
            <p className="mt-1.5 text-sm text-slate-400">
              {mode === 'login'
                ? 'Access your isolated financial intelligence workspace.'
                : 'Start with a clean private ledger or explore synthetic demo data.'}
            </p>
          </div>

          <form onSubmit={handleSubmit} noValidate className="space-y-4">
            {error ? (
              <div
                role="alert"
                className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-3.5 py-2.5 text-sm text-rose-200"
              >
                {error}
              </div>
            ) : null}

            {mode === 'register' ? (
              <div>
                <label htmlFor={nameId} className="mb-1.5 block text-sm font-medium text-slate-200">
                  Full Name <span aria-hidden="true" className="text-rose-400">*</span>
                </label>
                <input
                  id={nameId}
                  name="full_name"
                  type="text"
                  required
                  minLength={2}
                  maxLength={120}
                  autoComplete="name"
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="Aarav Mehta"
                  className="fs-input w-full rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2.5 text-slate-100 placeholder:text-slate-500"
                />
                <p className="fs-error-msg mt-1 text-xs text-rose-300">
                  Enter your name (at least 2 characters).
                </p>
              </div>
            ) : null}

            <div>
              <label htmlFor={emailId} className="mb-1.5 block text-sm font-medium text-slate-200">
                Email Address <span aria-hidden="true" className="text-rose-400">*</span>
              </label>
              <input
                id={emailId}
                name="email"
                type="email"
                required
                autoComplete="email"
                autoCorrect="off"
                autoCapitalize="none"
                spellCheck={false}
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@example.com"
                className="fs-input w-full rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2.5 text-slate-100 placeholder:text-slate-500"
              />
              <p className="fs-error-msg mt-1 text-xs text-rose-300">
                Enter an email address in the format you@example.com.
              </p>
            </div>

            <div>
              <label htmlFor={passwordId} className="mb-1.5 block text-sm font-medium text-slate-200">
                Password <span aria-hidden="true" className="text-rose-400">*</span>
              </label>
              <span id={passwordHintId} className="mb-1.5 block text-xs text-slate-400">
                Minimum 8 characters.
              </span>
              <div className="relative">
                <input
                  id={passwordId}
                  name="password"
                  type={showPassword ? 'text' : 'password'}
                  required
                  minLength={8}
                  autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
                  aria-describedby={passwordHintId}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="fs-input w-full rounded-xl border border-slate-700 bg-slate-950 py-2.5 pr-11 pl-3.5 text-slate-100"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((prev) => !prev)}
                  aria-pressed={showPassword}
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                  className="absolute top-1/2 right-2 -translate-y-1/2 rounded-lg p-2 text-slate-400 transition hover:text-slate-200"
                >
                  {showPassword ? (
                    <EyeOff className="h-4 w-4" aria-hidden="true" />
                  ) : (
                    <Eye className="h-4 w-4" aria-hidden="true" />
                  )}
                </button>
              </div>
              <p className="fs-error-msg mt-1 text-xs text-rose-300">
                Password must be at least 8 characters.
              </p>
            </div>

            {mode === 'register' ? (
              <div>
                <label htmlFor={currencyId} className="mb-1.5 block text-sm font-medium text-slate-200">
                  Primary Currency
                </label>
                <select
                  id={currencyId}
                  name="preferred_currency"
                  value={currency}
                  onChange={(e) => setCurrency(e.target.value)}
                  className="fs-input w-full rounded-xl border border-slate-700 bg-slate-950 px-3.5 py-2.5 text-slate-100"
                >
                  <option value="INR">INR (₹)</option>
                  <option value="USD">USD ($)</option>
                  <option value="EUR">EUR (€)</option>
                  <option value="GBP">GBP (£)</option>
                </select>
              </div>
            ) : null}

            <button
              type="submit"
              disabled={submitting}
              className="w-full rounded-xl bg-emerald-500 px-4 py-3 text-sm font-semibold text-slate-950 transition hover:bg-emerald-400 disabled:opacity-60"
            >
              {submitting
                ? 'Please wait...'
                : mode === 'login'
                  ? 'Sign In'
                  : 'Create Workspace'}
            </button>
          </form>

          <div className="mt-6 border-t border-slate-800 pt-4 text-center text-sm text-slate-400">
            {mode === 'login' ? (
              <>
                New to FinSight?{' '}
                <button
                  type="button"
                  onClick={() => {
                    setMode('register')
                    setError(null)
                  }}
                  className="font-semibold text-emerald-400 hover:text-emerald-300"
                >
                  Create an account
                </button>
              </>
            ) : (
              <>
                Already have an account?{' '}
                <button
                  type="button"
                  onClick={() => {
                    setMode('login')
                    setError(null)
                  }}
                  className="font-semibold text-emerald-400 hover:text-emerald-300"
                >
                  Sign in
                </button>
              </>
            )}
          </div>
        </div>
      </main>
    </div>
  )
}
