import type { RootState } from "../app/store";
import { gameUnloaded } from "./actions";
import { PayloadAction, createSlice } from "@reduxjs/toolkit";

export type Page = "mission" | "packages" | "intel" | "assets" | "settings";
export type MapTool = "select" | "ruler";
export type Basemap = "ImageryClarity" | "ImageryFirefly" | "Topographic";

interface UiState {
  page: Page;
  // The admin's "Show/Plan OPFOR's ATO". Nobody else is sent both sides' packages.
  showOpfor: boolean;
  selectedPackage: string | null;
  tool: MapTool;
  basemap: Basemap;
  layersOpen: boolean;
  // Only the layers that somebody switched. The rest follow their defaults, which
  // depend on the viewer's side.
  layers: Record<string, boolean>;
}

const initialState: UiState = {
  page: "mission",
  showOpfor: false,
  selectedPackage: null,
  tool: "select",
  basemap: "ImageryClarity",
  layersOpen: true,
  layers: {},
};

const uiSlice = createSlice({
  name: "ui",
  initialState,
  reducers: {
    pageOpened(state, action: PayloadAction<Page>) {
      state.page = action.payload;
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
  },
  extraReducers: (builder) => {
    builder.addCase(gameUnloaded, (state) => {
      state.selectedPackage = null;
    });
  },
});

export const {
  pageOpened,
  opforShown,
  packageSelected,
  toolChosen,
  basemapChosen,
  layersPanelToggled,
  layerSwitched,
} = uiSlice.actions;

export const selectUi = (state: RootState) => state.ui;

export default uiSlice.reducer;
