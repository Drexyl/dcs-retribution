import {
  Flight,
  Waypoint,
  useSetWaypointPositionMutation,
} from "../../api/liberationApi";
import { selectCan } from "../../api/sessionSlice";
import { useAppSelector } from "../../app/hooks";
import { useLatest } from "../../hooks/useLatest";
import { Icon } from "leaflet";
import { Marker as LMarker } from "leaflet";
import icon from "leaflet/dist/images/marker-icon.png";
import iconShadow from "leaflet/dist/images/marker-shadow.png";
import { MutableRefObject, useCallback, useEffect, useRef } from "react";
import { Marker, Tooltip, useMap, useMapEvent } from "react-leaflet";

const WAYPOINT_ICON = new Icon({
  iconUrl: icon,
  shadowUrl: iconShadow,
  iconAnchor: [12, 41],
});

interface WaypointMarkerProps {
  number: number;
  waypoint: Waypoint;
  flight: Flight;
}

const WaypointMarker = (props: WaypointMarkerProps) => {
  // Most props of react-leaflet types are immutable and components will not
  // update to account for changes, so we can't simply use the `permanent`
  // property of the tooltip to control tooltip visibility based on the zoom
  // level.
  //
  // On top of that, listening for zoom changes and opening/closing is not
  // sufficient because clicking anywhere will close any opened tooltips (even
  // if they are permanent; once openTooltip has been called that seems to no
  // longer have any effect).
  //
  // Instead, listen for zoom changes and rebind the tooltip when the zoom level
  // changes.
  const map = useMap();
  const marker: MutableRefObject<LMarker | undefined> = useRef();

  const canPlan = useAppSelector(selectCan("plan_missions"));
  const [putDestination] = useSetWaypointPositionMutation();

  const rebindTooltip = useCallback(() => {
    if (marker.current === undefined) {
      return;
    }

    const tooltip = marker.current.getTooltip();
    if (tooltip === undefined) {
      return;
    }

    const permanent = map.getZoom() >= 9;
    marker.current
      .unbindTooltip()
      .bindTooltip(tooltip, { permanent: permanent });
  }, [map]);
  useMapEvent("zoomend", rebindTooltip);

  const latest = useLatest(props.waypoint);
  // The revision that was on screen when the drag began.
  const dragRevision = useRef(props.flight.revision);

  const tooltipText = () => {
    const waypoint = latest.current;
    return (
      `${props.number - 1} ${waypoint.name}<br />` +
      `${waypoint.altitude_ft.toFixed()} ft ${waypoint.altitude_reference}<br />` +
      waypoint.timing
    );
  };

  useEffect(() => {
    marker.current?.setTooltipContent(tooltipText());
  });

  const waypoint = props.waypoint;
  return (
    <Marker
      position={waypoint.position}
      icon={WAYPOINT_ICON}
      draggable={canPlan}
      eventHandlers={{
        dragstart: (e) => {
          const m: LMarker = e.target;
          dragRevision.current = props.flight.revision;
          m.setTooltipContent("Waiting to recompute TOT...");
        },
        dragend: async (e) => {
          const m: LMarker = e.target;
          const destination = m.getLatLng();
          try {
            await putDestination({
              flightId: props.flight.id,
              waypointIdx: props.number,
              "if-match": dragRevision.current,
              leafletPoint: { lat: destination.lat, lng: destination.lng },
            }).unwrap();
          } catch (e) {
            console.error("Failed to set waypoint position", e);
            // Nothing changed, so put the marker back where the waypoint is.
            m.setLatLng(latest.current.position);
            m.setTooltipContent(tooltipText());
          }
        },
      }}
      ref={(ref) => {
        if (ref != null) {
          marker.current = ref;
        }
      }}
    >
      <Tooltip position={waypoint.position} />
    </Marker>
  );
};

export default WaypointMarker;
