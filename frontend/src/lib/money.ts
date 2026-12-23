/** Money is whole paise everywhere. Rupees exist only as text the user types or reads. */

const rupees = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR" });
const wholeRupees = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  maximumFractionDigits: 0,
});

export function formatPaise(paise: number): string {
  return (paise % 100 === 0 ? wholeRupees : rupees).format(paise / 100);
}

/**
 * Turn "1,250.5" into 125050. Works on the digits rather than multiplying by 100,
 * because 1.1 * 100 is 110.00000000000001. Returns null if the text is not an amount.
 */
export function parseHundredths(text: string): number | null {
  const match = /^(\d{1,8})(?:\.(\d{1,2}))?$/.exec(text.replaceAll(",", "").trim());
  if (!match) return null;
  return Number(match[1]) * 100 + Number((match[2] ?? "").padEnd(2, "0"));
}
