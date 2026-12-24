"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { createClient } from "@/lib/supabase/client";

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setLoading(true);
    setError(null);
    const supabase = createClient();
    const { error } = await supabase.auth.signInWithPassword({ email, password });
    if (error) {
      setError("Email or password is not correct. Try again.");
      setLoading(false);
      return;
    }
    router.replace("/");
    router.refresh();
  }

  return (
    <div className="flex min-h-screen">
      <div className="hidden flex-1 flex-col justify-between bg-[#171B4A] p-14 text-white lg:flex">
        <div className="flex items-center gap-2.5 text-lg font-bold">
          <span aria-hidden className="inline-block h-8 w-8 rounded-lg bg-[#2F5BFF]" />
          MyProductivity
        </div>
        <div>
          <h1 className="max-w-md text-4xl font-bold leading-tight">
            Plan the day. Track the work. See what happened.
          </h1>
          <p className="mt-4 max-w-md text-base leading-relaxed text-[#C9D0F5]">
            Tasks, a live timer, habits and goals in one place, with a score that tells you how
            the day really went.
          </p>
        </div>
        <p className="text-sm text-[#C9D0F5]">Private. One account, your data only.</p>
      </div>

      <div className="flex flex-1 items-center justify-center bg-[#F4F6FB] p-8">
        <form onSubmit={onSubmit} className="w-full max-w-sm">
          <h2 className="text-2xl font-bold text-[#151A3A]">Sign in</h2>
          <p className="mt-1.5 text-[#5A6280]">Welcome back.</p>

          {error && (
            <div role="alert" className="mt-5 rounded-lg bg-red-50 px-3 py-2.5 text-sm text-red-800">
              {error}
            </div>
          )}

          <label className="mt-5 block">
            <span className="text-sm font-semibold text-[#151A3A]">Email</span>
            <input
              type="email"
              required
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="mt-1.5 h-11 w-full rounded-[10px] border border-[#D9DEEC] bg-white px-3 text-sm text-[#151A3A]"
            />
          </label>
          <label className="mt-4 block">
            <span className="text-sm font-semibold text-[#151A3A]">Password</span>
            <input
              type="password"
              required
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="mt-1.5 h-11 w-full rounded-[10px] border border-[#D9DEEC] bg-white px-3 text-sm text-[#151A3A]"
            />
          </label>

          <button
            type="submit"
            disabled={loading}
            className="mt-6 h-11 w-full rounded-[10px] bg-[#2F5BFF] text-[15px] font-semibold text-white disabled:opacity-60"
          >
            {loading ? "Signing in..." : "Sign in"}
          </button>
        </form>
      </div>
    </div>
  );
}
