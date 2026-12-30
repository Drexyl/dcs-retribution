import { selectMapCenter } from "../../api/mapSlice";
import { selectIsRedSide } from "../../api/sessionSlice";
import { selectUi } from "../../api/uiSlice";
import { useAppSelector } from "../../app/hooks";
import LeafletRuler from "../ruler/Ruler";
import "./LiberationMap.css";
import { LAYERS, isLayerOn } from "./layers";
import "./secureTiles";
import { Fragment, useEffect } from "react";
import { BasemapLayer } from "react-esri-leaflet";
import { MapContainer, ScaleControl, useMap } from "react-leaflet";

const DEFAULT_ZOOM = 8;

/** Moves to the campaign's center when a campaign is opened. */
function Recenter() {
  const map = useMap();
  const center = useAppSelector(selectMapCenter);
  useEffect(() => {
    map.setView(center, map.getZoom() ?? DEFAULT_ZOOM, {
      animate: true,
      duration: 1,
    });
  }, [map, center]);
  return null;
}

/** Leaflet only notices when the window's size changes, not its own. */
function FollowSize() {
  const map = useMap();
  useEffect(() => {
    if (typeof ResizeObserver === "undefined") {
      return;
    }
    const observer = new ResizeObserver(() =>
      map.invalidateSize({ animate: false }),
    );
    observer.observe(map.getContainer());
    return () => observer.disconnect();
  }, [map]);
  return null;
}

export default function LiberationMap() {
  const isRed = useAppSelector(selectIsRedSide);
  const { basemap, layers } = useAppSelector(selectUi);
  return (
    <MapContainer zoom={DEFAULT_ZOOM} zoomControl={false}>
      <Recenter />
      <FollowSize />
      <ScaleControl />
      <LeafletRuler />
      <BasemapLayer key={basemap} name={basemap} />
      {LAYERS.filter((layer) => isLayerOn(layer, layers, isRed)).map(
        (layer) => (
          <Fragment key={layer.name}>{layer.draw(isRed)}</Fragment>
        ),
      )}
    </MapContainer>
  );
}
