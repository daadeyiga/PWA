import { APP_TIMEZONE } from "@/lib/config";

// "2026-12-24" -> "24 Dec 2026". Parsed by hand so the date never shifts with the time zone.
export function formatDate(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d)).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });
}

// Timestamps are stored in UTC; show them in the user's time zone, 24-hour clock.
export function formatDateTime(iso: string, timeZone = APP_TIMEZONE): string {
  return new Date(iso).toLocaleString("en-GB", {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
    timeZone,
  });
}

export function formatMinutes(min: number): string {
  const h = Math.floor(min / 60);
  const m = min % 60;
  if (h === 0) return `${m} min`;
  return m === 0 ? `${h} h` : `${h} h ${m} min`;
}

// 3725 -> "01:02:05"
export function formatClock(totalSeconds: number): string {
  const s = Math.max(0, Math.floor(totalSeconds));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${pad(h)}:${pad(m)}:${pad(s % 60)}`;
}

// 3725 -> "1 h 2 min", 40 -> "<1 min"
export function formatSeconds(totalSeconds: number): string {
  const min = Math.floor(totalSeconds / 60);
  return min < 1 ? "<1 min" : formatMinutes(min);
}

export function formatTime(iso: string, timeZone = APP_TIMEZONE): string {
  return new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", hour12: false, timeZone });
}

// 14.67 hours -> "14 h 40 min"
export function formatHours(hours: number): string {
  return formatMinutes(Math.round(hours * 60));
}

// "2026-12-25" -> narrow weekday letter, e.g. "F"
export function weekdayLetter(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d)).toLocaleDateString("en-GB", { weekday: "narrow", timeZone: "UTC" });
}

export function formatLongDate(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d)).toLocaleDateString("en-GB", {
    weekday: "short",
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  }).replace(",", "");
}
