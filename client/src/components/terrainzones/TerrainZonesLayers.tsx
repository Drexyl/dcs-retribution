import { useAppSelector } from "../../app/hooks";
import { LatLngLiteral } from "leaflet";
import { LayerGroup, Polygon } from "react-leaflet";
import { selectMapZones } from "../../api/mapZonesSlice";

interface TerrainZoneLayerProps {
  zones: LatLngLiteral[][][];
  color: string;
  fillColor: string;
}

function TerrainZoneLayer(props: TerrainZoneLayerProps) {
  return (
    <LayerGroup>
      {props.zones.map((poly, idx) => {
        return (
          <Polygon
            key={idx}
            positions={poly}
            color={props.color}
            fillColor={props.fillColor}
            fillOpacity={1}
            interactive={false}
          />
        );
      })}
    </LayerGroup>
  );
}

const COLORS = {
  inclusion: { color: "#969696", fillColor: "#4b4b4b" },
  exclusion: { color: "#969696", fillColor: "#303030" },
  sea: { color: "#344455", fillColor: "#344455" },
};

export default function TerrainZones(props: { kind: keyof typeof COLORS }) {
  const zones = useAppSelector(selectMapZones).mapZones;
  if (!zones) {
    return null;
  }
  return <TerrainZoneLayer zones={zones[props.kind]} {...COLORS[props.kind]} />;
}
