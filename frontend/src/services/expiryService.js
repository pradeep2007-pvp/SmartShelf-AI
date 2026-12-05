import { getDaysUntilExpiry, getExpiryStatus } from '../utils/dateUtils.js';

/**
 * Generates a local YYYY-MM-DD date string offset by a number of days from today.
 * @param {number} offsetDays
 * @returns {string}
 */
function offsetDate(offsetDays) {
  const date = new Date();
  date.setDate(date.getDate() + offsetDays);
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, '0');
  const day = String(date.getDate()).padStart(2, '0');
  return `${year}-${month}-${day}`;
}

const SAMPLE_PRODUCTS = [
  {
    id: 'SKU-101',
    name: 'Organic Whole Milk (1L)',
    category: 'Dairy',
    aisle: 'Aisle 2 · Cold Chain',
    quantity: 24,
    expiryDate: offsetDate(2),
  },
  {
    id: 'SKU-102',
    name: 'Greek Yogurt Cups (500g)',
    category: 'Dairy',
    aisle: 'Aisle 2 · Cold Chain',
    quantity: 14,
    expiryDate: offsetDate(0),
  },
  {
    id: 'SKU-103',
    name: 'Artisan Sourdough Loaf',
    category: 'Bakery',
    aisle: 'Aisle 1 · Fresh',
    quantity: 18,
    expiryDate: offsetDate(1),
  },
  {
    id: 'SKU-104',
    name: 'Cold-Pressed Orange Juice',
    category: 'Beverages',
    aisle: 'Aisle 4 · Chilled',
    quantity: 32,
    expiryDate: offsetDate(9),
  },
  {
    id: 'SKU-105',
    name: 'Baby Spinach Pack (250g)',
    category: 'Produce',
    aisle: 'Aisle 1 · Greens',
    quantity: 11,
    expiryDate: offsetDate(3),
  },
];

const SAMPLE_AGENT_RECOMMENDATIONS = [
  {
    id: 'ACT-01',
    sku: 'SKU-102',
    productName: 'Greek Yogurt Cups (500g)',
    severity: 'danger',
    action: 'Quarantine & remove batch from chilled display immediately.',
    reasoning: 'Shelf-life threshold reached today; zero-sale compliance window active.',
  },
  {
    id: 'ACT-02',
    sku: 'SKU-103',
    productName: 'Artisan Sourdough Loaf',
    severity: 'warning',
    action: 'Trigger 35% evening markdown & push digital shelf label update.',
    reasoning: '1 day remaining with 18 units on hand; predicted waste reduction of 82%.',
  },
  {
    id: 'ACT-03',
    sku: 'SKU-101',
    productName: 'Organic Whole Milk (1L)',
    severity: 'warning',
    action: 'Move front-facing crates to promotional endcap and notify shift lead.',
    reasoning: '2 days remaining across 24 units; FIFO rotation needed before next delivery.',
  },
];

/**
 * Returns enriched inventory items with computed remaining days and status.
 */
export function getMonitoredProducts() {
  return SAMPLE_PRODUCTS.map((item) => {
    const daysLeft = getDaysUntilExpiry(item.expiryDate);
    const status = getExpiryStatus(daysLeft);
    return { ...item, daysLeft, status };
  });
}

/**
 * Returns active agentic expiry alerts and recommendations.
 */
export function getAgentAlerts() {
  return SAMPLE_AGENT_RECOMMENDATIONS;
}
