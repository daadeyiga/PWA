import { NotificationBell } from "@/components/layout/NotificationBell";
import { SettingsGate } from "@/components/layout/SettingsGate";
import { Sidebar } from "@/components/layout/Sidebar";

export default function AppLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen bg-[#F4F6FB] text-[#151A3A]">
      <div className="hidden md:block">
        <Sidebar />
      </div>
      <main className="min-w-0 flex-1 p-8">
        <div className="mb-4 flex justify-end">
          <NotificationBell />
        </div>
        <SettingsGate>{children}</SettingsGate>
      </main>
    </div>
  );
}
