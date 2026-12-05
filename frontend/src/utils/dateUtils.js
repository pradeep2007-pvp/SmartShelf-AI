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
 * Maps remaining days to a standardized shelf status descriptor.
 * @param {number} daysLeft
 * @returns {{ label: string, variant: 'danger' | 'warning' | 'success' }}
 */
export function getExpiryStatus(daysLeft) {
  if (daysLeft <= 0) {
    return { label: 'Expired', variant: 'danger' };
  }
  if (daysLeft <= 3) {
    return { label: 'Expiring Soon', variant: 'warning' };
  }
  return { label: 'Healthy', variant: 'success' };
}
