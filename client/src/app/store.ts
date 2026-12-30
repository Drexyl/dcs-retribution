import { baseApi } from "../api/baseApi";
import campaignReducer from "../api/campaignSlice";
import combatReducer from "../api/combatSlice";
import controlPointsReducer from "../api/controlPointsSlice";
import downedPilotsReducer from "../api/downedPilotsSlice";
import flightsReducer from "../api/flightsSlice";
import frontLinesReducer from "../api/frontLinesSlice";
import iadsNetworkReducer from "../api/iadsNetworkSlice";
import mapReducer from "../api/mapSlice";
import navMeshReducer from "../api/navMeshSlice";
import sessionReducer, { sessionEnded } from "../api/sessionSlice";
import supplyRoutesReducer from "../api/supplyRoutesSlice";
import tgosReducer from "../api/tgosSlice";
import threatZonesReducer from "../api/threatZonesSlice";
import uiReducer from "../api/uiSlice";
import unculledZonesReducer from "../api/unculledZonesSlice";
import mapZonesReducer from "../api/mapZonesSlice";
import {
  Action,
  PreloadedState,
  ThunkAction,
  combineReducers,
  configureStore,
} from "@reduxjs/toolkit";

const appReducer = combineReducers({
  campaign: campaignReducer,
  combat: combatReducer,
  controlPoints: controlPointsReducer,
  downedPilots: downedPilotsReducer,
  flights: flightsReducer,
  frontLines: frontLinesReducer,
  map: mapReducer,
  navmeshes: navMeshReducer,
  session: sessionReducer,
  supplyRoutes: supplyRoutesReducer,
  iadsNetwork: iadsNetworkReducer,
  tgos: tgosReducer,
  threatZones: threatZonesReducer,
  ui: uiReducer,
  [baseApi.reducerPath]: baseApi.reducer,
  unculledZones: unculledZonesReducer,
  mapZones: mapZonesReducer,
});

// Whoever signs in next, perhaps for the other side, must not see what was here.
const rootReducer: typeof appReducer = (state, action) =>
  appReducer(
    state !== undefined && sessionEnded.match(action)
      ? ({ session: state.session } as typeof state)
      : state,
    action
  );

export function setupStore(preloadedState?: PreloadedState<RootState>) {
  return configureStore({
    reducer: rootReducer,
    middleware: (getDefaultMiddleware) =>
      getDefaultMiddleware().concat(baseApi.middleware),
    preloadedState: preloadedState,
  });
}

export type AppStore = ReturnType<typeof setupStore>;
export type AppDispatch = AppStore["dispatch"];
export type RootState = ReturnType<typeof rootReducer>;
export type AppThunk<ReturnType = void> = ThunkAction<
  ReturnType,
  RootState,
  unknown,
  Action<string>
>;
