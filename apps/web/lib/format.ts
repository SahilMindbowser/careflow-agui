export const fmtDate = (s: string) =>
  new Date(s.length === 10 ? s + "T00:00:00" : s).toLocaleDateString(undefined, {
    year: "numeric", month: "short", day: "numeric",
  });
export const fmtDateTime = (s: string) =>
  new Date(s).toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
export function age(dob: string): string {
  const d = new Date(dob + "T00:00:00");
  const now = new Date();
  let years = now.getFullYear() - d.getFullYear();
  if (now < new Date(now.getFullYear(), d.getMonth(), d.getDate())) years--;
  if (years < 2) {
    const months = years * 12 + now.getMonth() - d.getMonth() - (now.getDate() < d.getDate() ? 1 : 0);
    return `${Math.max(months, 0)} mo`;
  }
  return `${years} y`;
}
export function since(s: string): string {
  const mins = Math.max(0, Math.round((Date.now() - new Date(s).getTime()) / 60000));
  if (mins < 60) return `${mins} min`;
  const h = Math.floor(mins / 60);
  return h < 48 ? `${h} h ${mins % 60} min` : `${Math.floor(h / 24)} d`;
}
export const fullName = (p: { first_name: string; last_name: string }) => `${p.first_name} ${p.last_name}`;
export const toIso = (local: string) => new Date(local).toISOString();
