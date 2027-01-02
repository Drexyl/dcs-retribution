import { selectMapCenter } from "../../api/mapSlice";
import { selectIsRedSide } from "../../api/sessionSlice";
import { selectUi } from "../../api/uiSlice";
import { useAppSelector } from "../../app/hooks";
import { useHasLiveData } from "../live/useLive";
import LeafletRuler from "../ruler/Ruler";
import "./LiberationMap.css";
import { LAYERS, isLayerOn } from "./layers";
import "./secureTiles";
import { Map } from "leaflet";
import { Fragment, useEffect } from "react";
import { BasemapLayer } from "react-esri-leaflet";
import { MapContainer, ScaleControl, useMap } from "react-leaflet";

const DEFAULT_ZOOM = 8;

/** How much of the map's right and bottom lies under the panels, in pixels. */
function coveredByPanels(map: Map): [number, number] {
  const frame = map.getContainer().getBoundingClientRect();
  const boxOf = (panel: string) => {
    const box = document
      .querySelector(`.work > .panel.${panel}`)
      ?.getBoundingClientRect();
    // In narrow windows they come below the map.
    const lies = box && box.top < frame.bottom && box.bottom > frame.top;
    return lies ? box : null;
  };
  const layers = boxOf("layers");
  const info = boxOf("info");
  return [
    layers ? frame.right - layers.left : 0,
    info ? frame.bottom - info.top : 0,
  ];
}

/** Moves to the campaign's center when a campaign is opened. */
function Recenter() {
  const map = useMap();
  const center = useAppSelector(selectMapCenter);
  useEffect(() => {
    const zoom = map.getZoom() ?? DEFAULT_ZOOM;
    const [right, bottom] = coveredByPanels(map);
    const shifted = map.project(center, zoom).add([right / 2, bottom / 2]);
    map.setView(map.unproject(shifted, zoom), zoom, {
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
  const isLive = useHasLiveData();
  return (
    <MapContainer zoom={DEFAULT_ZOOM} zoomControl={false}>
      <Recenter />
      <FollowSize />
      <ScaleControl />
      <LeafletRuler />
      <BasemapLayer key={basemap} name={basemap} />
      {LAYERS.filter((layer) => isLayerOn(layer, layers, isRed, isLive)).map(
        (layer) => (
          <Fragment key={layer.name}>{layer.draw(isRed)}</Fragment>
        ),
      )}
    </MapContainer>
  );
}
