"use client";

import { AnimatePresence, motion } from "framer-motion";
import { CircleCheck, CircleX } from "lucide-react";
import { createContext, useCallback, useContext, useMemo, useState } from "react";

type Toast = { id: number; text: string; tone: "good" | "bad" };
type Notify = {
  success: (text: string) => void;
  /** Runs an action and reports any failure; resolves to undefined when it failed. */
  attempt: <T>(action: () => Promise<T>, success?: string | ((result: T) => string)) => Promise<T | undefined>;
};

const ToastContext = createContext<Notify | null>(null);
let nextId = 1;

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);

  const push = useCallback((text: string, tone: Toast["tone"]) => {
    const id = nextId++;
    setToasts((list) => [...list.slice(-2), { id, text, tone }]);
    setTimeout(() => setToasts((list) => list.filter((t) => t.id !== id)), tone === "bad" ? 7000 : 4000);
  }, []);

  const notify = useMemo<Notify>(
    () => ({
      success: (text) => push(text, "good"),
      attempt: async (action, success) => {
        try {
          const result = await action();
          if (success) push(typeof success === "function" ? success(result) : success, "good");
          return result;
        } catch (error) {
          push(error instanceof Error ? error.message : "Something went wrong.", "bad");
          return undefined;
        }
      },
    }),
    [push],
  );

  return (
    <ToastContext value={notify}>
      {children}
      <div
        role="status"
        className="pointer-events-none fixed inset-x-4 top-4 z-50 flex flex-col items-center gap-2 lg:items-end"
      >
        <AnimatePresence>
          {toasts.map((toast) => (
            <motion.div
              key={toast.id}
              layout
              initial={{ opacity: 0, y: -16 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, scale: 0.96 }}
              className="flex max-w-md items-start gap-2.5 rounded-xl border border-line bg-raised px-4 py-3 text-sm shadow-xl"
            >
              {toast.tone === "good" ? (
                <CircleCheck className="mt-0.5 size-4 shrink-0 text-good" />
              ) : (
                <CircleX className="mt-0.5 size-4 shrink-0 text-bad" />
              )}
              {toast.text}
            </motion.div>
          ))}
        </AnimatePresence>
      </div>
    </ToastContext>
  );
}

export function useToast(): Notify {
  const value = useContext(ToastContext);
  if (!value) throw new Error("useToast needs a ToastProvider");
  return value;
}
