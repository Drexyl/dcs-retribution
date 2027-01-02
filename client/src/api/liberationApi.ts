import { _liberationApi } from "./_liberationApi";
import type { Dispatch } from "@reduxjs/toolkit";

// See https://redux-toolkit.js.org/rtk-query/usage/automated-refetching for an
// explanation of tag behavior.

export enum Tags {
  FLIGHT_PLAN = "FlightPlan",
  // What the windows and pages show. Anything can change it, so all of what is open
  // is fetched again whenever the server says that something changed.
  SCREEN = "Screen",
  DCS_SERVER = "DcsServer",
  LIVE = "Live",
}

const screen = { providesTags: [Tags.SCREEN] };

const LIST_ID = "LIST";

function providesList<R extends { id: string | number }[], T extends string>(
  resultsWithIds: R | undefined,
  tagType: T,
) {
  return resultsWithIds
    ? [
        { type: tagType, id: LIST_ID },
        ...resultsWithIds.map(({ id }) => ({ type: tagType, id })),
      ]
    : [{ type: tagType, id: LIST_ID }];
}

export const liberationApi = _liberationApi.enhanceEndpoints({
  addTagTypes: Object.values(Tags),
  endpoints: {
    // /debug/waypoint-geometries
    getDebugHoldZones: {
      providesTags: (result, error, arg) => [
        { type: Tags.FLIGHT_PLAN, id: arg.flightId },
      ],
    },
    getDebugJoinZones: {
      providesTags: (result, error, arg) => [
        { type: Tags.FLIGHT_PLAN, id: arg.flightId },
      ],
    },
    // /flights/
    getCommitBoundaryForFlight: {
      providesTags: (result, error, arg) => [
        { type: Tags.FLIGHT_PLAN, id: arg.flightId },
      ],
    },
    getFlightById: {
      providesTags: (result, error, arg) => [
        { type: Tags.FLIGHT_PLAN, id: arg.flightId },
      ],
    },
    listFlights: {
      providesTags: (result) => providesList(result, Tags.FLIGHT_PLAN),
    },
    // /planning/
    getPackageEditor: screen,
    getNewFlightOptions: screen,
    getAutoPackageOptions: screen,
    getFlightEditor: screen,
    getFlightOptions: screen,
    getWeaponSettings: screen,
    listKnownPlaces: screen,
    // /bases/ and /sites/
    getBase: screen,
    getSite: screen,
    getSiteOffers: screen,
    // /air-wing/, /factions/, /transfers/ and /reports/
    getAirWing: screen,
    getSquadron: screen,
    getFaction: screen,
    listTransfers: screen,
    getSideReport: screen,
    // /host/
    getStatistics: screen,
    getDebriefing: screen,
    getDetailedDebriefing: screen,
    getDcsServer: { providesTags: [Tags.DCS_SERVER] },
    controlDcsServer: { invalidatesTags: [Tags.DCS_SERVER] },
    installDcsServerHook: { invalidatesTags: [Tags.DCS_SERVER] },
    // Also a screen, so that it is fetched again after a lost connection.
    getLiveMission: {
      providesTags: [Tags.SCREEN, Tags.LIVE],
      // The next time it is wanted may be in another mission.
      keepUnusedDataFor: 0,
      onQueryStarted: async (_, { dispatch, queryFulfilled }) => {
        liveIsOutdated = false;
        try {
          await queryFulfilled;
        } catch {
          // The next event brings another attempt.
        }
        if (liveIsOutdated) {
          dispatch(refreshLive());
        }
      },
    },
    // /waypoints/
    listAllWaypointsForFlight: {
      providesTags: (result, error, arg) => [
        { type: Tags.FLIGHT_PLAN, id: arg.flightId },
      ],
    },
    setWaypointPosition: {
      invalidatesTags: (result, error, arg) => [
        { type: Tags.FLIGHT_PLAN, id: arg.flightId },
      ],
    },
  },
});

export const refreshScreens = () =>
  liberationApi.util.invalidateTags([Tags.SCREEN]);

// Whether something new was announced while the answer was still on its way. Nothing
// else would ask for it, because a query isn't sent again before it is answered.
let liveIsOutdated = false;

export const refreshLive = () => (dispatch: Dispatch) => {
  // Cleared again if this starts a query.
  liveIsOutdated = true;
  dispatch(liberationApi.util.invalidateTags([Tags.LIVE]));
};

export * from "./_liberationApi";
