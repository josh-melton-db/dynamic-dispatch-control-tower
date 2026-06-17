import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import MapView, { truckColor } from "./MapView";

type Truck = {
  truck_id: number;
  lat: number;
  lon: number;
  route_array: { lat: number; lon: number; stop_id?: string }[];
  total_capacity: number;
  remaining_capacity: number;
};

type Pickup = {
  pickup_id: string;
  lat: number;
  lon: number;
  status: string;
  assigned_truck_id?: number;
};

type State = { trucks: Truck[]; pickups: Pickup[] };

type QueuedPickup = {
  id: string;
  lat: number;
  lon: number;
  status: "queued" | "assigning" | "assigned" | "failed";
  error?: string;
  assignedTruckId?: number;
};

const makeQueueId = () =>
  `PKG-${Date.now().toString(36).toUpperCase()}-${Math.random().toString(36).slice(2, 6).toUpperCase()}`;

async function readJsonOrText(res: Response) {
  const text = await res.text();
  if (!text) return null;
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

export default function App() {
  const [state, setState] = useState<State>({ trucks: [], pickups: [] });
  const [queuedPickups, setQueuedPickups] = useState<QueuedPickup[]>([]);
  const [selectedTruck, setSelectedTruck] = useState<number | null>(null);
  const [lastDecision, setLastDecision] = useState<string>("");
  const processingRef = useRef(false);

  const refresh = useCallback(async () => {
    const res = await fetch("/api/state");
    if (res.ok) setState(await res.json());
  }, []);

  useEffect(() => {
    refresh();
    const id = setInterval(refresh, 1500);
    return () => clearInterval(id);
  }, [refresh]);

  const addQueuedPickup = useCallback((point: { lat: number; lon: number }) => {
    setQueuedPickups((items) => [
      ...items,
      { id: makeQueueId(), lat: point.lat, lon: point.lon, status: "queued" },
    ]);
  }, []);

  const removeQueuedPickup = (id: string) => {
    setQueuedPickups((items) => items.filter((item) => item.id !== id));
  };

  const retryQueuedPickup = (id: string) => {
    setQueuedPickups((items) =>
      items.map((item) =>
        item.id === id ? { ...item, status: "queued", error: undefined, assignedTruckId: undefined } : item
      )
    );
  };

  useEffect(() => {
    const next = queuedPickups.find((item) => item.status === "queued");
    if (!next || processingRef.current) return;

    const assignNextPickup = async () => {
      processingRef.current = true;
      setQueuedPickups((items) =>
        items.map((item) => (item.id === next.id ? { ...item, status: "assigning" } : item))
      );

      try {
        const res = await fetch("/api/pickup", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            pickup_id: next.id,
            lat: next.lat,
            lon: next.lon,
            size_units: 2,
          }),
        });
        const data = await readJsonOrText(res);
        if (!res.ok) {
          const detail = data === null ? `Request failed with ${res.status}` : typeof data === "string" ? data : JSON.stringify(data);
          throw new Error(detail);
        }
        if (!data || typeof data === "string") throw new Error("Assignment response was empty");

        const assignedTruckId = data.assignment.assigned_truck_id;
        setQueuedPickups((items) =>
          items.map((item) =>
            item.id === next.id ? { ...item, status: "assigned", assignedTruckId } : item
          )
        );
        setLastDecision(
          `Assigned ${next.id} to T${assignedTruckId} (+${data.assignment.marginal_km} km)`
        );
        await refresh();
      } catch (e) {
        setQueuedPickups((items) =>
          items.map((item) =>
            item.id === next.id ? { ...item, status: "failed", error: String(e) } : item
          )
        );
        setLastDecision(`Error assigning ${next.id}: ${e}`);
      } finally {
        processingRef.current = false;
        setQueuedPickups((items) => [...items]);
      }
    };

    assignNextPickup();
  }, [queuedPickups, refresh]);

  const routesByTruck = useMemo(
    () =>
      state.trucks
        .map((truck) => ({
          truck,
          stops: truck.route_array,
          color: truckColor(truck.truck_id),
        }))
        .sort((a, b) => a.truck.truck_id - b.truck.truck_id),
    [state.trucks]
  );

  const activeAssignments = queuedPickups.filter((item) => item.status === "queued" || item.status === "assigning");

  return (
    <div className="layout">
      <aside className="sidebar">
        <h1>Dynamic Dispatch Control Tower</h1>
        <p className="muted">Click the map to drop pickups. They queue immediately and assign one at a time.</p>
        <div className="card summary-card">
          <div>
            <span className="stat">{state.trucks.length}</span>
            <span className="muted"> trucks</span>
          </div>
          <div>
            <span className="stat">{state.pickups.length}</span>
            <span className="muted"> persisted pickups</span>
          </div>
          <div>
            <span className="stat">{activeAssignments.length}</span>
            <span className="muted"> queued/assigning</span>
          </div>
          {lastDecision && <p className="muted">{lastDecision}</p>}
        </div>

        <div className="card route-card">
          <div className="card-heading">
            <strong>Routes</strong>
            {selectedTruck !== null && (
              <button className="link-button" onClick={() => setSelectedTruck(null)}>
                Clear
              </button>
            )}
          </div>
          {routesByTruck.map(({ truck, stops, color }) => {
            const isSelected = selectedTruck === truck.truck_id;
            const dimmed = selectedTruck !== null && !isSelected;
            return (
              <button
                key={truck.truck_id}
                className={`route-row ${isSelected ? "selected" : ""} ${dimmed ? "dimmed" : ""}`}
                onClick={() => setSelectedTruck(isSelected ? null : truck.truck_id)}
              >
                <span className="route-dot" style={{ backgroundColor: `rgb(${color.join(",")})` }} />
                <span className="route-main">
                  <strong>T{truck.truck_id}</strong>
                  <span className="muted">
                    {stops.length} stops · capacity {truck.remaining_capacity}/{truck.total_capacity}
                  </span>
                  {stops.length > 0 && (
                    <span className="stop-list">
                      {stops.map((stop, index) => stop.stop_id ?? `Stop ${index + 1}`).join(" → ")}
                    </span>
                  )}
                </span>
              </button>
            );
          })}
        </div>

        <div className="card">
          <div className="card-heading">
            <strong>Pickup queue</strong>
            {queuedPickups.length > 0 && (
              <button
                className="link-button"
                onClick={() =>
                  setQueuedPickups((items) =>
                    items.filter((item) => item.status === "assigning" || item.status === "queued")
                  )
                }
              >
                Hide done
              </button>
            )}
          </div>
          {queuedPickups.length === 0 && <p className="muted">Click the map to queue pickups.</p>}
          {queuedPickups.map((item) => (
            <div className="queue-row" key={item.id}>
              <div>
                <span className={`badge ${item.status}`}>{item.status}</span> {item.id}
                <div className="muted">
                  {item.lat.toFixed(4)}, {item.lon.toFixed(4)}
                  {item.assignedTruckId ? ` · T${item.assignedTruckId}` : ""}
                </div>
                {item.error && <div className="error-text">{item.error}</div>}
              </div>
              <div className="queue-actions">
                {item.status === "failed" && (
                  <button className="small-button" onClick={() => retryQueuedPickup(item.id)}>
                    Retry
                  </button>
                )}
                {(item.status === "queued" || item.status === "failed" || item.status === "assigned") && (
                  <button className="small-button secondary" onClick={() => removeQueuedPickup(item.id)}>
                    Remove
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>

        <div className="card">
          <strong>Recent pickups</strong>
          {state.pickups.slice(0, 8).map((p) => (
            <div className="recent-row" key={p.pickup_id}>
              <span className={`badge ${p.status}`}>{p.status}</span> {p.pickup_id}
              {p.assigned_truck_id ? ` → T${p.assigned_truck_id}` : ""}
            </div>
          ))}
        </div>
      </aside>
      <div className="map-wrap">
        <MapView
          trucks={state.trucks}
          pickups={state.pickups}
          queuedPickups={queuedPickups}
          selectedTruck={selectedTruck}
          onSelectTruck={setSelectedTruck}
          onMapClick={addQueuedPickup}
        />
      </div>
    </div>
  );
}
