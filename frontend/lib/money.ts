/**
 * Money helpers.
 * All REST APIs speak integer paise (`*_paise`). Rupees (`₹`) are strictly UI-layer.
 */

const inrFormatter = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  maximumFractionDigits: 0,
});

const inrExactFormatter = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

export function formatPaise(paise: number | null | undefined): string {
  if (paise === null || paise === undefined || Number.isNaN(paise)) return "₹0";
  const rupees = paise / 100;
  return paise % 100 === 0
    ? inrFormatter.format(rupees)
    : inrExactFormatter.format(rupees);
}

export function formatRupees(rupees: number | null | undefined): string {
  if (rupees === null || rupees === undefined || Number.isNaN(rupees)) return "₹0";
  const isWhole = Math.abs(rupees - Math.round(rupees)) < 0.005;
  return isWhole ? inrFormatter.format(Math.round(rupees)) : inrExactFormatter.format(rupees);
}

export function paiseToRupeesInt(paise: number): number {
  return Math.round(paise / 100);
}

export function rupeesToPaise(rupees: number): number {
  return Math.round(rupees * 100);
}

export const HIGH_VALUE_THRESHOLD_PAISE = 200_000;
