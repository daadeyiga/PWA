"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api/client";
import { setAppTimezone } from "@/lib/config";
import type { Settings } from "@/lib/api/types";

// Loads the user's settings once and holds the pages back until the time zone is known,
// so no page ever draws a day in the wrong zone and then jumps.
export function SettingsGate({ children }: { children: React.ReactNode }) {
  const [ready, setReady] = useState(false);

  useEffect(() => {
    api<Settings>("/settings")
      .then((s) => setAppTimezone(s.timezone))
      .catch(() => {}) // keep the default; the pages show their own errors
      .finally(() => setReady(true));
  }, []);

  if (!ready) return <p className="text-sm text-[#5A6280]">Loading...</p>;
  return <>{children}</>;
}
