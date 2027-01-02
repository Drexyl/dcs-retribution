import { selectOverview } from "../../api/campaignSlice";
import { useSetIntelPictureMutation } from "../../api/liberationApi";
import { selectCan, selectIsRedSide } from "../../api/sessionSlice";
import {
  Basemap,
  basemapChosen,
  layerSwitched,
  layersPanelToggled,
  selectUi,
  toolChosen,
} from "../../api/uiSlice";
import { useAppDispatch, useAppSelector } from "../../app/hooks";
import { LAYERS, Layer, isLayerOn, layerId } from "../liberationmap/layers";
import { useHasLiveData } from "../live/useLive";
import Panel from "./Panel";
import { Icon } from "./icons";

const BASEMAPS: Record<Basemap, string> = {
  ImageryClarity: "Imagery Clarity",
  ImageryFirefly: "Imagery Firefly",
  Topographic: "Topographic",
};

export function ToolStrip() {
  const dispatch = useAppDispatch();
  const { tool, layersOpen } = useAppSelector(selectUi);
  return (
    <div className="tool-strip" role="toolbar" aria-label="Map tools">
      <button
        title="Select"
        aria-label="Select"
        aria-pressed={tool === "select"}
        onClick={() => dispatch(toolChosen("select"))}
      >
        <Icon name="pointer" />
      </button>
      <button
        title="Measure distance and bearing. Double click ends a line, Escape stops."
        aria-label="Measure"
        aria-pressed={tool === "ruler"}
        onClick={() =>
          dispatch(toolChosen(tool === "ruler" ? "select" : "ruler"))
        }
      >
        <Icon name="ruler" />
      </button>
      <button
        title="Show or hide the map layers"
        aria-label="Map layers"
        aria-pressed={layersOpen}
        onClick={() => dispatch(layersPanelToggled())}
      >
        <Icon name="layers" />
      </button>
    </div>
  );
}

function LayerSwitch(props: { layer: Layer }) {
  const dispatch = useAppDispatch();
  const isRed = useAppSelector(selectIsRedSide);
  const { layers } = useAppSelector(selectUi);
  const isLive = useHasLiveData();
  const { layer } = props;
  const id = layerId(layer, isLive);
  return (
    <label className="check">
      <input
        type="checkbox"
        checked={isLayerOn(layer, layers, isRed, isLive)}
        onChange={(e) => dispatch(layerSwitched({ id, on: e.target.checked }))}
      />
      {id}
    </label>
  );
}

/** Lets the admin choose whose knowledge of the enemy the map shows. */
function IntelPicture() {
  const overview = useAppSelector(selectOverview);
  const isAdmin = useAppSelector(selectCan("administer"));
  const [setPicture] = useSetIntelPictureMutation();
  if (!isAdmin || !overview?.fog_of_war) {
    return null;
  }
  return (
    <fieldset>
      <legend>Fog of war</legend>
      {[
        { label: "What Blue knows", side: "Blue" as const },
        { label: "What Red knows", side: "Red" as const },
        { label: "Everything", side: null },
      ].map(({ label, side }) => (
        <label key={label} className="check">
          <input
            type="radio"
            name="intel-picture"
            checked={overview.intel_side === side}
            onChange={() => setPicture({ intelPictureRequest: { side } })}
          />
          {label}
        </label>
      ))}
    </fieldset>
  );
}

export function LayersPanel() {
  const dispatch = useAppDispatch();
  const { basemap, layersOpen } = useAppSelector(selectUi);
  const isLive = useHasLiveData();
  if (!layersOpen) {
    return null;
  }
  return (
    <Panel title="Map Layers" icon="layers" className="layers">
      <div className="layer-list">
        <fieldset aria-label="Background">
          {(Object.keys(BASEMAPS) as Basemap[]).map((id) => (
            <label key={id} className="check">
              <input
                type="radio"
                name="basemap"
                checked={basemap === id}
                onChange={() => dispatch(basemapChosen(id))}
              />
              {BASEMAPS[id]}
            </label>
          ))}
        </fieldset>
        <IntelPicture />
        {LAYERS.filter(
          (layer) => !layer.planning && (isLive || !layer.live),
        ).map((layer) => (
          <LayerSwitch key={layer.name} layer={layer} />
        ))}
        <details>
          <summary>Threat and planning zones</summary>
          {LAYERS.filter((layer) => layer.planning).map((layer) => (
            <LayerSwitch key={layer.name} layer={layer} />
          ))}
        </details>
      </div>
    </Panel>
  );
}
