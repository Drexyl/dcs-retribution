import { baseApi as api } from "./baseApi";
const injectedRtkApi = api.injectEndpoints({
  endpoints: (build) => ({
    getSession: build.query<GetSessionApiResponse, GetSessionApiArg>({
      query: () => ({ url: `/session` }),
    }),
    login: build.mutation<LoginApiResponse, LoginApiArg>({
      query: (queryArg) => ({
        url: `/session/login`,
        method: "POST",
        body: queryArg.loginJs,
      }),
    }),
    redeemDesktopToken: build.mutation<
      RedeemDesktopTokenApiResponse,
      RedeemDesktopTokenApiArg
    >({
      query: (queryArg) => ({
        url: `/session/desktop`,
        method: "POST",
        body: queryArg.desktopTokenJs,
      }),
    }),
    logout: build.mutation<LogoutApiResponse, LogoutApiArg>({
      query: () => ({ url: `/session/logout`, method: "POST" }),
    }),
    viewAs: build.mutation<ViewAsApiResponse, ViewAsApiArg>({
      query: (queryArg) => ({
        url: `/session/view-as`,
        method: "POST",
        body: queryArg.viewAsJs,
      }),
    }),
    listAccounts: build.query<ListAccountsApiResponse, ListAccountsApiArg>({
      query: () => ({ url: `/admin/accounts` }),
    }),
    setAccountPassword: build.mutation<
      SetAccountPasswordApiResponse,
      SetAccountPasswordApiArg
    >({
      query: (queryArg) => ({
        url: `/admin/accounts/${queryArg.accountId}/password`,
        method: "PUT",
        body: queryArg.passwordJs,
      }),
    }),
    disableAccount: build.mutation<
      DisableAccountApiResponse,
      DisableAccountApiArg
    >({
      query: (queryArg) => ({
        url: `/admin/accounts/${queryArg.accountId}/password`,
        method: "DELETE",
      }),
    }),
    getAuditLog: build.query<GetAuditLogApiResponse, GetAuditLogApiArg>({
      query: (queryArg) => ({
        url: `/admin/audit`,
        params: { limit: queryArg.limit },
      }),
    }),
    getNetworkStatus: build.query<
      GetNetworkStatusApiResponse,
      GetNetworkStatusApiArg
    >({
      query: () => ({ url: `/admin/network` }),
    }),
    setNetworkMode: build.mutation<
      SetNetworkModeApiResponse,
      SetNetworkModeApiArg
    >({
      query: (queryArg) => ({
        url: `/admin/network`,
        method: "PUT",
        body: queryArg.networkConfigJs,
      }),
    }),
    getAcmeTerms: build.query<GetAcmeTermsApiResponse, GetAcmeTermsApiArg>({
      query: (queryArg) => ({
        url: `/admin/certificate/terms`,
        params: { staging: queryArg.staging },
      }),
    }),
    requestCertificate: build.mutation<
      RequestCertificateApiResponse,
      RequestCertificateApiArg
    >({
      query: (queryArg) => ({
        url: `/admin/certificate/request`,
        method: "POST",
        body: queryArg.certificateRequestJs,
      }),
    }),
    installCertificate: build.mutation<
      InstallCertificateApiResponse,
      InstallCertificateApiArg
    >({
      query: (queryArg) => ({
        url: `/admin/certificate`,
        method: "PUT",
        body: queryArg.ownCertificateJs,
      }),
    }),
    listAtos: build.query<ListAtosApiResponse, ListAtosApiArg>({
      query: () => ({ url: `/ato/` }),
    }),
    clonePackage: build.mutation<ClonePackageApiResponse, ClonePackageApiArg>({
      query: (queryArg) => ({
        url: `/ato/packages/${queryArg.packageId}/clone`,
        method: "POST",
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    cancelPackage: build.mutation<
      CancelPackageApiResponse,
      CancelPackageApiArg
    >({
      query: (queryArg) => ({
        url: `/ato/packages/${queryArg.packageId}/cancel`,
        method: "POST",
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    cloneFlight: build.mutation<CloneFlightApiResponse, CloneFlightApiArg>({
      query: (queryArg) => ({
        url: `/ato/flights/${queryArg.flightId}/clone`,
        method: "POST",
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    cancelFlight: build.mutation<CancelFlightApiResponse, CancelFlightApiArg>({
      query: (queryArg) => ({
        url: `/ato/flights/${queryArg.flightId}/cancel`,
        method: "POST",
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    listControlPoints: build.query<
      ListControlPointsApiResponse,
      ListControlPointsApiArg
    >({
      query: () => ({ url: `/control-points/` }),
    }),
    getControlPointById: build.query<
      GetControlPointByIdApiResponse,
      GetControlPointByIdApiArg
    >({
      query: (queryArg) => ({ url: `/control-points/${queryArg.cpId}` }),
    }),
    controlPointDestinationInRange: build.query<
      ControlPointDestinationInRangeApiResponse,
      ControlPointDestinationInRangeApiArg
    >({
      query: (queryArg) => ({
        url: `/control-points/${queryArg.cpId}/destination-in-range`,
        params: { lat: queryArg.lat, lng: queryArg.lng },
      }),
    }),
    setControlPointDestination: build.mutation<
      SetControlPointDestinationApiResponse,
      SetControlPointDestinationApiArg
    >({
      query: (queryArg) => ({
        url: `/control-points/${queryArg.cpId}/destination`,
        method: "PUT",
        body: queryArg.leafletPoint,
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    clearControlPointDestination: build.mutation<
      ClearControlPointDestinationApiResponse,
      ClearControlPointDestinationApiArg
    >({
      query: (queryArg) => ({
        url: `/control-points/${queryArg.cpId}/cancel-travel`,
        method: "PUT",
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    getDebugHoldZones: build.query<
      GetDebugHoldZonesApiResponse,
      GetDebugHoldZonesApiArg
    >({
      query: (queryArg) => ({
        url: `/debug/waypoint-geometries/hold/${queryArg.flightId}`,
      }),
    }),
    getDebugJoinZones: build.query<
      GetDebugJoinZonesApiResponse,
      GetDebugJoinZonesApiArg
    >({
      query: (queryArg) => ({
        url: `/debug/waypoint-geometries/join/${queryArg.flightId}`,
      }),
    }),
    listDownedPilots: build.query<
      ListDownedPilotsApiResponse,
      ListDownedPilotsApiArg
    >({
      query: () => ({ url: `/downed-pilots/` }),
    }),
    getDownedPilotById: build.query<
      GetDownedPilotByIdApiResponse,
      GetDownedPilotByIdApiArg
    >({
      query: (queryArg) => ({ url: `/downed-pilots/${queryArg.pilotId}` }),
    }),
    listFlights: build.query<ListFlightsApiResponse, ListFlightsApiArg>({
      query: (queryArg) => ({
        url: `/flights/`,
        params: { with_waypoints: queryArg.withWaypoints },
      }),
    }),
    getFlightById: build.query<GetFlightByIdApiResponse, GetFlightByIdApiArg>({
      query: (queryArg) => ({
        url: `/flights/${queryArg.flightId}`,
        params: { with_waypoints: queryArg.withWaypoints },
      }),
    }),
    getCommitBoundaryForFlight: build.query<
      GetCommitBoundaryForFlightApiResponse,
      GetCommitBoundaryForFlightApiArg
    >({
      query: (queryArg) => ({
        url: `/flights/${queryArg.flightId}/commit-boundary`,
      }),
    }),
    listFrontLines: build.query<
      ListFrontLinesApiResponse,
      ListFrontLinesApiArg
    >({
      query: () => ({ url: `/front-lines/` }),
    }),
    getFrontLineById: build.query<
      GetFrontLineByIdApiResponse,
      GetFrontLineByIdApiArg
    >({
      query: (queryArg) => ({ url: `/front-lines/${queryArg.frontLineId}` }),
    }),
    getGameState: build.query<GetGameStateApiResponse, GetGameStateApiArg>({
      query: () => ({ url: `/game/` }),
    }),
    getIadsNetwork: build.query<
      GetIadsNetworkApiResponse,
      GetIadsNetworkApiArg
    >({
      query: () => ({ url: `/iads-network/` }),
    }),
    getIadsConnectionsForTgo: build.query<
      GetIadsConnectionsForTgoApiResponse,
      GetIadsConnectionsForTgoApiArg
    >({
      query: (queryArg) => ({ url: `/iads-network/for-tgo/${queryArg.tgoId}` }),
    }),
    getTerrainZones: build.query<
      GetTerrainZonesApiResponse,
      GetTerrainZonesApiArg
    >({
      query: () => ({ url: `/map-zones/terrain` }),
    }),
    listUnculledZones: build.query<
      ListUnculledZonesApiResponse,
      ListUnculledZonesApiArg
    >({
      query: () => ({ url: `/map-zones/unculled` }),
    }),
    getThreatZones: build.query<
      GetThreatZonesApiResponse,
      GetThreatZonesApiArg
    >({
      query: () => ({ url: `/map-zones/threats` }),
    }),
    getNavmesh: build.query<GetNavmeshApiResponse, GetNavmeshApiArg>({
      query: (queryArg) => ({
        url: `/navmesh/`,
        params: { for_player: queryArg.forPlayer },
      }),
    }),
    getOverview: build.query<GetOverviewApiResponse, GetOverviewApiArg>({
      query: () => ({ url: `/overview` }),
    }),
    listMessages: build.query<ListMessagesApiResponse, ListMessagesApiArg>({
      query: () => ({ url: `/messages` }),
    }),
    setIntelPicture: build.mutation<
      SetIntelPictureApiResponse,
      SetIntelPictureApiArg
    >({
      query: (queryArg) => ({
        url: `/intel-picture`,
        method: "PUT",
        body: queryArg.intelPictureRequest,
      }),
    }),
    setSideReady: build.mutation<SetSideReadyApiResponse, SetSideReadyApiArg>({
      query: (queryArg) => ({
        url: `/sides/${queryArg.side}/ready`,
        method: "PUT",
        body: queryArg.sideReadyRequest,
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    openNewFrontLinePackageDialog: build.mutation<
      OpenNewFrontLinePackageDialogApiResponse,
      OpenNewFrontLinePackageDialogApiArg
    >({
      query: (queryArg) => ({
        url: `/qt/create-package/front-line/${queryArg.frontLineId}`,
        method: "POST",
      }),
    }),
    openNewTgoPackageDialog: build.mutation<
      OpenNewTgoPackageDialogApiResponse,
      OpenNewTgoPackageDialogApiArg
    >({
      query: (queryArg) => ({
        url: `/qt/create-package/tgo/${queryArg.tgoId}`,
        method: "POST",
      }),
    }),
    openTgoInfoDialog: build.mutation<
      OpenTgoInfoDialogApiResponse,
      OpenTgoInfoDialogApiArg
    >({
      query: (queryArg) => ({
        url: `/qt/info/tgo/${queryArg.tgoId}`,
        method: "POST",
      }),
    }),
    openNewControlPointPackageDialog: build.mutation<
      OpenNewControlPointPackageDialogApiResponse,
      OpenNewControlPointPackageDialogApiArg
    >({
      query: (queryArg) => ({
        url: `/qt/create-package/control-point/${queryArg.cpId}`,
        method: "POST",
      }),
    }),
    openNewDownedPilotPackageDialog: build.mutation<
      OpenNewDownedPilotPackageDialogApiResponse,
      OpenNewDownedPilotPackageDialogApiArg
    >({
      query: (queryArg) => ({
        url: `/qt/create-package/downed-pilot/${queryArg.pilotId}`,
        method: "POST",
      }),
    }),
    selectFlight: build.mutation<SelectFlightApiResponse, SelectFlightApiArg>({
      query: (queryArg) => ({
        url: `/qt/select-flight/${queryArg.flightId}`,
        method: "POST",
      }),
    }),
    openControlPointInfoDialog: build.mutation<
      OpenControlPointInfoDialogApiResponse,
      OpenControlPointInfoDialogApiArg
    >({
      query: (queryArg) => ({
        url: `/qt/info/control-point/${queryArg.cpId}`,
        method: "POST",
      }),
    }),
    getDesktopState: build.query<
      GetDesktopStateApiResponse,
      GetDesktopStateApiArg
    >({
      query: () => ({ url: `/qt/state` }),
    }),
    runDesktopAction: build.mutation<
      RunDesktopActionApiResponse,
      RunDesktopActionApiArg
    >({
      query: (queryArg) => ({
        url: `/qt/actions/${queryArg.action}`,
        method: "POST",
        params: { turn: queryArg.turn },
      }),
    }),
    openEditPackageDialog: build.mutation<
      OpenEditPackageDialogApiResponse,
      OpenEditPackageDialogApiArg
    >({
      query: (queryArg) => ({
        url: `/qt/edit/package/${queryArg.packageId}`,
        method: "POST",
      }),
    }),
    openEditFlightDialog: build.mutation<
      OpenEditFlightDialogApiResponse,
      OpenEditFlightDialogApiArg
    >({
      query: (queryArg) => ({
        url: `/qt/edit/flight/${queryArg.flightId}`,
        method: "POST",
      }),
    }),
    showAto: build.mutation<ShowAtoApiResponse, ShowAtoApiArg>({
      query: (queryArg) => ({
        url: `/qt/ato`,
        method: "PUT",
        body: queryArg.showAtoRequest,
      }),
    }),
    setSimSpeed: build.mutation<SetSimSpeedApiResponse, SetSimSpeedApiArg>({
      query: (queryArg) => ({
        url: `/qt/sim-speed`,
        method: "PUT",
        body: queryArg.simSpeedRequest,
      }),
    }),
    listSupplyRoutes: build.query<
      ListSupplyRoutesApiResponse,
      ListSupplyRoutesApiArg
    >({
      query: () => ({ url: `/supply-routes/` }),
    }),
    listTgos: build.query<ListTgosApiResponse, ListTgosApiArg>({
      query: () => ({ url: `/tgos/` }),
    }),
    getTgoById: build.query<GetTgoByIdApiResponse, GetTgoByIdApiArg>({
      query: (queryArg) => ({ url: `/tgos/${queryArg.tgoId}` }),
    }),
    tgoDestinationInRange: build.query<
      TgoDestinationInRangeApiResponse,
      TgoDestinationInRangeApiArg
    >({
      query: (queryArg) => ({
        url: `/tgos/${queryArg.tgoId}/destination-in-range`,
        params: { lat: queryArg.lat, lng: queryArg.lng },
      }),
    }),
    setTgoDestination: build.mutation<
      SetTgoDestinationApiResponse,
      SetTgoDestinationApiArg
    >({
      query: (queryArg) => ({
        url: `/tgos/${queryArg.tgoId}/destination`,
        method: "PUT",
        body: queryArg.leafletPoint,
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    clearTgoDestination: build.mutation<
      ClearTgoDestinationApiResponse,
      ClearTgoDestinationApiArg
    >({
      query: (queryArg) => ({
        url: `/tgos/${queryArg.tgoId}/cancel-travel`,
        method: "PUT",
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    getAircraftThumbnail: build.query<
      GetAircraftThumbnailApiResponse,
      GetAircraftThumbnailApiArg
    >({
      query: (queryArg) => ({
        url: `/units/aircraft/${queryArg.name}/thumbnail`,
      }),
    }),
    listAllWaypointsForFlight: build.query<
      ListAllWaypointsForFlightApiResponse,
      ListAllWaypointsForFlightApiArg
    >({
      query: (queryArg) => ({ url: `/waypoints/${queryArg.flightId}` }),
    }),
    setWaypointPosition: build.mutation<
      SetWaypointPositionApiResponse,
      SetWaypointPositionApiArg
    >({
      query: (queryArg) => ({
        url: `/waypoints/${queryArg.flightId}/${queryArg.waypointIdx}/position`,
        method: "POST",
        body: queryArg.leafletPoint,
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
  }),
  overrideExisting: false,
});
export { injectedRtkApi as _liberationApi };
export type GetSessionApiResponse =
  /** status 200 Successful Response */ Session | null;
export type GetSessionApiArg = void;
export type LoginApiResponse = /** status 200 Successful Response */ Session;
export type LoginApiArg = {
  loginJs: LoginJs;
};
export type RedeemDesktopTokenApiResponse =
  /** status 200 Successful Response */ Session;
export type RedeemDesktopTokenApiArg = {
  desktopTokenJs: DesktopTokenJs;
};
export type LogoutApiResponse = unknown;
export type LogoutApiArg = void;
export type ViewAsApiResponse = /** status 200 Successful Response */ Session;
export type ViewAsApiArg = {
  viewAsJs: ViewAsJs;
};
export type ListAccountsApiResponse =
  /** status 200 Successful Response */ Account[];
export type ListAccountsApiArg = void;
export type SetAccountPasswordApiResponse =
  /** status 200 Successful Response */ Account[];
export type SetAccountPasswordApiArg = {
  accountId: AccountId;
  passwordJs: PasswordJs;
};
export type DisableAccountApiResponse =
  /** status 200 Successful Response */ Account[];
export type DisableAccountApiArg = {
  accountId: AccountId;
};
export type GetAuditLogApiResponse =
  /** status 200 Successful Response */ AuditEntry[];
export type GetAuditLogApiArg = {
  limit?: number;
};
export type GetNetworkStatusApiResponse =
  /** status 200 Successful Response */ NetworkStatus;
export type GetNetworkStatusApiArg = void;
export type SetNetworkModeApiResponse =
  /** status 200 Successful Response */ NetworkStatus;
export type SetNetworkModeApiArg = {
  networkConfigJs: NetworkConfigJs;
};
export type GetAcmeTermsApiResponse =
  /** status 200 Successful Response */ TermsJs;
export type GetAcmeTermsApiArg = {
  staging?: boolean;
};
export type RequestCertificateApiResponse =
  /** status 202 Successful Response */ NetworkStatus;
export type RequestCertificateApiArg = {
  certificateRequestJs: CertificateRequestJs;
};
export type InstallCertificateApiResponse =
  /** status 200 Successful Response */ NetworkStatus;
export type InstallCertificateApiArg = {
  ownCertificateJs: OwnCertificateJs;
};
export type ListAtosApiResponse = /** status 200 Successful Response */ Ato[];
export type ListAtosApiArg = void;
export type ClonePackageApiResponse =
  /** status 200 Successful Response */ Cloned;
export type ClonePackageApiArg = {
  packageId: string;
  "if-match"?: string;
};
export type CancelPackageApiResponse =
  /** status 204 Successful Response */ void;
export type CancelPackageApiArg = {
  packageId: string;
  "if-match"?: string;
};
export type CloneFlightApiResponse =
  /** status 200 Successful Response */ Cloned;
export type CloneFlightApiArg = {
  flightId: string;
  "if-match"?: string;
};
export type CancelFlightApiResponse =
  /** status 204 Successful Response */ void;
export type CancelFlightApiArg = {
  flightId: string;
  "if-match"?: string;
};
export type ListControlPointsApiResponse =
  /** status 200 Successful Response */ ControlPoint[];
export type ListControlPointsApiArg = void;
export type GetControlPointByIdApiResponse =
  /** status 200 Successful Response */ ControlPoint;
export type GetControlPointByIdApiArg = {
  cpId: string;
};
export type ControlPointDestinationInRangeApiResponse =
  /** status 200 Successful Response */ boolean;
export type ControlPointDestinationInRangeApiArg = {
  cpId: string;
  lat: number;
  lng: number;
};
export type SetControlPointDestinationApiResponse =
  /** status 204 Successful Response */ void;
export type SetControlPointDestinationApiArg = {
  cpId: string;
  "if-match"?: string;
  leafletPoint: LatLng;
};
export type ClearControlPointDestinationApiResponse =
  /** status 204 Successful Response */ void;
export type ClearControlPointDestinationApiArg = {
  cpId: string;
  "if-match"?: string;
};
export type GetDebugHoldZonesApiResponse =
  /** status 200 Successful Response */ HoldZones;
export type GetDebugHoldZonesApiArg = {
  flightId: string;
};
export type GetDebugJoinZonesApiResponse =
  /** status 200 Successful Response */ JoinZones;
export type GetDebugJoinZonesApiArg = {
  flightId: string;
};
export type ListDownedPilotsApiResponse =
  /** status 200 Successful Response */ DownedPilot[];
export type ListDownedPilotsApiArg = void;
export type GetDownedPilotByIdApiResponse =
  /** status 200 Successful Response */ DownedPilot;
export type GetDownedPilotByIdApiArg = {
  pilotId: string;
};
export type ListFlightsApiResponse =
  /** status 200 Successful Response */ Flight[];
export type ListFlightsApiArg = {
  withWaypoints?: boolean;
};
export type GetFlightByIdApiResponse =
  /** status 200 Successful Response */ Flight;
export type GetFlightByIdApiArg = {
  flightId: string;
  withWaypoints?: boolean;
};
export type GetCommitBoundaryForFlightApiResponse =
  /** status 200 Successful Response */ LatLng[][];
export type GetCommitBoundaryForFlightApiArg = {
  flightId: string;
};
export type ListFrontLinesApiResponse =
  /** status 200 Successful Response */ FrontLine[];
export type ListFrontLinesApiArg = void;
export type GetFrontLineByIdApiResponse =
  /** status 200 Successful Response */ FrontLine;
export type GetFrontLineByIdApiArg = {
  frontLineId: string;
};
export type GetGameStateApiResponse =
  /** status 200 Successful Response */ Game | null;
export type GetGameStateApiArg = void;
export type GetIadsNetworkApiResponse =
  /** status 200 Successful Response */ IadsNetwork;
export type GetIadsNetworkApiArg = void;
export type GetIadsConnectionsForTgoApiResponse =
  /** status 200 Successful Response */ IadsConnection[];
export type GetIadsConnectionsForTgoApiArg = {
  tgoId: string;
};
export type GetTerrainZonesApiResponse =
  /** status 200 Successful Response */ MapZones;
export type GetTerrainZonesApiArg = void;
export type ListUnculledZonesApiResponse =
  /** status 200 Successful Response */ UnculledZone[];
export type ListUnculledZonesApiArg = void;
export type GetThreatZonesApiResponse =
  /** status 200 Successful Response */ ThreatZoneContainer;
export type GetThreatZonesApiArg = void;
export type GetNavmeshApiResponse =
  /** status 200 Successful Response */ NavMesh;
export type GetNavmeshApiArg = {
  forPlayer: Player;
};
export type GetOverviewApiResponse =
  /** status 200 Successful Response */ Overview | null;
export type GetOverviewApiArg = void;
export type ListMessagesApiResponse =
  /** status 200 Successful Response */ Message[];
export type ListMessagesApiArg = void;
export type SetIntelPictureApiResponse =
  /** status 204 Successful Response */ void;
export type SetIntelPictureApiArg = {
  intelPictureRequest: IntelPictureRequest;
};
export type SetSideReadyApiResponse =
  /** status 204 Successful Response */ void;
export type SetSideReadyApiArg = {
  side: Player;
  "if-match"?: string;
  sideReadyRequest: SideReadyRequest;
};
export type OpenNewFrontLinePackageDialogApiResponse =
  /** status 200 Successful Response */ any;
export type OpenNewFrontLinePackageDialogApiArg = {
  frontLineId: string;
};
export type OpenNewTgoPackageDialogApiResponse =
  /** status 200 Successful Response */ any;
export type OpenNewTgoPackageDialogApiArg = {
  tgoId: string;
};
export type OpenTgoInfoDialogApiResponse =
  /** status 200 Successful Response */ any;
export type OpenTgoInfoDialogApiArg = {
  tgoId: string;
};
export type OpenNewControlPointPackageDialogApiResponse =
  /** status 200 Successful Response */ any;
export type OpenNewControlPointPackageDialogApiArg = {
  cpId: string;
};
export type OpenNewDownedPilotPackageDialogApiResponse =
  /** status 200 Successful Response */ any;
export type OpenNewDownedPilotPackageDialogApiArg = {
  pilotId: string;
};
export type SelectFlightApiResponse = /** status 200 Successful Response */ any;
export type SelectFlightApiArg = {
  flightId: string;
};
export type OpenControlPointInfoDialogApiResponse =
  /** status 200 Successful Response */ any;
export type OpenControlPointInfoDialogApiArg = {
  cpId: string;
};
export type GetDesktopStateApiResponse =
  /** status 200 Successful Response */ DesktopState;
export type GetDesktopStateApiArg = void;
export type RunDesktopActionApiResponse =
  /** status 200 Successful Response */ any;
export type RunDesktopActionApiArg = {
  action: DesktopAction;
  turn?: number | null;
};
export type OpenEditPackageDialogApiResponse =
  /** status 200 Successful Response */ any;
export type OpenEditPackageDialogApiArg = {
  packageId: string;
};
export type OpenEditFlightDialogApiResponse =
  /** status 200 Successful Response */ any;
export type OpenEditFlightDialogApiArg = {
  flightId: string;
};
export type ShowAtoApiResponse = /** status 200 Successful Response */ any;
export type ShowAtoApiArg = {
  showAtoRequest: ShowAtoRequest;
};
export type SetSimSpeedApiResponse = /** status 200 Successful Response */ any;
export type SetSimSpeedApiArg = {
  simSpeedRequest: SimSpeedRequest;
};
export type ListSupplyRoutesApiResponse =
  /** status 200 Successful Response */ SupplyRoute[];
export type ListSupplyRoutesApiArg = void;
export type ListTgosApiResponse = /** status 200 Successful Response */ Tgo[];
export type ListTgosApiArg = void;
export type GetTgoByIdApiResponse = /** status 200 Successful Response */ Tgo;
export type GetTgoByIdApiArg = {
  tgoId: string;
};
export type TgoDestinationInRangeApiResponse =
  /** status 200 Successful Response */ boolean;
export type TgoDestinationInRangeApiArg = {
  tgoId: string;
  lat: number;
  lng: number;
};
export type SetTgoDestinationApiResponse =
  /** status 204 Successful Response */ void;
export type SetTgoDestinationApiArg = {
  tgoId: string;
  "if-match"?: string;
  leafletPoint: LatLng;
};
export type ClearTgoDestinationApiResponse =
  /** status 204 Successful Response */ void;
export type ClearTgoDestinationApiArg = {
  tgoId: string;
  "if-match"?: string;
};
export type GetAircraftThumbnailApiResponse =
  /** status 200 Successful Response */ void;
export type GetAircraftThumbnailApiArg = {
  name: string;
};
export type ListAllWaypointsForFlightApiResponse =
  /** status 200 Successful Response */ Waypoint[];
export type ListAllWaypointsForFlightApiArg = {
  flightId: string;
};
export type SetWaypointPositionApiResponse =
  /** status 204 Successful Response */ void;
export type SetWaypointPositionApiArg = {
  flightId: string;
  waypointIdx: number;
  "if-match"?: string;
  leafletPoint: LatLng;
};
export type AccountId =
  | "admin"
  | "blue-commander"
  | "blue-general"
  | "blue-officer"
  | "red-commander"
  | "red-general"
  | "red-officer";
export type Role = "admin" | "commander" | "general" | "officer";
export type Permission =
  | "view"
  | "plan_missions"
  | "command_side"
  | "mark_ready"
  | "administer";
export type Session = {
  account: AccountId;
  role: Role;
  side: string | null;
  permissions: Permission[];
  desktop: boolean;
  viewing_as: AccountId | null;
};
export type ValidationError = {
  loc: (string | number)[];
  msg: string;
  type: string;
};
export type HttpValidationError = {
  detail?: ValidationError[];
};
export type LoginJs = {
  account: string;
  password: string;
};
export type DesktopTokenJs = {
  token: string;
};
export type ViewAsJs = {
  account: AccountId | null;
};
export type Account = {
  id: AccountId;
  enabled: boolean;
  internet_ok: boolean;
};
export type PasswordJs = {
  password: string;
};
export type AuditEntry = {
  time: string;
  action: string;
  account: string;
  address: string;
  ok: boolean;
  detail: string;
};
export type NetworkMode = "local" | "lan" | "internet";
export type Certificate = {
  domains: string[];
  issuer: string;
  expires: string;
  expired: boolean;
  automatic: boolean;
  staging: boolean;
};
export type NetworkStatus = {
  mode: NetworkMode;
  active: NetworkMode;
  changing: boolean;
  error: string | null;
  urls: string[];
  lan_port: number;
  internet_port: number;
  domain: string | null;
  certificate: Certificate | null;
  certificate_requesting: boolean;
  certificate_error: string | null;
};
export type NetworkConfigJs = {
  mode: NetworkMode;
  lan_port: number;
  internet_port: number;
  domain?: string | null;
};
export type TermsJs = {
  url: string;
};
export type CertificateRequestJs = {
  domain: string;
  staging: boolean;
  accept_terms: boolean;
};
export type OwnCertificateJs = {
  certificate_pem: string;
  private_key_pem: string;
};
export type Player = "Neutral" | "Blue" | "Red";
export type AtoFlight = {
  id: string;
  revision: string;
  description: string;
  departure: string;
  arrival: string | null;
  status: string;
  cancelable: boolean;
  player_slots: number;
  missing_pilots: number;
  thumbnail: string | null;
};
export type AtoPackage = {
  id: string;
  revision: string;
  description: string;
  time_over_target: string;
  flights: AtoFlight[];
};
export type Ato = {
  side: Player;
  packages: AtoPackage[];
};
export type Cloned = {
  package_id: string;
  flight_id: string | null;
};
export type LatLng = {
  lat: number;
  lng: number;
};
export type ControlPoint = {
  id: string;
  name: string;
  blue: boolean;
  position: LatLng;
  mobile: boolean;
  destination: LatLng | null;
  sidc: string;
  revision: string;
  area_radius: number;
};
export type HoldZones = {
  homeBubble: LatLng[][];
  targetBubble: LatLng[][];
  joinBubble: LatLng[][];
  excludedZones: LatLng[][][];
  permissibleZones: LatLng[][][];
  preferredLines: LatLng[][];
};
export type JoinZones = {
  homeBubble: LatLng[][];
  targetBubble: LatLng[][];
  ipBubble: LatLng[][];
  excludedZones: LatLng[][][];
  permissibleZones: LatLng[][][];
  preferredLines: LatLng[][];
};
export type DownedPilot = {
  id: string;
  name: string;
  squadron: string;
  aircraft: string;
  blue: boolean;
  position: LatLng;
  turns_remaining: number;
  sidc: string;
};
export type Waypoint = {
  name: string;
  position: LatLng;
  altitude_ft: number;
  altitude_reference: string;
  is_movable: boolean;
  should_mark: boolean;
  include_in_path: boolean;
  timing: string;
};
export type Flight = {
  id: string;
  blue: boolean;
  position: LatLng | null;
  sidc: string;
  waypoints: Waypoint[] | null;
  revision: string;
};
export type FrontLine = {
  id: string;
  extents: LatLng[];
};
export type AggregateGroundUnitEntry = {
  unit_type: string;
  display_name: string;
  count: number;
};
export type Intel = {
  level: number;
  label: string;
  source: string;
  age_turns: number;
  area_radius: number;
};
export type Tgo = {
  id: string;
  name: string;
  control_point_name: string;
  category: string;
  blue: boolean;
  position: LatLng;
  units: string[];
  reserve_units: string[];
  expected_inventory: AggregateGroundUnitEntry[] | null;
  unrendered_reserve: AggregateGroundUnitEntry[] | null;
  in_transit_units: AggregateGroundUnitEntry[] | null;
  inbound_units: AggregateGroundUnitEntry[] | null;
  threat_ranges: number[];
  detection_ranges: number[];
  dead: boolean;
  sidc: string;
  task: [string, string] | null;
  mobile: boolean;
  destination: LatLng | null;
  revision: string;
  intel: Intel | null;
};
export type SupplyRoute = {
  id: string;
  points: LatLng[];
  front_active: boolean;
  is_sea: boolean;
  blue: boolean;
  active_transports: string[];
};
export type IadsConnection = {
  id: string;
  points: LatLng[];
  node: string;
  connected: string;
  active: boolean;
  blue: boolean;
  is_power: boolean;
};
export type IadsNetwork = {
  advanced: boolean;
  connections: IadsConnection[];
};
export type ThreatZones = {
  full: LatLng[][][];
  aircraft: LatLng[][][];
  air_defenses: LatLng[][][];
  radar_sams: LatLng[][][];
};
export type ThreatZoneContainer = {
  blue: ThreatZones;
  red: ThreatZones;
};
export type NavMeshPoly = {
  poly: LatLng[][];
  threatened: boolean;
};
export type NavMesh = {
  polys: NavMeshPoly[];
};
export type NavMeshes = {
  blue: NavMesh;
  red: NavMesh;
};
export type UnculledZone = {
  position: LatLng;
  radius: number;
};
export type MapZones = {
  inclusion: LatLng[][][];
  exclusion: LatLng[][][];
  sea: LatLng[][][];
};
export type Game = {
  control_points: ControlPoint[];
  tgos: Tgo[];
  downed_pilots: DownedPilot[];
  supply_routes: SupplyRoute[];
  front_lines: FrontLine[];
  flights: Flight[];
  iads_network: IadsNetwork;
  threat_zones: ThreatZoneContainer;
  navmeshes: NavMeshes;
  map_center: LatLng | null;
  unculled_zones: UnculledZone[];
  map_zones: MapZones;
};
export type Wind = {
  level: string;
  knots: number;
  direction: number;
};
export type Weather = {
  clouds: string;
  rain: string;
  fog: string;
  icon: string;
  cloud_base_m: number | null;
  winds: Wind[];
};
export type SideReady = {
  side: Player;
  ready: boolean;
};
export type Overview = {
  campaign: string | null;
  side: Player;
  player_faction: string;
  enemy_faction: string;
  turn: number;
  time: string;
  time_of_day: string;
  weather: Weather;
  budget: number;
  income: number;
  air_superiority: string;
  front_line: string;
  economy: string;
  ready: SideReady[];
  in_mission: boolean;
  fog_of_war: boolean;
  intel_side: Player | null;
  message_count: number;
};
export type Message = {
  title: string;
  text: string;
  turn: number;
  time: string | null;
};
export type IntelPictureRequest = {
  side: Player | null;
};
export type SideReadyRequest = {
  ready: boolean;
};
export type DesktopState = {
  show_sim_speed: boolean;
  sim_speed: number;
  sim_speeds: number[];
};
export type DesktopAction =
  | "new_game"
  | "open"
  | "save"
  | "save_as"
  | "preferences"
  | "import_layouts"
  | "settings"
  | "stats"
  | "notes"
  | "logs"
  | "about"
  | "exit"
  | "generate_pretense"
  | "conditions"
  | "finances"
  | "intel"
  | "air_wing"
  | "transfers"
  | "pass_turn"
  | "take_off";
export type ShowAtoRequest = {
  side: Player;
};
export type SimSpeedRequest = {
  speed: number;
};
export const {
  useGetSessionQuery,
  useLoginMutation,
  useRedeemDesktopTokenMutation,
  useLogoutMutation,
  useViewAsMutation,
  useListAccountsQuery,
  useSetAccountPasswordMutation,
  useDisableAccountMutation,
  useGetAuditLogQuery,
  useGetNetworkStatusQuery,
  useSetNetworkModeMutation,
  useGetAcmeTermsQuery,
  useRequestCertificateMutation,
  useInstallCertificateMutation,
  useListAtosQuery,
  useClonePackageMutation,
  useCancelPackageMutation,
  useCloneFlightMutation,
  useCancelFlightMutation,
  useListControlPointsQuery,
  useGetControlPointByIdQuery,
  useControlPointDestinationInRangeQuery,
  useSetControlPointDestinationMutation,
  useClearControlPointDestinationMutation,
  useGetDebugHoldZonesQuery,
  useGetDebugJoinZonesQuery,
  useListDownedPilotsQuery,
  useGetDownedPilotByIdQuery,
  useListFlightsQuery,
  useGetFlightByIdQuery,
  useGetCommitBoundaryForFlightQuery,
  useListFrontLinesQuery,
  useGetFrontLineByIdQuery,
  useGetGameStateQuery,
  useGetIadsNetworkQuery,
  useGetIadsConnectionsForTgoQuery,
  useGetTerrainZonesQuery,
  useListUnculledZonesQuery,
  useGetThreatZonesQuery,
  useGetNavmeshQuery,
  useGetOverviewQuery,
  useListMessagesQuery,
  useSetIntelPictureMutation,
  useSetSideReadyMutation,
  useOpenNewFrontLinePackageDialogMutation,
  useOpenNewTgoPackageDialogMutation,
  useOpenTgoInfoDialogMutation,
  useOpenNewControlPointPackageDialogMutation,
  useOpenNewDownedPilotPackageDialogMutation,
  useSelectFlightMutation,
  useOpenControlPointInfoDialogMutation,
  useGetDesktopStateQuery,
  useRunDesktopActionMutation,
  useOpenEditPackageDialogMutation,
  useOpenEditFlightDialogMutation,
  useShowAtoMutation,
  useSetSimSpeedMutation,
  useListSupplyRoutesQuery,
  useListTgosQuery,
  useGetTgoByIdQuery,
  useTgoDestinationInRangeQuery,
  useSetTgoDestinationMutation,
  useClearTgoDestinationMutation,
  useGetAircraftThumbnailQuery,
  useListAllWaypointsForFlightQuery,
  useSetWaypointPositionMutation,
} = injectedRtkApi;
