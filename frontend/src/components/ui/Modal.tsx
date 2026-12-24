"use client";

import { useEffect, useRef } from "react";

// A thin wrapper around the native <dialog>: focus handling and Esc come for free.
export function Modal({
  open,
  onClose,
  title,
  children,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  children: React.ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);

  return (
    <dialog
      ref={ref}
      onClose={onClose}
      onClick={(e) => e.target === ref.current && onClose()}
      className="m-auto w-full max-w-lg rounded-2xl p-0 shadow-xl backdrop:bg-[#151A3A]/50"
    >
      {open && (
        <div className="p-6">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="text-xl font-bold">{title}</h2>
            <button onClick={onClose} aria-label="Close" className="rounded p-1 text-[#5A6280] hover:bg-[#F4F6FB]">
              ✕
            </button>
          </div>
          {children}
        </div>
      )}
    </dialog>
  );
}
