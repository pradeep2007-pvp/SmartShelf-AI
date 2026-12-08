export const DEFAULT_EXPIRY_THRESHOLDS = {
  criticalMaxDays: 2,
  highMaxDays: 7,
  mediumMaxDays: 15,
};

/**
 * Formats a Date as a local YYYY-MM-DD string.
 * @param {number} offsetDays - Day offset relative to today.
 * @returns {string}
 */
export function getLocalIsoDate(offsetDays = 0) {
  const date = new Date();
  date.setDate(date.getDate() + offsetDays);
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, '0');
  const day = String(date.getDate()).padStart(2, '0');
  return `${year}-${month}-${day}`;
}

/**
 * Computes whole days remaining until a target ISO date string.
 * @param {string} isoDate - Target date in YYYY-MM-DD format.
 * @returns {number} Days remaining (negative if already expired).
 */
export function getDaysUntilExpiry(isoDate) {
  const today = new Date();
  today.setHours(0, 0, 0, 0);

  const target = new Date(`${isoDate}T00:00:00`);
  const diffMs = target.getTime() - today.getTime();
  return Math.round(diffMs / (1000 * 60 * 60 * 24));
}

/**
 * Validates configurable expiry risk day thresholds.
 * @param {{ criticalMaxDays: number, highMaxDays: number, mediumMaxDays: number }} thresholds
 * @returns {string | null} Error message or null when valid.
 */
export function validateExpiryThresholds(thresholds) {
  const critical = Number(thresholds.criticalMaxDays);
  const high = Number(thresholds.highMaxDays);
  const medium = Number(thresholds.mediumMaxDays);

  if (
    !Number.isInteger(critical) ||
    !Number.isInteger(high) ||
    !Number.isInteger(medium)
  ) {
    return 'All thresholds must be whole numbers of days.';
  }
  if (critical < 0) {
    return 'Critical threshold must be 0 days or greater.';
  }
  if (high <= critical) {
    return 'High risk threshold must be greater than Critical threshold.';
  }
  if (medium <= high) {
    return 'Medium risk threshold must be greater than High threshold.';
  }
  return null;
}

/**
 * Maps remaining days to a 5-tier configurable expiry risk descriptor:
 * Expired (< 0), Critical (0-2), High (3-7), Medium (8-15), Safe (> 15).
 * @param {number} daysLeft
 * @param {{ criticalMaxDays: number, highMaxDays: number, mediumMaxDays: number }} [thresholds]
 */
export function getExpiryRisk(daysLeft, thresholds = DEFAULT_EXPIRY_THRESHOLDS) {
  const { criticalMaxDays, highMaxDays, mediumMaxDays } = thresholds;

  if (daysLeft < 0) {
    return {
      key: 'expired',
      label: 'Expired',
      variant: 'red',
      rangeLabel: 'Past expiry date',
    };
  }
  if (daysLeft <= criticalMaxDays) {
    return {
      key: 'critical',
      label: 'Critical',
      variant: 'critical',
      rangeLabel: `0–${criticalMaxDays} days left`,
    };
  }
  if (daysLeft <= highMaxDays) {
    return {
      key: 'high',
      label: 'High',
      variant: 'orange',
      rangeLabel: `${criticalMaxDays + 1}–${highMaxDays} days left`,
    };
  }
  if (daysLeft <= mediumMaxDays) {
    return {
      key: 'medium',
      label: 'Medium',
      variant: 'yellow',
      rangeLabel: `${highMaxDays + 1}–${mediumMaxDays} days left`,
    };
  }
  return {
    key: 'safe',
    label: 'Safe',
    variant: 'green',
    rangeLabel: `More than ${mediumMaxDays} days`,
  };
}

/**
 * Returns safe compliance guidance for a risk tier.
 * Expired items are NEVER recommended for sale or discount.
 * @param {string} riskKey
 */
export function getExpiryActionGuidance(riskKey) {
  if (riskKey === 'expired') {
    return {
      sellAllowed: false,
      label: 'Do Not Sell — Quarantine & Remove',
      detail: 'Expired batch must be removed from shelf immediately; never sell or discount.',
    };
  }
  if (riskKey === 'critical') {
    return {
      sellAllowed: true,
      label: 'Immediate Clearance / FIFO Front',
      detail: 'Prioritize immediate sale or flash markdown before expiry cutoff.',
    };
  }
  if (riskKey === 'high') {
    return {
      sellAllowed: true,
      label: 'Schedule Promotion / Rotate',
      detail: 'Move batch forward in FIFO order and monitor daily sell-through.',
    };
  }
  if (riskKey === 'medium') {
    return {
      sellAllowed: true,
      label: 'Watchlist Monitoring',
      detail: 'Track inventory velocity ahead of high-risk window.',
    };
  }
  return {
    sellAllowed: true,
    label: 'Standard Shelf Display',
    detail: 'Healthy remaining shelf life.',
  };
}

/**
 * Formats a numeric amount as Indian Rupee (INR) currency using Indian grouping.
 * @param {number} value
 * @param {number} [fractionDigits=2]
 * @returns {string}
 */
export function formatCurrency(value, fractionDigits = 2) {
  const num = Number(value || 0);
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    minimumFractionDigits: fractionDigits,
    maximumFractionDigits: fractionDigits,
  }).format(Number.isFinite(num) ? num : 0);
}
