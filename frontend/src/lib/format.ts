export function formatCurrency(amount: string | number, currency = 'INR'): string {
  const numeric = typeof amount === 'string' ? Number.parseFloat(amount) : amount
  if (Number.isNaN(numeric)) return '—'

  const locale = currency === 'INR' ? 'en-IN' : 'en-US'
  return new Intl.NumberFormat(locale, {
    style: 'currency',
    currency,
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(numeric)
}

export function formatCompactCurrency(amount: string | number, currency = 'INR'): string {
  const numeric = typeof amount === 'string' ? Number.parseFloat(amount) : amount
  if (Number.isNaN(numeric)) return '—'
  const symbol = currency === 'INR' ? '₹' : currency === 'USD' ? '$' : currency === 'EUR' ? '€' : '£'
  const abs = Math.abs(numeric)
  const sign = numeric < 0 ? '-' : ''

  if (currency === 'INR') {
    if (abs >= 100_000) return `${sign}${symbol}${(abs / 100_000).toFixed(1)}L`
    if (abs >= 1_000) return `${sign}${symbol}${(abs / 1_000).toFixed(0)}k`
    return `${sign}${symbol}${abs.toFixed(0)}`
  }
  if (abs >= 1_000_000) return `${sign}${symbol}${(abs / 1_000_000).toFixed(1)}M`
  if (abs >= 1_000) return `${sign}${symbol}${(abs / 1_000).toFixed(0)}k`
  return `${sign}${symbol}${abs.toFixed(0)}`
}

export function formatAccountType(accountType: string): string {
  const labels: Record<string, string> = {
    savings: 'Savings',
    checking: 'Checking / Current',
    credit_card: 'Credit Card',
    wallet: 'Wallet / UPI',
  }
  return labels[accountType] ?? accountType
}
