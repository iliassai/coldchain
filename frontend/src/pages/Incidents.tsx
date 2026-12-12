import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { canSeeHistory, formatDate } from "../lib";
import type { IncidentKind, IncidentStatus } from "../types";
import { useAsync } from "../useAsync";

const kindLabel: Record<IncidentKind, string> = {
  TEMPERATURE_OUT_OF_RANGE: "Température hors plage",
  SENSOR_SILENT: "Capteur silencieux",
};

export function Incidents() {
  const { user } = useAuth();
  const [status, setStatus] = useState<IncidentStatus>("OPEN");
  const { data, error, loading, reload } = useAsync(() => api.incidents(status), [status]);

  return (
    <section>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-bold">Incidents</h1>
        <div className="flex gap-2">
          <button
            className={`rounded-md px-3 py-1.5 text-sm font-medium ${
              status === "OPEN" ? "bg-slate-900 text-white" : "border border-slate-300 bg-white"
            }`}
            onClick={() => setStatus("OPEN")}
          >
            Ouverts
          </button>
          {canSeeHistory(user?.role) && (
            <button
              className={`rounded-md px-3 py-1.5 text-sm font-medium ${
                status === "RESOLVED" ? "bg-slate-900 text-white" : "border border-slate-300 bg-white"
              }`}
              onClick={() => setStatus("RESOLVED")}
            >
              Résolus
            </button>
          )}
          <button className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm" onClick={reload}>
            Actualiser
          </button>
        </div>
      </div>

      {loading ? (
        <p className="text-slate-600">Chargement des incidents…</p>
      ) : error ? (
        <div className="rounded-lg bg-red-50 p-4 text-red-700">
          <p>{error}</p>
          <button className="mt-2 underline" onClick={reload}>
            Réessayer
          </button>
        </div>
      ) : !data || data.count === 0 ? (
        <p className="rounded-lg bg-white p-6 text-slate-600">Aucun incident {status === "OPEN" ? "ouvert" : "résolu"}.</p>
      ) : (
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 text-slate-500">
              <tr>
                <th className="px-4 py-3 font-medium">Réfrigérateur</th>
                <th className="px-4 py-3 font-medium">Capteur</th>
                <th className="px-4 py-3 font-medium">Type</th>
                <th className="px-4 py-3 font-medium">Début</th>
                <th className="px-4 py-3 font-medium">Statut</th>
              </tr>
            </thead>
            <tbody>
              {data.results.map((incident) => (
                <tr key={incident.id} className="border-b border-slate-100 last:border-0">
                  <td className="px-4 py-3">
                    <Link className="font-medium underline" to={`/incidents/${incident.id}`}>
                      {incident.refrigerator.name}
                    </Link>
                  </td>
                  <td className="px-4 py-3">{incident.sensor.name}</td>
                  <td className="px-4 py-3">{kindLabel[incident.kind]}</td>
                  <td className="px-4 py-3">{formatDate(incident.started_at)}</td>
                  <td className="px-4 py-3">
                    <span
                      className={`rounded-full px-2.5 py-1 text-xs font-semibold ${
                        incident.status === "OPEN"
                          ? "bg-red-100 text-red-800"
                          : "bg-slate-200 text-slate-600"
                      }`}
                    >
                      {incident.status}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
