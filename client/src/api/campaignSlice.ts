import type { RootState } from "../app/store";
import { gameUnloaded } from "./actions";
import type {
  Ato,
  AtoFlight,
  AtoPackage,
  DesktopState,
  Message,
  Overview,
  Player,
} from "./_liberationApi";
import { PayloadAction, createSelector, createSlice } from "@reduxjs/toolkit";

// Everything the panels around the map show. PanelFeed keeps it up to date.
interface CampaignState {
  // Null when no campaign is open.
  overview: Overview | null;
  // False until the server has said whether a campaign is open.
  loaded: boolean;
  atos: Ato[];
  messages: Message[];
  // Only in the app's own window.
  desktop: DesktopState | null;
  connected: boolean;
}

const initialState: CampaignState = {
  overview: null,
  loaded: false,
  atos: [],
  messages: [],
  desktop: null,
  connected: false,
};

const campaignSlice = createSlice({
  name: "campaign",
  initialState,
  reducers: {
    overviewLoaded(state, action: PayloadAction<Overview | null>) {
      state.overview = action.payload;
      state.loaded = true;
    },
    atosLoaded(state, action: PayloadAction<Ato[]>) {
      state.atos = action.payload;
    },
    messagesLoaded(state, action: PayloadAction<Message[]>) {
      state.messages = action.payload;
    },
    desktopStateLoaded(state, action: PayloadAction<DesktopState>) {
      state.desktop = action.payload;
    },
    connectionChanged(state, action: PayloadAction<boolean>) {
      state.connected = action.payload;
    },
  },
  extraReducers: (builder) => {
    builder.addCase(gameUnloaded, (state) => {
      state.overview = null;
      state.loaded = true;
      state.atos = [];
      state.messages = [];
    });
  },
});

export const {
  overviewLoaded,
  atosLoaded,
  messagesLoaded,
  desktopStateLoaded,
  connectionChanged,
} = campaignSlice.actions;

export const selectOverview = (state: RootState) => state.campaign.overview;
export const selectCampaignChecked = (state: RootState) =>
  state.campaign.loaded;
export const selectMessages = (state: RootState) => state.campaign.messages;
export const selectDesktopState = (state: RootState) => state.campaign.desktop;
export const selectConnected = (state: RootState) => state.campaign.connected;

const NO_PACKAGES: AtoPackage[] = [];

export const selectPackages = (side: Player) => (state: RootState) =>
  state.campaign.atos.find((ato) => ato.side === side)?.packages ?? NO_PACKAGES;

// The side whose packages are listed: the viewer's own, unless the admin asked for
// the other one.
export const selectShownSide = (state: RootState): Player =>
  state.ui.showOpfor ? "Red" : (state.campaign.overview?.side ?? "Blue");

export interface Selection {
  package: AtoPackage | null;
  flight: AtoFlight | null;
}

/**
 * What is selected in the lists.
 *
 * The map only knows about flights, so the package is the one holding the selected
 * flight. A package chosen by itself matters only when it has no flights.
 */
export const selectSelection = createSelector(
  (state: RootState) => selectPackages(selectShownSide(state))(state),
  (state: RootState) => state.flights.selected,
  (state: RootState) => state.ui.selectedPackage,
  (packages, flightId, packageId): Selection => {
    for (const found of packages) {
      const flight = found.flights.find((f) => f.id === flightId);
      if (flight) {
        return { package: found, flight };
      }
    }
    return {
      package: packages.find((p) => p.id === packageId) ?? null,
      flight: null,
    };
  },
);

export default campaignSlice.reducer;
