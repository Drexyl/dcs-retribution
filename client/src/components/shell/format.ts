const MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ");

// Times in the campaign have no time zone, so they must not go through Date, which
// would shift them to the viewer's own.

/** "22 Sep 2014" */
export function campaignDate(iso: string): string {
  const [year, month, day] = iso.slice(0, 10).split("-");
  return `${Number(day)} ${MONTHS[Number(month) - 1]} ${year}`;
}

/** "14:00:00" */
export const campaignTime = (iso: string) => iso.slice(11, 19);

/** "2026-11-16 07:16:21" */
export const timestamp = (iso: string) => iso.slice(0, 19).replace("T", " ");

export function money(millions: number): string {
  const sign = millions < 0 ? "-" : "";
  return `${sign}$${Math.abs(millions).toFixed(1)}M`;
}

export function income(millions: number): string {
  return `${millions < 0 ? "-" : "+"}${Math.abs(millions).toFixed(1)}M`;
}
