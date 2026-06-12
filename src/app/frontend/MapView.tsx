import { useMemo } from "react";
import DeckGL from "@deck.gl/react";
import { PathLayer, ScatterplotLayer } from "@deck.gl/layers";
import { Map } from "react-map-gl";
import type { PickingInfo } from "@deck.gl/core";

const MAPBOX_TOKEN = import.meta.env.VITE_MAPBOX_TOKEN || "";
const INITIAL_VIEW = {
  latitude: 39.7392,
  longitude: -104.9903,
  zoom: 11,
  pitch: 0,
  bearing: 0,
};

type Truck = {
  truck_id: number;
  lat: number;
  lon: number;
  route_array: { lat: number; lon: number }[];
};

type Props = {
  trucks: Truck[];
  pickups: { pickup_id: string; lat: number; lon: number; status: string }[];
  pending: { lat: number; lon: number } | null;
  onMapClick: (p: { lat: number; lon: number }) => void;
};

export default function MapView({ trucks, pickups, pending, onMapClick }: Props) {
  const truckPoints = trucks.map((t) => ({ position: [t.lon, t.lat], truck_id: t.truck_id }));
  const routes = trucks.flatMap((t) => {
    const path = [{ lon: t.lon, lat: t.lat }, ...t.route_array];
    if (path.length < 2) return [];
    return [{ truck_id: t.truck_id, path: path.map((p) => [p.lon, p.lat]) }];
  });
  const pickupPoints = pickups.map((p) => ({
    position: [p.lon, p.lat],
    status: p.status,
    pickup_id: p.pickup_id,
  }));
  const pendingPoint = pending ? [{ position: [pending.lon, pending.lat] }] : [];

  const layers = useMemo(
    () => [
      new PathLayer({
        id: "routes",
        data: routes,
        getPath: (d) => d.path,
        getColor: [59, 130, 246, 200],
        getWidth: 4,
        widthUnits: "pixels",
      }),
      new ScatterplotLayer({
        id: "trucks",
        data: truckPoints,
        getPosition: (d) => d.position,
        getFillColor: [34, 197, 94],
        getRadius: 80,
        radiusUnits: "meters",
        pickable: true,
      }),
      new ScatterplotLayer({
        id: "pickups",
        data: pickupPoints,
        getPosition: (d) => d.position,
        getFillColor: (d) => (d.status === "assigned" ? [34, 197, 94] : [239, 68, 68]),
        getRadius: 60,
        radiusUnits: "meters",
      }),
      new ScatterplotLayer({
        id: "pending",
        data: pendingPoint,
        getPosition: (d) => d.position,
        getFillColor: [250, 204, 21],
        getRadius: 70,
        radiusUnits: "meters",
      }),
    ],
    [routes, truckPoints, pickupPoints, pendingPoint]
  );

  return (
    <DeckGL
      initialViewState={INITIAL_VIEW}
      controller
      layers={layers}
      onClick={(info: PickingInfo) => {
        if (info.coordinate) {
          onMapClick({ lat: info.coordinate[1], lon: info.coordinate[0] });
        }
      }}
    >
      <Map mapboxAccessToken={MAPBOX_TOKEN} mapStyle="mapbox://styles/mapbox/dark-v11" />
    </DeckGL>
  );
}
