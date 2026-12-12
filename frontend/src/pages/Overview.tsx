import { Link } from "react-router-dom";
import { api } from "../api";
import { StatusBadge } from "../components/StatusBadge";
import { formatAge, refrigeratorStatus } from "../lib";
import { useAsync } from "../useAsync";

export function Overview() {
  const { data, error, loading, reload } = useAsync(() => api.refrigerators(), []);

  if (loading) return <p className="text-slate-600">Chargement des réfrigérateurs…</p>;
  if (error) {
    return (
      <div className="rounded-lg bg-red-50 p-4 text-red-700">
        <p>{error}</p>
        <button className="mt-2 underline" onClick={reload}>
          Réessayer
        </button>
      </div>
    );
  }
  if (!data || data.count === 0) {
    return <p className="rounded-lg bg-white p-6 text-slate-600">Aucun réfrigérateur configuré.</p>;
  }

  return (
    <section>
      <div className="mb-4 flex items-center justify-between">
        <h1 className="text-2xl font-bold">Réfrigérateurs</h1>
        <button className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm" onClick={reload}>
          Actualiser
        </button>
      </div>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {data.results.map((fridge) => (
          <Link
            key={fridge.id}
            to={`/refrigerators/${fridge.id}`}
            className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm hover:border-slate-400"
          >
            <div className="flex items-start justify-between gap-2">
              <div>
                <h2 className="font-semibold">{fridge.name}</h2>
                <p className="text-sm text-slate-500">{fridge.location || "Sans emplacement"}</p>
              </div>
              <StatusBadge status={refrigeratorStatus(fridge)} />
            </div>
            <p className="mt-4 text-3xl font-bold">
              {fridge.latest_reading ? `${fridge.latest_reading.temperature} °C` : "—"}
            </p>
            <p className="text-sm text-slate-500">
              Humidité {fridge.latest_reading?.humidity ?? "—"} % ·{" "}
              {formatAge(fridge.latest_reading?.measured_at ?? null)}
            </p>
            <div className="mt-3 flex justify-between text-xs text-slate-500">
              <span>
                Plage {fridge.threshold_policy?.min_temperature ?? "?"}–
                {fridge.threshold_policy?.max_temperature ?? "?"} °C
              </span>
              <span>
                {fridge.sensor_count ?? fridge.sensors.length} capteur(s) ·{" "}
                {fridge.open_incident_count ?? 0} incident(s)
              </span>
            </div>
          </Link>
        ))}
      </div>
    </section>
  );
}
