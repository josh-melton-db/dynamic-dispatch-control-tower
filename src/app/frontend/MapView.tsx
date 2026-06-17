import { useMemo, useState } from "react";
import DeckGL from "@deck.gl/react";
import { PathLayer, ScatterplotLayer } from "@deck.gl/layers";
import { Map as MapLibreMap } from "react-map-gl/maplibre";
import "maplibre-gl/dist/maplibre-gl.css";
import type { PickingInfo } from "@deck.gl/core";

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

type QueuedPickup = {
  id: string;
  lat: number;
  lon: number;
  status: "queued" | "assigning" | "assigned" | "failed";
  assignedTruckId?: number;
};

type Props = {
  trucks: Truck[];
  pickups: { pickup_id: string; lat: number; lon: number; status: string; assigned_truck_id?: number }[];
  queuedPickups: QueuedPickup[];
  selectedTruck: number | null;
  onSelectTruck: (truckId: number | null) => void;
  onMapClick: (p: { lat: number; lon: number }) => void;
};

type Position = [number, number];
type Rgba = [number, number, number, number];
type RouteDatum = { truck_id: number; path: Position[]; color: [number, number, number]; stop_count: number };
type TruckDatum = { position: Position; truck_id: number; color: [number, number, number]; stop_count: number };
type PickupDatum = { position: Position; status: string; pickup_id: string; assigned_truck_id?: number };

const TRUCK_COLORS: [number, number, number][] = [
  [34, 211, 238],
  [244, 114, 182],
  [251, 191, 36],
  [129, 140, 248],
  [74, 222, 128],
  [248, 113, 113],
  [167, 139, 250],
  [250, 204, 21],
];

function colorFor(truckId: number): [number, number, number] {
  return TRUCK_COLORS[Math.abs(truckId - 1) % TRUCK_COLORS.length];
}

export default function MapView({
  trucks,
  pickups,
  queuedPickups,
  selectedTruck,
  onSelectTruck,
  onMapClick,
}: Props) {
  const [viewState, setViewState] = useState(INITIAL_VIEW);

  const truckPoints = useMemo(
    () =>
      trucks
        .filter((t) => t.route_array.length > 0)
        .map((t) => ({
          position: [t.lon, t.lat] as Position,
          truck_id: t.truck_id,
          color: colorFor(t.truck_id),
          stop_count: t.route_array.length,
        })) satisfies TruckDatum[],
    [trucks]
  );

  const routes = useMemo<RouteDatum[]>(
    () =>
      trucks.flatMap((t) => {
        const path = [{ lon: t.lon, lat: t.lat }, ...t.route_array];
        if (path.length < 2) return [];
        return [
          {
            truck_id: t.truck_id,
            path: path.map((p) => [p.lon, p.lat] as Position),
            color: colorFor(t.truck_id),
            stop_count: t.route_array.length,
          },
        ];
      }),
    [trucks]
  );

  const pickupPoints = useMemo(
    () =>
      pickups.map((p) => ({
        position: [p.lon, p.lat] as Position,
        status: p.status,
        pickup_id: p.pickup_id,
        assigned_truck_id: p.assigned_truck_id,
      })) satisfies PickupDatum[],
    [pickups]
  );

  const queuedPoints = useMemo(
    () =>
      queuedPickups
        .filter((p) => p.status !== "assigned")
        .map((p) => ({
          position: [p.lon, p.lat],
          pickup_id: p.id,
          status: p.status,
          assigned_truck_id: p.assignedTruckId,
        })),
    [queuedPickups]
  );

  const layers = useMemo(
    () => {
      const isSelected = (truckId?: number) => selectedTruck === null || selectedTruck === truckId;
      const routeColor = (truckId: number, color: [number, number, number]): Rgba =>
        isSelected(truckId) ? [color[0], color[1], color[2], 235] : [color[0], color[1], color[2], 55];

      return [
        new PathLayer<RouteDatum>({
          id: "routes",
          data: routes,
          getPath: (d) => d.path,
          getColor: (d) => routeColor(d.truck_id, d.color),
          getWidth: (d) => (isSelected(d.truck_id) ? 5 : 3),
          widthUnits: "pixels",
          capRounded: true,
          jointRounded: true,
          pickable: true,
          updateTriggers: {
            getColor: [selectedTruck],
            getWidth: [selectedTruck],
          },
        }),
        new ScatterplotLayer<TruckDatum>({
          id: "trucks",
          data: truckPoints,
          getPosition: (d) => d.position,
          getFillColor: (d): Rgba =>
            isSelected(d.truck_id) ? [d.color[0], d.color[1], d.color[2], 245] : [d.color[0], d.color[1], d.color[2], 70],
          getLineColor: [255, 255, 255, 220],
          stroked: true,
          lineWidthMinPixels: 2,
          getRadius: (d) => (isSelected(d.truck_id) ? 95 : 70),
          radiusUnits: "meters",
          pickable: true,
          updateTriggers: {
            getFillColor: [selectedTruck],
            getRadius: [selectedTruck],
          },
        }),
        new ScatterplotLayer<PickupDatum>({
          id: "pickups",
          data: pickupPoints,
          getPosition: (d) => d.position,
          getFillColor: (d) => {
            const color: [number, number, number] = d.assigned_truck_id ? colorFor(d.assigned_truck_id) : [239, 68, 68];
            return isSelected(d.assigned_truck_id)
              ? [color[0], color[1], color[2], 230]
              : [color[0], color[1], color[2], 70];
          },
          getLineColor: [255, 255, 255, 170],
          stroked: true,
          lineWidthMinPixels: 1,
          getRadius: 65,
          radiusUnits: "meters",
          pickable: true,
          updateTriggers: {
            getFillColor: [selectedTruck],
          },
        }),
        new ScatterplotLayer<PickupDatum>({
          id: "queued-pickups",
          data: queuedPoints,
          getPosition: (d) => d.position,
          getFillColor: (d): Rgba =>
            d.status === "failed" ? [248, 113, 113, 245] : [249, 115, 22, 245],
          getLineColor: [255, 255, 255, 240],
          stroked: true,
          lineWidthMinPixels: 3,
          getRadius: (d) => (d.status === "assigning" ? 145 : 120),
          radiusUnits: "meters",
          pickable: true,
        }),
      ];
    },
    [routes, truckPoints, pickupPoints, queuedPoints, selectedTruck]
  );

  return (
    <DeckGL
      viewState={viewState}
      onViewStateChange={({ viewState: next }) => {
        const nextView = next as typeof INITIAL_VIEW;
        setViewState({
          longitude: Number(nextView.longitude),
          latitude: Number(nextView.latitude),
          zoom: Number(nextView.zoom),
          pitch: Number(nextView.pitch ?? 0),
          bearing: Number(nextView.bearing ?? 0),
        });
      }}
      controller
      layers={layers}
      onClick={(info: PickingInfo) => {
        if (info.object && "truck_id" in info.object) {
          onSelectTruck((info.object as { truck_id: number }).truck_id);
          return;
        }
        if (!info.coordinate) return;
        onMapClick({ lat: info.coordinate[1], lon: info.coordinate[0] });
      }}
      getTooltip={({ object }) => {
        if (!object) return null;
        if ("stop_count" in object && "truck_id" in object) {
          const truck = object as { truck_id: number; stop_count: number };
          return {
            html: `<div class="deck-tooltip"><strong>Truck ${truck.truck_id}</strong><div>${truck.stop_count} stops</div></div>`,
            style: { backgroundColor: "transparent", padding: "0" },
          };
        }
        if ("pickup_id" in object) {
          const pickup = object as { pickup_id: string; status: string; assigned_truck_id?: number };
          return {
            html: `<div class="deck-tooltip"><strong>${pickup.pickup_id}</strong><div>${pickup.status}${
              pickup.assigned_truck_id ? ` · T${pickup.assigned_truck_id}` : ""
            }</div></div>`,
            style: { backgroundColor: "transparent", padding: "0" },
          };
        }
        return null;
      }}
    >
      <MapLibreMap reuseMaps mapStyle="https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json" />
    </DeckGL>
  );
}

export { colorFor as truckColor };
