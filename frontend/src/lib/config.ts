// The user's time zone from Settings. The app layout loads it before any page renders,
// so pages can import it like a constant. Until then it is the default stored for new accounts.
export let APP_TIMEZONE = "Europe/Amsterdam";

export function setAppTimezone(zone: string) {
  APP_TIMEZONE = zone;
}
