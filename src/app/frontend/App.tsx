import { useCallback, useEffect, useState } from "react";
import MapView from "./MapView";

type Truck = {
  truck_id: number;
  lat: number;
  lon: number;
  route_array: { lat: number; lon: number; stop_id?: string }[];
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

export default function App() {
  const [state, setState] = useState<State>({ trucks: [], pickups: [] });
  const [pending, setPending] = useState<{ lat: number; lon: number } | null>(null);
  const [loading, setLoading] = useState(false);
  const [lastDecision, setLastDecision] = useState<string>("");

  const refresh = useCallback(async () => {
    const res = await fetch("/api/state");
    if (res.ok) setState(await res.json());
  }, []);

  useEffect(() => {
    refresh();
    const id = setInterval(refresh, 1500);
    return () => clearInterval(id);
  }, [refresh]);

  const submitPickup = async () => {
    if (!pending) return;
    setLoading(true);
    try {
      const res = await fetch("/api/pickup", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ lat: pending.lat, lon: pending.lon, size_units: 2 }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(JSON.stringify(data));
      setLastDecision(
        `Assigned ${data.assignment.assigned_truck_id} (+${data.assignment.marginal_km} km)`
      );
      setPending(null);
      await refresh();
    } catch (e) {
      setLastDecision(`Error: ${e}`);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="layout">
      <aside className="sidebar">
        <h1>Dynamic Dispatch Control Tower</h1>
        <p className="muted">Click the map to stage a pickup, then assign via the solver.</p>
        <div className="card">
          <div>Trucks: {state.trucks.length}</div>
          <div>Pickups: {state.pickups.length}</div>
          {pending && (
            <p>
              Staged: {pending.lat.toFixed(4)}, {pending.lon.toFixed(4)}
            </p>
          )}
          <button disabled={!pending || loading} onClick={submitPickup}>
            {loading ? "Assigning…" : "Assign Pickup"}
          </button>
          {lastDecision && <p className="muted">{lastDecision}</p>}
        </div>
        <div className="card">
          <strong>Recent pickups</strong>
          {state.pickups.slice(0, 8).map((p) => (
            <div key={p.pickup_id}>
              <span className={`badge ${p.status}`}>{p.status}</span> {p.pickup_id}
              {p.assigned_truck_id ? ` → T${p.assigned_truck_id}` : ""}
            </div>
          ))}
        </div>
      </aside>
      <div className="map-wrap">
        <MapView trucks={state.trucks} pickups={state.pickups} pending={pending} onMapClick={setPending} />
      </div>
    </div>
  );
}
