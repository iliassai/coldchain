import type { FridgeStatus } from "../lib";

const styles: Record<FridgeStatus, string> = {
  OK: "bg-emerald-100 text-emerald-800",
  ALERTE: "bg-red-100 text-red-800",
  SILENCIEUX: "bg-amber-100 text-amber-800",
  INACTIF: "bg-slate-200 text-slate-600",
};

export function StatusBadge({ status }: { status: FridgeStatus }) {
  return (
    <span className={`rounded-full px-2.5 py-1 text-xs font-semibold ${styles[status]}`}>
      {status}
    </span>
  );
}
