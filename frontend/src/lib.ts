import type { Refrigerator, Role } from "./types";

export type FridgeStatus = "INACTIF" | "ALERTE" | "SILENCIEUX" | "OK";

const SILENT_AFTER_MS = 40 * 60 * 1000;

export function minutesSince(iso: string, now = Date.now()) {
  return Math.max(0, Math.floor((now - new Date(iso).getTime()) / 60000));
}

export function formatAge(iso: string | null, now = Date.now()) {
  if (!iso) return "jamais";
  const minutes = minutesSince(iso, now);
  if (minutes < 1) return "à l'instant";
  if (minutes < 60) return `il y a ${minutes} min`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `il y a ${hours} h`;
  return `il y a ${Math.floor(hours / 24)} j`;
}

export function formatDate(iso: string | null) {
  if (!iso) return "—";
  return new Date(iso).toLocaleString("fr-FR", {
    dateStyle: "short",
    timeStyle: "short",
  });
}

// Display-only: incidents and escalation stay authoritative in the backend.
export function refrigeratorStatus(fridge: Refrigerator, now = Date.now()): FridgeStatus {
  if (!fridge.is_active) return "INACTIF";
  if ((fridge.open_incident_count ?? 0) > 0) return "ALERTE";
  const last = fridge.latest_reading?.measured_at;
  if (!last) return "SILENCIEUX";
  if (now - new Date(last).getTime() > SILENT_AFTER_MS) return "SILENCIEUX";
  return "OK";
}

export function canSeeHistory(role: Role | undefined) {
  return role === "OPERATOR_3" || role === "ADMIN";
}

export function roleLabel(role: Role) {
  return { ADMIN: "Administrateur", OPERATOR_1: "Opérateur N1", OPERATOR_2: "Opérateur N2", OPERATOR_3: "Opérateur N3" }[role];
}
