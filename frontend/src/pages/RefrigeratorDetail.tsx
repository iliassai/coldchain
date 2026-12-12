import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { StatusBadge } from "../components/StatusBadge";
import { TemperatureChart } from "../components/TemperatureChart";
import { canSeeHistory, formatAge, formatDate, refrigeratorStatus } from "../lib";
import { useAsync } from "../useAsync";

function toLocalInput(date: Date) {
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

const initialTo = new Date();
const initialFrom = new Date(initialTo.getTime() - 24 * 60 * 60 * 1000);

export function RefrigeratorDetail() {
  const { id = "" } = useParams();
  const { user } = useAuth();
  const allowed = canSeeHistory(user?.role);

  const [from, setFrom] = useState(toLocalInput(initialFrom));
  const [to, setTo] = useState(toLocalInput(initialTo));
  const [range, setRange] = useState({ from: from, to: to });

  const fridge = useAsync(() => api.refrigerator(id), [id]);
  const history = useAsync(
    () =>
      allowed
        ? api.history(id, new Date(range.from).toISOString(), new Date(range.to).toISOString())
        : Promise.resolve(null),
    [id, range.from, range.to, allowed],
  );

  if (fridge.loading) return <p className="text-slate-600">Chargement…</p>;
  if (fridge.error) return <p className="rounded-lg bg-red-50 p-4 text-red-700">{fridge.error}</p>;
  if (!fridge.data) return null;

  const item = fridge.data;
  const threshold = item.threshold_policy;
  const rows = history.data?.results ?? [];

  return (
    <section className="space-y-6">
      <div>
        <Link to="/" className="text-sm text-slate-500 underline">
          ← Tous les réfrigérateurs
        </Link>
        <div className="mt-2 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-bold">{item.name}</h1>
            <p className="text-slate-500">{item.location || "Sans emplacement"}</p>
          </div>
          <StatusBadge status={refrigeratorStatus(item)} />
        </div>
      </div>

      <div className="grid gap-4 sm:grid-cols-3">
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-sm text-slate-500">Dernière mesure</p>
          <p className="mt-1 text-3xl font-bold">
            {item.latest_reading ? `${item.latest_reading.temperature} °C` : "—"}
          </p>
          <p className="text-sm text-slate-500">
            {item.latest_reading?.humidity ?? "—"} % ·{" "}
            {formatAge(item.latest_reading?.measured_at ?? null)}
          </p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-sm text-slate-500">Plage autorisée</p>
          <p className="mt-1 text-3xl font-bold">
            {threshold ? `${threshold.min_temperature}–${threshold.max_temperature} °C` : "—"}
          </p>
          <p className="text-sm text-slate-500">
            {threshold ? `Depuis le ${formatDate(threshold.effective_from)}` : "Aucune politique"}
          </p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-sm text-slate-500">Incidents ouverts</p>
          <p className="mt-1 text-3xl font-bold">{item.open_incident_count ?? 0}</p>
          <p className="text-sm text-slate-500">{item.sensor_count ?? item.sensors.length} capteur(s)</p>
        </div>
      </div>

      <div className="rounded-xl border border-slate-200 bg-white p-4">
        <h2 className="font-semibold">Capteurs</h2>
        {item.sensors.length === 0 ? (
          <p className="mt-2 text-sm text-slate-500">Aucun capteur.</p>
        ) : (
          <ul className="mt-2 divide-y divide-slate-100">
            {item.sensors.map((sensor) => (
              <li key={sensor.id} className="flex justify-between py-2 text-sm">
                <span>
                  {sensor.name} {sensor.is_active ? "" : "(inactif)"}
                </span>
                <span className="text-slate-500">
                  Dernière activité {formatAge(sensor.last_seen_at)}
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="rounded-xl border border-slate-200 bg-white p-4">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <h2 className="font-semibold">Historique de température</h2>
          {allowed && (
            <form
              className="flex flex-wrap items-end gap-2 text-sm"
              onSubmit={(event) => {
                event.preventDefault();
                setRange({ from, to });
              }}
            >
              <label>
                Du
                <input
                  type="datetime-local"
                  value={from}
                  onChange={(event) => setFrom(event.target.value)}
                  className="ml-1 rounded-md border border-slate-300 px-2 py-1"
                />
              </label>
              <label>
                Au
                <input
                  type="datetime-local"
                  value={to}
                  onChange={(event) => setTo(event.target.value)}
                  className="ml-1 rounded-md border border-slate-300 px-2 py-1"
                />
              </label>
              <button className="rounded-md bg-slate-900 px-3 py-1.5 font-medium text-white">
                Afficher
              </button>
            </form>
          )}
        </div>

        {!allowed ? (
          <p className="mt-3 text-sm text-slate-500">
            L’historique détaillé est réservé aux opérateurs N3 et aux administrateurs.
          </p>
        ) : history.loading ? (
          <p className="mt-3 text-slate-500">Chargement de l’historique…</p>
        ) : history.error ? (
          <p className="mt-3 rounded-md bg-red-50 p-3 text-sm text-red-700">{history.error}</p>
        ) : rows.length === 0 ? (
          <p className="mt-3 text-sm text-slate-500">Aucune mesure sur cette période.</p>
        ) : (
          <>
            <div className="mt-3">
              <TemperatureChart
                rows={rows}
                min={Number(threshold?.min_temperature ?? 2)}
                max={Number(threshold?.max_temperature ?? 8)}
              />
            </div>
            <div className="mt-3 overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-200 text-slate-500">
                  <tr>
                    <th className="py-2 font-medium">Mesuré le</th>
                    <th className="py-2 font-medium">Température</th>
                    <th className="py-2 font-medium">Humidité</th>
                    <th className="py-2 font-medium">Reçu le</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((row) => (
                    <tr key={row.id} className="border-b border-slate-100">
                      <td className="py-2">{formatDate(row.measured_at)}</td>
                      <td className="py-2">{row.temperature} °C</td>
                      <td className="py-2">{row.humidity ?? "—"} %</td>
                      <td className="py-2 text-slate-500">{formatDate(row.received_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </div>
    </section>
  );
}
