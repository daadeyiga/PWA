"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createClient } from "@/lib/supabase/client";

const groups: { label?: string; items: { href: string; name: string }[] }[] = [
  {
    items: [{ href: "/", name: "Dashboard" }],
  },
  {
    label: "Planning",
    items: [
      { href: "/planner", name: "Planner" },
      { href: "/tasks", name: "Tasks" },
    ],
  },
  {
    label: "Tracking",
    items: [
      { href: "/tracker", name: "Live tracker" },
      { href: "/history", name: "Time history" },
    ],
  },
  {
    items: [
      { href: "/habits", name: "Habits" },
      { href: "/goals", name: "Goals" },
    ],
  },
  {
    label: "Analytics",
    items: [
      { href: "/analytics", name: "Overview" },
      { href: "/analytics/review", name: "Daily review" },
      { href: "/analytics/reports", name: "Reports" },
    ],
  },
  {
    items: [
      { href: "/journal", name: "Journal" },
      { href: "/categories", name: "Categories" },
      { href: "/settings", name: "Settings" },
    ],
  },
];

export function Sidebar() {
  const pathname = usePathname();
  const router = useRouter();

  async function signOut() {
    await createClient().auth.signOut();
    router.replace("/login");
    router.refresh();
  }

  return (
    <aside className="flex h-screen w-60 shrink-0 flex-col bg-[#171B4A] p-4 text-[#C9D0F5]">
      <div className="mb-6 flex items-center gap-2.5 px-2 text-lg font-bold text-white">
        <span aria-hidden className="inline-block h-8 w-8 rounded-lg bg-[#2F5BFF]" />
        MyProductivity
      </div>
      <nav aria-label="Main" className="flex-1 space-y-4 overflow-y-auto">
        {groups.map((g, i) => (
          <div key={i}>
            {g.label && (
              <div className="px-3 pb-1 text-xs font-semibold uppercase tracking-wide text-[#8E98D6]">
                {g.label}
              </div>
            )}
            <ul className="space-y-0.5">
              {g.items.map((item) => {
                const active =
                  item.href === "/" ? pathname === "/" : pathname === item.href;
                return (
                  <li key={item.href}>
                    <Link
                      href={item.href}
                      aria-current={active ? "page" : undefined}
                      className={`block rounded-lg px-3 py-2 text-sm font-medium ${
                        active ? "bg-[#2F5BFF] text-white" : "hover:bg-white/10"
                      }`}
                    >
                      {item.name}
                    </Link>
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </nav>
      <button
        onClick={signOut}
        className="mt-3 rounded-lg border border-white/20 px-3 py-2 text-left text-sm font-medium text-white hover:bg-white/10"
      >
        Sign out
      </button>
    </aside>
  );
}
