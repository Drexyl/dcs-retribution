import type { RootState } from "../app/store";
import { gameUnloaded } from "./actions";
import type { MissionPhase } from "./_liberationApi";
import { hostLoaded } from "./campaignSlice";
import { PayloadAction, createSlice } from "@reduxjs/toolkit";

export type Page = "mission" | "packages" | "intel" | "assets" | "settings";
export type AssetsTab =
  "squadrons" | "airframes" | "transfers" | "finances" | "faction";
export type MapTool = "select" | "ruler";
export type Basemap = "ImageryClarity" | "ImageryFirefly" | "Topographic";

/** A window that isn't about one particular thing. */
export type PlainScreen =
  | "open"
  | "save-as"
  | "settings"
  | "conditions"
  | "notes"
  | "statistics"
  | "logs"
  | "about"
  | "preferences"
  | "debriefing"
  | "detailed-debriefing"
  | "mission";

/** Something opened in a window over the map. */
export type Screen =
  | { kind: PlainScreen }
  | { kind: "package"; id: string; isNew?: boolean }
  | { kind: "flight" | "base" | "tgo" | "squadron"; id: string };

interface UiState {
  // The latest one is on top of the others.
  screens: Screen[];

  page: Page;
  assetsTab: AssetsTab;
  // The admin's "Show/Plan OPFOR's ATO". Nobody else is sent both sides' packages.
  showOpfor: boolean;
  selectedPackage: string | null;
  tool: MapTool;
  basemap: Basemap;
  layersOpen: boolean;
  // Only the layers that somebody switched. The rest follow their defaults, which
  // depend on the viewer's side.
  layers: Record<string, boolean>;
  // Whether the map should show the mission being flown.
  live: boolean;
}

const initialState: UiState = {
  screens: [],
  page: "mission",
  assetsTab: "squadrons",
  showOpfor: false,
  selectedPackage: null,
  tool: "select",
  basemap: "ImageryClarity",
  layersOpen: true,
  layers: {},
  live: false,
};

/** False while the mission is only made, and when its results were accepted. */
export const isFlown = (phase: MissionPhase | undefined) =>
  phase === "flying" || phase === "over";

const uiSlice = createSlice({
  name: "ui",
  initialState,
  reducers: {
    pageOpened(state, action: PayloadAction<Page>) {
      state.page = action.payload;
    },
    // Opens the page if it isn't open yet.
    assetsOpened(state, action: PayloadAction<AssetsTab>) {
      state.page = "assets";
      state.assetsTab = action.payload;
    },
    opforShown(state, action: PayloadAction<boolean>) {
      state.showOpfor = action.payload;
    },
    packageSelected(state, action: PayloadAction<string | null>) {
      state.selectedPackage = action.payload;
    },
    toolChosen(state, action: PayloadAction<MapTool>) {
      state.tool = action.payload;
    },
    basemapChosen(state, action: PayloadAction<Basemap>) {
      state.basemap = action.payload;
    },
    layersPanelToggled(state) {
      state.layersOpen = !state.layersOpen;
    },
    layerSwitched(state, action: PayloadAction<{ id: string; on: boolean }>) {
      state.layers[action.payload.id] = action.payload.on;
    },
    screenOpened(state, action: PayloadAction<Screen>) {
      const opened = action.payload;
      // There is only one of the others, so opening it again brings it to the top.
      if (!("id" in opened)) {
        state.screens = state.screens.filter((s) => s.kind !== opened.kind);
      }
      // The debriefing takes the place of the mission that was accepted.
      if (opened.kind === "debriefing") {
        state.screens = state.screens.filter((s) => s.kind !== "mission");
      }
      state.screens.push(opened);
    },
    // Nothing may lie over the map any more.
    liveMapOpened(state) {
      state.live = true;
      state.page = "mission";
      state.screens = [];
    },
    liveMapClosed(state) {
      state.live = false;
    },
    screenClosed(state) {
      state.screens.pop();
    },
    // For something that took the place of what was shown.
    screenReplaced(state, action: PayloadAction<{ from: string; to: Screen }>) {
      state.screens = state.screens.map((screen) =>
        "id" in screen && screen.id === action.payload.from
          ? action.payload.to
          : screen,
      );
    },
  },
  extraReducers: (builder) => {
    builder.addCase(gameUnloaded, (state) => {
      // The last mission can end the campaign, and its results are still there.
      state.screens = state.screens.filter((s) =>
        ["debriefing", "detailed-debriefing"].includes(s.kind),
      );
      state.selectedPackage = null;
      state.live = false;
    });
    builder.addCase(hostLoaded, (state, action) => {
      // The next mission starts with the plan again.
      if (!isFlown(action.payload.phase)) {
        state.live = false;
      }
    });
  },
});

export const {
  pageOpened,
  assetsOpened,
  opforShown,
  packageSelected,
  toolChosen,
  basemapChosen,
  layersPanelToggled,
  layerSwitched,
  liveMapOpened,
  liveMapClosed,
  screenOpened,
  screenClosed,
  screenReplaced,
} = uiSlice.actions;

export const selectScreens = (state: RootState) => state.ui.screens;

export const selectUi = (state: RootState) => state.ui;

export default uiSlice.reducer;
