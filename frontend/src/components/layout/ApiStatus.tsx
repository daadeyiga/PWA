"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api/client";

type Me = { id: string; email: string | null };

// Temporary check that the frontend, API and login token all work together.
export function ApiStatus() {
  const [state, setState] = useState<
    { kind: "loading" } | { kind: "ok"; me: Me } | { kind: "error"; message: string }
  >({ kind: "loading" });

  useEffect(() => {
    api<Me>("/me")
      .then((me) => setState({ kind: "ok", me }))
      .catch((e: Error) => setState({ kind: "error", message: e.message }));
  }, []);

  const box = "mt-6 rounded-xl border px-4 py-3 text-sm";
  if (state.kind === "loading")
    return <div className={`${box} border-[#E6E9F2] bg-white`}>Checking the API...</div>;
  if (state.kind === "error")
    return (
      <div role="alert" className={`${box} border-red-200 bg-red-50 text-red-800`}>
        API check failed: {state.message}
      </div>
    );
  return (
    <div className={`${box} border-green-200 bg-green-50 text-green-900`}>
      API connected. Signed in as {state.me.email}.
    </div>
  );
}
