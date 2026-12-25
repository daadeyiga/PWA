export const inputClass =
  "w-full rounded-lg border border-[#D5DAEC] bg-white px-3 py-2 text-sm outline-none focus:border-[#2F5BFF] focus:ring-2 focus:ring-[#2F5BFF]/20";

export const primaryBtn =
  "rounded-lg bg-[#2F5BFF] px-4 py-2 text-sm font-semibold text-white hover:bg-[#2449D6] disabled:opacity-50";

export const ghostBtn =
  "rounded-lg border border-[#D5DAEC] bg-white px-4 py-2 text-sm font-semibold hover:bg-[#F4F6FB] disabled:opacity-50";

export function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="block">
      <span className="mb-1 block text-sm font-medium">{label}</span>
      {children}
    </label>
  );
}

export function ErrorText({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <p role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">
      {message}
    </p>
  );
}

// For a row of buttons. A <label> around buttons would press the first one when the caption is clicked.
export function FieldGroup({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <fieldset>
      <legend className="mb-1 block text-sm font-medium">{label}</legend>
      {children}
    </fieldset>
  );
}
