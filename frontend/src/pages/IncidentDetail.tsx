import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { formatDate } from "../lib";
import type {
  Acknowledgement,
  Comment,
  IncidentKind,
  NotificationEvent,
  Reading,
  TimelineEvent,
} from "../types";
import { useAsync } from "../useAsync";

const kindLabel: Record<IncidentKind, string> = {
  TEMPERATURE_OUT_OF_RANGE: "Température hors plage",
  SENSOR_SILENT: "Capteur silencieux",
};

function reading(value: Reading | null | undefined) {
  return value ? `${value.temperature} °C · ${value.humidity ?? "—"} %` : "—";
}

function NotificationCard({
  notification,
  userId,
  onDone,
}: {
  notification: NotificationEvent;
  userId: number;
  onDone: () => void;
}) {
  const [body, setBody] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const canAcknowledge =
    notification.recipient.id === userId && notification.acknowledgement_status === "PENDING";
  const acknowledgedByMe = notification.acknowledgements.some((item) => item.user.id === userId);

  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await action();
      onDone();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Action impossible.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="rounded-lg border border-slate-200 bg-white p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="font-medium">
          Notification niveau {notification.escalation_level} ·{" "}
          {notification.recipient.full_name || notification.recipient.email}
        </p>
        <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs font-semibold">
          {notification.acknowledgement_status}
        </span>
      </div>
      <p className="mt-1 text-sm text-slate-500">
        Livraison {notification.delivery_status} · échéance{" "}
        {formatDate(notification.acknowledgement_deadline)}
      </p>

      {canAcknowledge && (
        <button
          disabled={busy}
          onClick={() => run(() => api.acknowledge(notification.id))}
          className="mt-2 rounded-md bg-slate-900 px-3 py-1.5 text-sm font-medium text-white disabled:opacity-50"
        >
          Acquitter
        </button>
      )}

      {acknowledgedByMe && (
        <form
          className="mt-2 flex gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            if (!body.trim()) return;
            run(async () => {
              await api.comment(notification.id, body.trim());
              setBody("");
            });
          }}
        >
          <input
            value={body}
            onChange={(event) => setBody(event.target.value)}
            placeholder="Ajouter un commentaire"
            className="flex-1 rounded-md border border-slate-300 px-3 py-1.5 text-sm"
          />
          <button
            disabled={busy || !body.trim()}
            className="rounded-md border border-slate-300 px-3 py-1.5 text-sm font-medium disabled:opacity-50"
          >
            Envoyer
          </button>
        </form>
      )}

      {error && <p className="mt-2 text-sm text-red-700">{error}</p>}
    </div>
  );
}

function EventBody({ event, userId, onDone }: { event: TimelineEvent; userId: number; onDone: () => void }) {
  if (event.type === "opened") {
    const trigger = event.data.trigger_measurement as Reading | null;
    const policy = event.data.threshold_policy as
      | { min_temperature: string; max_temperature: string }
      | null;
    return (
      <p className="text-sm text-slate-600">
        Mesure déclencheuse : {reading(trigger)}
        {policy ? ` · plage ${policy.min_temperature}–${policy.max_temperature} °C` : ""}
      </p>
    );
  }
  if (event.type === "notification") {
    return (
      <NotificationCard
        notification={event.data as unknown as NotificationEvent}
        userId={userId}
        onDone={onDone}
      />
    );
  }
  if (event.type === "acknowledged") {
    const item = event.data as unknown as Acknowledgement;
    return (
      <p className="text-sm text-slate-600">
        Acquittée par {item.user.full_name || item.user.email}
      </p>
    );
  }
  if (event.type === "commented") {
    const item = event.data as unknown as Comment;
    return (
      <p className="text-sm text-slate-600">
        <span className="font-medium">{item.author.full_name || item.author.email}</span> : {item.body}
      </p>
    );
  }
  if (event.type === "missed") {
    return <p className="text-sm text-red-700">Notification manquée sans acquittement.</p>;
  }
  if (event.type === "resolved") {
    const resolution = event.data.resolution_measurement as Reading | null;
    return <p className="text-sm text-slate-600">Mesure de résolution : {reading(resolution)}</p>;
  }
  return <pre className="overflow-x-auto text-xs">{JSON.stringify(event.data, null, 2)}</pre>;
}

export function IncidentDetail() {
  const { id = "" } = useParams();
  const { user } = useAuth();
  const { data, error, loading, reload } = useAsync(() => api.timeline(id), [id]);

  if (loading) return <p className="text-slate-600">Chargement de l’incident…</p>;
  if (error) return <p className="rounded-lg bg-red-50 p-4 text-red-700">{error}</p>;
  if (!data || !user) return null;

  const incident = data.incident;

  return (
    <section className="space-y-5">
      <div>
        <Link to="/incidents" className="text-sm text-slate-500 underline">
          ← Tous les incidents
        </Link>
        <div className="mt-2 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-bold">
              {incident.refrigerator.name} · {kindLabel[incident.kind]}
            </h1>
            <p className="text-slate-500">
              Capteur {incident.sensor.name} · ouvert le {formatDate(incident.started_at)}
            </p>
          </div>
          <span
            className={`rounded-full px-3 py-1 text-sm font-semibold ${
              incident.status === "OPEN" ? "bg-red-100 text-red-800" : "bg-slate-200 text-slate-600"
            }`}
          >
            {incident.status}
          </span>
        </div>
      </div>

      <ol className="space-y-3">
        {data.events.map((event, index) => (
          <li key={`${event.type}-${event.occurred_at}-${index}`} className="rounded-xl border border-slate-200 bg-white p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-sm font-semibold capitalize">{event.type}</p>
              <p className="text-xs text-slate-500">{formatDate(event.occurred_at)}</p>
            </div>
            <div className="mt-1">
              <EventBody event={event} userId={user.id} onDone={reload} />
            </div>
          </li>
        ))}
      </ol>
    </section>
  );
}
