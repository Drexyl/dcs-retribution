/// <reference path="./leaflet-ruler.d.ts" />
import { selectUi, toolChosen } from "../../api/uiSlice";
import { useAppDispatch, useAppSelector } from "../../app/hooks";
import "./Ruler.css";
import L from "leaflet";
import "leaflet-ruler";
import { useEffect, useRef } from "react";
import { useMap } from "react-leaflet";

const OPTIONS = {
  position: "topleft",
  circleMarker: {
    color: "yellow",
    radius: 2,
  },
  lineStyle: {
    color: "yellow",
    dashArray: "1,6",
  },
  lengthUnit: {
    factor: 0.539956803, // from km to nm
    display: "NM",
    decimal: 2,
    label: "Distance",
  },
};

/** Measures on the map while the ruler is chosen in the tool strip. */
export default function LeafletRuler() {
  const map = useMap();
  const dispatch = useAppDispatch();
  const measuring = useAppSelector(selectUi).tool === "ruler";
  // The plugin has no way to switch it other than its own button, which is hidden.
  const ruler = useRef<any>(null);

  useEffect(() => {
    const control: any = L.control.ruler(OPTIONS);
    const toggle = control._toggleMeasure;
    control._toggleMeasure = function () {
      toggle.call(this);
      if (!this._choice) {
        // It also stops by itself, when Escape is pressed.
        dispatch(toolChosen("select"));
      }
    };
    control.addTo(map);
    ruler.current = control;
    return () => {
      control.remove();
      ruler.current = null;
    };
  }, [map, dispatch]);

  useEffect(() => {
    const control = ruler.current;
    if (control === null || control._choice === measuring) {
      return;
    }
    if (!measuring && control._clickedLatLong && control._tempLine) {
      // Otherwise the unfinished line stays on the map.
      map.removeLayer(control._tempLine);
      map.removeLayer(control._tempPoint);
    }
    control._toggleMeasure();
  }, [map, measuring]);

  return null;
}
