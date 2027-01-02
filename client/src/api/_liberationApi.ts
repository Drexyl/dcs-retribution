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
    getAirWing: build.query<GetAirWingApiResponse, GetAirWingApiArg>({
      query: (queryArg) => ({
        url: `/air-wing/`,
        params: { side: queryArg.side },
      }),
    }),
    getSquadron: build.query<GetSquadronApiResponse, GetSquadronApiArg>({
      query: (queryArg) => ({
        url: `/air-wing/squadrons/${queryArg.squadronId}`,
      }),
    }),
    editSquadron: build.mutation<EditSquadronApiResponse, EditSquadronApiArg>({
      query: (queryArg) => ({
        url: `/air-wing/squadrons/${queryArg.squadronId}`,
        method: "PATCH",
        body: queryArg.squadronEditRequest,
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    editPilot: build.mutation<EditPilotApiResponse, EditPilotApiArg>({
      query: (queryArg) => ({
        url: `/air-wing/squadrons/${queryArg.squadronId}/pilots/${queryArg.pilot}`,
        method: "PATCH",
        body: queryArg.pilotEditRequest,
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    moveSquadron: build.mutation<MoveSquadronApiResponse, MoveSquadronApiArg>({
      query: (queryArg) => ({
        url: `/air-wing/squadrons/${queryArg.squadronId}/destination`,
        method: "PUT",
        body: queryArg.moveSquadronRequest,
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    getAirWingSetup: build.query<
      GetAirWingSetupApiResponse,
      GetAirWingSetupApiArg
    >({
      query: (queryArg) => ({
        url: `/air-wing/setup`,
        params: { side: queryArg.side },
      }),
    }),
    configureAirWing: build.mutation<
      ConfigureAirWingApiResponse,
      ConfigureAirWingApiArg
    >({
      query: (queryArg) => ({
        url: `/air-wing/setup`,
        method: "PUT",
        body: queryArg.configureAirWingRequest,
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    listAirWingFiles: build.query<
      ListAirWingFilesApiResponse,
      ListAirWingFilesApiArg
    >({
      query: () => ({ url: `/air-wing/files` }),
    }),
    saveAirWing: build.mutation<SaveAirWingApiResponse, SaveAirWingApiArg>({
      query: (queryArg) => ({
        url: `/air-wing/files`,
        method: "POST",
        body: queryArg.saveAirWingRequest,
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    loadAirWing: build.mutation<LoadAirWingApiResponse, LoadAirWingApiArg>({
      query: (queryArg) => ({
        url: `/air-wing/files/${queryArg.name}/load`,
        method: "POST",
        headers: { "if-match": queryArg["if-match"] },
        params: { side: queryArg.side },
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
    getBase: build.query<GetBaseApiResponse, GetBaseApiArg>({
      query: (queryArg) => ({ url: `/bases/${queryArg.cpId}` }),
    }),
    tradeAircraft: build.mutation<
      TradeAircraftApiResponse,
      TradeAircraftApiArg
    >({
      query: (queryArg) => ({
        url: `/bases/${queryArg.cpId}/squadrons/${queryArg.squadronId}/trade`,
        method: "POST",
        body: queryArg.tradeRequest,
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    tradeGroundUnits: build.mutation<
      TradeGroundUnitsApiResponse,
      TradeGroundUnitsApiArg
    >({
      query: (queryArg) => ({
        url: `/bases/${queryArg.cpId}/ground-units/trade`,
        method: "POST",
        body: queryArg.groundUnitTradeRequest,
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    repairRunway: build.mutation<RepairRunwayApiResponse, RepairRunwayApiArg>({
      query: (queryArg) => ({
        url: `/bases/${queryArg.cpId}/repair-runway`,
        method: "POST",
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    editBaseComms: build.mutation<
      EditBaseCommsApiResponse,
      EditBaseCommsApiArg
    >({
      query: (queryArg) => ({
        url: `/bases/${queryArg.cpId}/comms`,
        method: "PATCH",
        body: queryArg.baseCommsRequest,
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    setStance: build.mutation<SetStanceApiResponse, SetStanceApiArg>({
      query: (queryArg) => ({
        url: `/bases/${queryArg.cpId}/stance`,
        method: "PUT",
        body: queryArg.stanceRequest,
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    orderTransfer: build.mutation<
      OrderTransferApiResponse,
      OrderTransferApiArg
    >({
      query: (queryArg) => ({
        url: `/bases/${queryArg.cpId}/transfers`,
        method: "POST",
        body: queryArg.transferRequest,
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    sendSupplies: build.mutation<SendSuppliesApiResponse, SendSuppliesApiArg>({
      query: (queryArg) => ({
        url: `/bases/${queryArg.cpId}/supplies`,
        method: "POST",
        body: queryArg.suppliesRequest,
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    cheatRunway: build.mutation<CheatRunwayApiResponse, CheatRunwayApiArg>({
      query: (queryArg) => ({
        url: `/bases/${queryArg.cpId}/cheats/runway`,
        method: "POST",
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    cheatCapture: build.mutation<CheatCaptureApiResponse, CheatCaptureApiArg>({
      query: (queryArg) => ({
        url: `/bases/${queryArg.cpId}/cheats/capture`,
        method: "POST",
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    cheatFrontLine: build.mutation<
      CheatFrontLineApiResponse,
      CheatFrontLineApiArg
    >({
      query: (queryArg) => ({
        url: `/bases/${queryArg.cpId}/cheats/front-line`,
        method: "POST",
        body: queryArg.frontLineCheatRequest,
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    getSettings: build.query<GetSettingsApiResponse, GetSettingsApiArg>({
      query: () => ({ url: `/settings` }),
    }),
    changeSetting: build.mutation<
      ChangeSettingApiResponse,
      ChangeSettingApiArg
    >({
      query: (queryArg) => ({
        url: `/settings`,
        method: "PATCH",
        body: queryArg.changeSettingRequest,
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    listSettingsFiles: build.query<
      ListSettingsFilesApiResponse,
      ListSettingsFilesApiArg
    >({
      query: () => ({ url: `/settings/files` }),
    }),
    saveSettings: build.mutation<SaveSettingsApiResponse, SaveSettingsApiArg>({
      query: (queryArg) => ({
        url: `/settings/save`,
        method: "POST",
        body: queryArg.settingsFileRequest,
      }),
    }),
    loadSettings: build.mutation<LoadSettingsApiResponse, LoadSettingsApiArg>({
      query: (queryArg) => ({
        url: `/settings/load`,
        method: "POST",
        body: queryArg.settingsFileRequest,
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    loadDefaultSettings: build.mutation<
      LoadDefaultSettingsApiResponse,
      LoadDefaultSettingsApiArg
    >({
      query: (queryArg) => ({
        url: `/settings/load-defaults`,
        method: "POST",
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    listMoneyCheats: build.query<
      ListMoneyCheatsApiResponse,
      ListMoneyCheatsApiArg
    >({
      query: () => ({ url: `/settings/money` }),
    }),
    cheatMoney: build.mutation<CheatMoneyApiResponse, CheatMoneyApiArg>({
      query: (queryArg) => ({
        url: `/settings/money`,
        method: "POST",
        body: queryArg.moneyRequest,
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
    getFaction: build.query<GetFactionApiResponse, GetFactionApiArg>({
      query: (queryArg) => ({
        url: `/factions/current`,
        params: { side: queryArg.side },
      }),
    }),
    editFaction: build.mutation<EditFactionApiResponse, EditFactionApiArg>({
      query: (queryArg) => ({
        url: `/factions/current`,
        method: "PATCH",
        body: queryArg.factionEditRequest,
        headers: { "if-match": queryArg["if-match"] },
      }),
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
    getHostState: build.query<GetHostStateApiResponse, GetHostStateApiArg>({
      query: () => ({ url: `/host/state` }),
    }),
    listSaves: build.query<ListSavesApiResponse, ListSavesApiArg>({
      query: () => ({ url: `/host/saves` }),
    }),
    openSave: build.mutation<OpenSaveApiResponse, OpenSaveApiArg>({
      query: (queryArg) => ({
        url: `/host/open`,
        method: "POST",
        body: queryArg.openSaveRequest,
      }),
    }),
    saveCampaign: build.mutation<SaveCampaignApiResponse, SaveCampaignApiArg>({
      query: (queryArg) => ({
        url: `/host/save`,
        method: "POST",
        body: queryArg.saveRequest,
      }),
    }),
    passTurn: build.mutation<PassTurnApiResponse, PassTurnApiArg>({
      query: (queryArg) => ({
        url: `/host/pass-turn`,
        method: "POST",
        body: queryArg.turnRequest,
      }),
    }),
    takeOff: build.mutation<TakeOffApiResponse, TakeOffApiArg>({
      query: (queryArg) => ({
        url: `/host/take-off`,
        method: "POST",
        body: queryArg.takeOffRequest,
      }),
    }),
    submitResults: build.mutation<
      SubmitResultsApiResponse,
      SubmitResultsApiArg
    >({
      query: (queryArg) => ({
        url: `/host/results`,
        method: "POST",
        body: queryArg.resultsRequest,
      }),
    }),
    acceptResults: build.mutation<
      AcceptResultsApiResponse,
      AcceptResultsApiArg
    >({
      query: (queryArg) => ({
        url: `/host/accept-results`,
        method: "POST",
        body: queryArg.turnRequest,
      }),
    }),
    abortMission: build.mutation<AbortMissionApiResponse, AbortMissionApiArg>({
      query: () => ({ url: `/host/abort-mission`, method: "POST" }),
    }),
    getDcsServer: build.query<GetDcsServerApiResponse, GetDcsServerApiArg>({
      query: () => ({ url: `/host/dcs-server` }),
    }),
    controlDcsServer: build.mutation<
      ControlDcsServerApiResponse,
      ControlDcsServerApiArg
    >({
      query: (queryArg) => ({
        url: `/host/dcs-server`,
        method: "POST",
        body: queryArg.serverOrderRequest,
      }),
    }),
    installDcsServerHook: build.mutation<
      InstallDcsServerHookApiResponse,
      InstallDcsServerHookApiArg
    >({
      query: () => ({ url: `/host/dcs-server-hook`, method: "POST" }),
    }),
    setSimSpeed: build.mutation<SetSimSpeedApiResponse, SetSimSpeedApiArg>({
      query: (queryArg) => ({
        url: `/host/sim-speed`,
        method: "PUT",
        body: queryArg.simSpeedRequest,
      }),
    }),
    getDebriefing: build.query<GetDebriefingApiResponse, GetDebriefingApiArg>({
      query: () => ({ url: `/host/debriefing` }),
    }),
    getDetailedDebriefing: build.query<
      GetDetailedDebriefingApiResponse,
      GetDetailedDebriefingApiArg
    >({
      query: () => ({ url: `/host/debriefing/details` }),
    }),
    generatePretense: build.mutation<
      GeneratePretenseApiResponse,
      GeneratePretenseApiArg
    >({
      query: () => ({ url: `/host/pretense`, method: "POST" }),
    }),
    getConditions: build.query<GetConditionsApiResponse, GetConditionsApiArg>({
      query: () => ({ url: `/host/conditions` }),
    }),
    setConditions: build.mutation<
      SetConditionsApiResponse,
      SetConditionsApiArg
    >({
      query: (queryArg) => ({
        url: `/host/conditions`,
        method: "PUT",
        body: queryArg.conditionsRequest,
      }),
    }),
    setAutomaticPlanning: build.mutation<
      SetAutomaticPlanningApiResponse,
      SetAutomaticPlanningApiArg
    >({
      query: (queryArg) => ({
        url: `/host/automatic-planning/${queryArg.side}`,
        method: "PUT",
        body: queryArg.automaticPlanningRequest,
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    getNotes: build.query<GetNotesApiResponse, GetNotesApiArg>({
      query: () => ({ url: `/host/notes` }),
    }),
    setNotes: build.mutation<SetNotesApiResponse, SetNotesApiArg>({
      query: (queryArg) => ({
        url: `/host/notes`,
        method: "PUT",
        body: queryArg.setNotesRequest,
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    getStatistics: build.query<GetStatisticsApiResponse, GetStatisticsApiArg>({
      query: () => ({ url: `/host/statistics` }),
    }),
    getLogs: build.query<GetLogsApiResponse, GetLogsApiArg>({
      query: () => ({ url: `/host/logs` }),
    }),
    clearLogs: build.mutation<ClearLogsApiResponse, ClearLogsApiArg>({
      query: () => ({ url: `/host/logs`, method: "DELETE" }),
    }),
    getAbout: build.query<GetAboutApiResponse, GetAboutApiArg>({
      query: () => ({ url: `/host/about` }),
    }),
    importLayouts: build.mutation<
      ImportLayoutsApiResponse,
      ImportLayoutsApiArg
    >({
      query: () => ({ url: `/host/layouts/import`, method: "POST" }),
    }),
    getPreferences: build.query<
      GetPreferencesApiResponse,
      GetPreferencesApiArg
    >({
      query: () => ({ url: `/host/preferences` }),
    }),
    setPreferences: build.mutation<
      SetPreferencesApiResponse,
      SetPreferencesApiArg
    >({
      query: (queryArg) => ({
        url: `/host/preferences`,
        method: "PUT",
        body: queryArg.preferencesRequest,
      }),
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
    getLiveMission: build.query<
      GetLiveMissionApiResponse,
      GetLiveMissionApiArg
    >({
      query: () => ({ url: `/live` }),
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
    getNewGame: build.query<GetNewGameApiResponse, GetNewGameApiArg>({
      query: () => ({ url: `/new-game` }),
    }),
    startNewGame: build.mutation<StartNewGameApiResponse, StartNewGameApiArg>({
      query: () => ({ url: `/new-game`, method: "POST" }),
    }),
    discardNewGame: build.mutation<
      DiscardNewGameApiResponse,
      DiscardNewGameApiArg
    >({
      query: () => ({ url: `/new-game`, method: "DELETE" }),
    }),
    editNewGame: build.mutation<EditNewGameApiResponse, EditNewGameApiArg>({
      query: (queryArg) => ({
        url: `/new-game`,
        method: "PATCH",
        body: queryArg.newGameRequest,
      }),
    }),
    listCampaigns: build.query<ListCampaignsApiResponse, ListCampaignsApiArg>({
      query: () => ({ url: `/new-game/campaigns` }),
    }),
    getCampaignPicture: build.query<
      GetCampaignPictureApiResponse,
      GetCampaignPictureApiArg
    >({
      query: (queryArg) => ({
        url: `/new-game/campaigns/${queryArg.campaignId}/picture`,
      }),
    }),
    chooseNewFaction: build.mutation<
      ChooseNewFactionApiResponse,
      ChooseNewFactionApiArg
    >({
      query: (queryArg) => ({
        url: `/new-game/factions/${queryArg.side}`,
        method: "PUT",
        body: queryArg.chooseFactionRequest,
      }),
    }),
    editNewFaction: build.mutation<
      EditNewFactionApiResponse,
      EditNewFactionApiArg
    >({
      query: (queryArg) => ({
        url: `/new-game/factions/${queryArg.side}`,
        method: "PATCH",
        body: queryArg.factionChangesRequest,
      }),
    }),
    saveNewFaction: build.mutation<
      SaveNewFactionApiResponse,
      SaveNewFactionApiArg
    >({
      query: (queryArg) => ({
        url: `/new-game/factions/${queryArg.side}/save`,
        method: "POST",
        body: queryArg.saveFactionRequest,
      }),
    }),
    getNewSettings: build.query<
      GetNewSettingsApiResponse,
      GetNewSettingsApiArg
    >({
      query: () => ({ url: `/new-game/settings` }),
    }),
    changeNewSetting: build.mutation<
      ChangeNewSettingApiResponse,
      ChangeNewSettingApiArg
    >({
      query: (queryArg) => ({
        url: `/new-game/settings`,
        method: "PATCH",
        body: queryArg.changeSettingRequest,
      }),
    }),
    loadNewSettings: build.mutation<
      LoadNewSettingsApiResponse,
      LoadNewSettingsApiArg
    >({
      query: (queryArg) => ({
        url: `/new-game/settings/load`,
        method: "POST",
        body: queryArg.settingsFileRequest,
      }),
    }),
    saveNewSettings: build.mutation<
      SaveNewSettingsApiResponse,
      SaveNewSettingsApiArg
    >({
      query: (queryArg) => ({
        url: `/new-game/settings/save`,
        method: "POST",
        body: queryArg.settingsFileRequest,
      }),
    }),
    resetNewSettings: build.mutation<
      ResetNewSettingsApiResponse,
      ResetNewSettingsApiArg
    >({
      query: () => ({ url: `/new-game/settings/defaults`, method: "POST" }),
    }),
    generateNewGame: build.mutation<
      GenerateNewGameApiResponse,
      GenerateNewGameApiArg
    >({
      query: () => ({ url: `/new-game/generate`, method: "POST" }),
    }),
    reopenNewGame: build.mutation<
      ReopenNewGameApiResponse,
      ReopenNewGameApiArg
    >({
      query: () => ({ url: `/new-game/back`, method: "POST" }),
    }),
    getNewAirWing: build.query<GetNewAirWingApiResponse, GetNewAirWingApiArg>({
      query: (queryArg) => ({
        url: `/new-game/air-wing`,
        params: { side: queryArg.side },
      }),
    }),
    loadNewAirWing: build.mutation<
      LoadNewAirWingApiResponse,
      LoadNewAirWingApiArg
    >({
      query: (queryArg) => ({
        url: `/new-game/air-wing/load`,
        method: "POST",
        body: queryArg.newAirWingFileRequest,
      }),
    }),
    saveNewAirWing: build.mutation<
      SaveNewAirWingApiResponse,
      SaveNewAirWingApiArg
    >({
      query: (queryArg) => ({
        url: `/new-game/air-wing/save`,
        method: "POST",
        body: queryArg.saveNewAirWingRequest,
      }),
    }),
    beginNewGame: build.mutation<BeginNewGameApiResponse, BeginNewGameApiArg>({
      query: (queryArg) => ({
        url: `/new-game/begin`,
        method: "POST",
        body: queryArg.beginRequest,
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
    createPackage: build.mutation<
      CreatePackageApiResponse,
      CreatePackageApiArg
    >({
      query: (queryArg) => ({
        url: `/planning/packages`,
        method: "POST",
        body: queryArg.newPackageRequest,
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    getPackageEditor: build.query<
      GetPackageEditorApiResponse,
      GetPackageEditorApiArg
    >({
      query: (queryArg) => ({
        url: `/planning/packages/${queryArg.packageId}`,
      }),
    }),
    editPackage: build.mutation<EditPackageApiResponse, EditPackageApiArg>({
      query: (queryArg) => ({
        url: `/planning/packages/${queryArg.packageId}`,
        method: "PATCH",
        body: queryArg.packageEditRequest,
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    getNewFlightOptions: build.query<
      GetNewFlightOptionsApiResponse,
      GetNewFlightOptionsApiArg
    >({
      query: (queryArg) => ({
        url: `/planning/packages/${queryArg.packageId}/new-flight`,
        params: { task: queryArg.task },
      }),
    }),
    addFlight: build.mutation<AddFlightApiResponse, AddFlightApiArg>({
      query: (queryArg) => ({
        url: `/planning/packages/${queryArg.packageId}/flights`,
        method: "POST",
        body: queryArg.newFlightRequest,
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    getAutoPackageOptions: build.query<
      GetAutoPackageOptionsApiResponse,
      GetAutoPackageOptionsApiArg
    >({
      query: (queryArg) => ({
        url: `/planning/packages/${queryArg.packageId}/auto-create`,
      }),
    }),
    autoCreatePackage: build.mutation<
      AutoCreatePackageApiResponse,
      AutoCreatePackageApiArg
    >({
      query: (queryArg) => ({
        url: `/planning/packages/${queryArg.packageId}/auto-create`,
        method: "POST",
        body: queryArg.autoPackageRequest,
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    getFlightEditor: build.query<
      GetFlightEditorApiResponse,
      GetFlightEditorApiArg
    >({
      query: (queryArg) => ({ url: `/planning/flights/${queryArg.flightId}` }),
    }),
    editFlight: build.mutation<EditFlightApiResponse, EditFlightApiArg>({
      query: (queryArg) => ({
        url: `/planning/flights/${queryArg.flightId}`,
        method: "PATCH",
        body: queryArg.flightEditRequest,
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    getFlightOptions: build.query<
      GetFlightOptionsApiResponse,
      GetFlightOptionsApiArg
    >({
      query: (queryArg) => ({
        url: `/planning/flights/${queryArg.flightId}/options`,
      }),
    }),
    changeFlightSquadron: build.mutation<
      ChangeFlightSquadronApiResponse,
      ChangeFlightSquadronApiArg
    >({
      query: (queryArg) => ({
        url: `/planning/flights/${queryArg.flightId}/squadron`,
        method: "POST",
        body: queryArg.changeSquadronRequest,
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    changeFlightTask: build.mutation<
      ChangeFlightTaskApiResponse,
      ChangeFlightTaskApiArg
    >({
      query: (queryArg) => ({
        url: `/planning/flights/${queryArg.flightId}/task`,
        method: "POST",
        body: queryArg.changeTaskRequest,
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    editFlightMember: build.mutation<
      EditFlightMemberApiResponse,
      EditFlightMemberApiArg
    >({
      query: (queryArg) => ({
        url: `/planning/flights/${queryArg.flightId}/members/${queryArg.member}`,
        method: "PATCH",
        body: queryArg.memberEditRequest,
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    getWeaponSettings: build.query<
      GetWeaponSettingsApiResponse,
      GetWeaponSettingsApiArg
    >({
      query: (queryArg) => ({
        url: `/planning/flights/${queryArg.flightId}/members/${queryArg.member}/pylons/${queryArg.pylon}/settings`,
      }),
    }),
    editWeaponSettings: build.mutation<
      EditWeaponSettingsApiResponse,
      EditWeaponSettingsApiArg
    >({
      query: (queryArg) => ({
        url: `/planning/flights/${queryArg.flightId}/members/${queryArg.member}/pylons/${queryArg.pylon}/settings`,
        method: "PATCH",
        body: queryArg.weaponSettingsRequest,
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    saveLoadout: build.mutation<SaveLoadoutApiResponse, SaveLoadoutApiArg>({
      query: (queryArg) => ({
        url: `/planning/flights/${queryArg.flightId}/members/${queryArg.member}/save-loadout`,
        method: "POST",
        body: queryArg.saveLoadoutRequest,
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    backUpLoadouts: build.mutation<
      BackUpLoadoutsApiResponse,
      BackUpLoadoutsApiArg
    >({
      query: (queryArg) => ({
        url: `/planning/flights/${queryArg.flightId}/back-up-loadouts`,
        method: "POST",
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    editWaypoint: build.mutation<EditWaypointApiResponse, EditWaypointApiArg>({
      query: (queryArg) => ({
        url: `/planning/flights/${queryArg.flightId}/waypoints/${queryArg.waypoint}`,
        method: "PATCH",
        body: queryArg.waypointEditRequest,
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    deleteWaypoint: build.mutation<
      DeleteWaypointApiResponse,
      DeleteWaypointApiArg
    >({
      query: (queryArg) => ({
        url: `/planning/flights/${queryArg.flightId}/waypoints/${queryArg.waypoint}`,
        method: "DELETE",
        headers: { "if-match": queryArg["if-match"] },
        params: { allow_custom: queryArg.allowCustom },
      }),
    }),
    insertNavPoint: build.mutation<
      InsertNavPointApiResponse,
      InsertNavPointApiArg
    >({
      query: (queryArg) => ({
        url: `/planning/flights/${queryArg.flightId}/waypoints/${queryArg.waypoint}/insert`,
        method: "POST",
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    setCruiseAltitude: build.mutation<
      SetCruiseAltitudeApiResponse,
      SetCruiseAltitudeApiArg
    >({
      query: (queryArg) => ({
        url: `/planning/flights/${queryArg.flightId}/cruise-altitude`,
        method: "PUT",
        body: queryArg.cruiseAltitudeRequest,
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    addReturnToBase: build.mutation<
      AddReturnToBaseApiResponse,
      AddReturnToBaseApiArg
    >({
      query: (queryArg) => ({
        url: `/planning/flights/${queryArg.flightId}/return-to-base`,
        method: "POST",
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    listKnownPlaces: build.query<
      ListKnownPlacesApiResponse,
      ListKnownPlacesApiArg
    >({
      query: (queryArg) => ({
        url: `/planning/flights/${queryArg.flightId}/known-places`,
      }),
    }),
    addKnownPlace: build.mutation<
      AddKnownPlaceApiResponse,
      AddKnownPlaceApiArg
    >({
      query: (queryArg) => ({
        url: `/planning/flights/${queryArg.flightId}/known-places`,
        method: "POST",
        body: queryArg.addPlaceRequest,
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    pickFolder: build.mutation<PickFolderApiResponse, PickFolderApiArg>({
      query: (queryArg) => ({
        url: `/qt/pick-folder`,
        method: "POST",
        body: queryArg.pickFolderRequest,
      }),
    }),
    openElsewhere: build.mutation<
      OpenElsewhereApiResponse,
      OpenElsewhereApiArg
    >({
      query: () => ({ url: `/qt/open`, method: "POST" }),
    }),
    saveElsewhere: build.mutation<
      SaveElsewhereApiResponse,
      SaveElsewhereApiArg
    >({
      query: () => ({ url: `/qt/save`, method: "POST" }),
    }),
    exitApp: build.mutation<ExitAppApiResponse, ExitAppApiArg>({
      query: () => ({ url: `/qt/exit`, method: "POST" }),
    }),
    getSideReport: build.query<GetSideReportApiResponse, GetSideReportApiArg>({
      query: (queryArg) => ({
        url: `/reports/side`,
        params: { side: queryArg.side, as_enemy: queryArg.asEnemy },
      }),
    }),
    getSite: build.query<GetSiteApiResponse, GetSiteApiArg>({
      query: (queryArg) => ({ url: `/sites/${queryArg.tgoId}` }),
    }),
    arrangeSite: build.mutation<ArrangeSiteApiResponse, ArrangeSiteApiArg>({
      query: (queryArg) => ({
        url: `/sites/${queryArg.tgoId}`,
        method: "PATCH",
        body: queryArg.arrangeSiteRequest,
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    getSiteOffers: build.query<GetSiteOffersApiResponse, GetSiteOffersApiArg>({
      query: (queryArg) => ({ url: `/sites/${queryArg.tgoId}/offers` }),
    }),
    buySite: build.mutation<BuySiteApiResponse, BuySiteApiArg>({
      query: (queryArg) => ({
        url: `/sites/${queryArg.tgoId}/buy`,
        method: "POST",
        body: queryArg.buySiteRequest,
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    disbandSite: build.mutation<DisbandSiteApiResponse, DisbandSiteApiArg>({
      query: (queryArg) => ({
        url: `/sites/${queryArg.tgoId}/disband`,
        method: "POST",
        headers: { "if-match": queryArg["if-match"] },
      }),
    }),
    repairUnit: build.mutation<RepairUnitApiResponse, RepairUnitApiArg>({
      query: (queryArg) => ({
        url: `/sites/${queryArg.tgoId}/units/${queryArg.unitId}/repair`,
        method: "POST",
        headers: { "if-match": queryArg["if-match"] },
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
    listTransfers: build.query<ListTransfersApiResponse, ListTransfersApiArg>({
      query: (queryArg) => ({
        url: `/transfers/`,
        params: { side: queryArg.side },
      }),
    }),
    cancelTransfer: build.mutation<
      CancelTransferApiResponse,
      CancelTransferApiArg
    >({
      query: (queryArg) => ({
        url: `/transfers/${queryArg.transferId}/cancel`,
        method: "POST",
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
    getBuildingPicture: build.query<
      GetBuildingPictureApiResponse,
      GetBuildingPictureApiArg
    >({
      query: (queryArg) => ({
        url: `/units/buildings/${queryArg.name}/picture`,
      }),
    }),
    getUnitInfo: build.query<GetUnitInfoApiResponse, GetUnitInfoApiArg>({
      query: (queryArg) => ({
        url: `/units/info`,
        params: { kind: queryArg.kind, name: queryArg.name },
      }),
    }),
    getUnitBanner: build.query<GetUnitBannerApiResponse, GetUnitBannerApiArg>({
      query: (queryArg) => ({
        url: `/units/banner`,
        params: { kind: queryArg.kind, name: queryArg.name },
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
export type GetAirWingApiResponse =
  /** status 200 Successful Response */ AirWing;
export type GetAirWingApiArg = {
  side: Player;
};
export type GetSquadronApiResponse =
  /** status 200 Successful Response */ SquadronWindow;
export type GetSquadronApiArg = {
  squadronId: string;
};
export type EditSquadronApiResponse =
  /** status 204 Successful Response */ void;
export type EditSquadronApiArg = {
  squadronId: string;
  "if-match"?: string;
  squadronEditRequest: SquadronEditRequest;
};
export type EditPilotApiResponse = /** status 204 Successful Response */ void;
export type EditPilotApiArg = {
  squadronId: string;
  pilot: number;
  "if-match"?: string;
  pilotEditRequest: PilotEditRequest;
};
export type MoveSquadronApiResponse =
  /** status 204 Successful Response */ void;
export type MoveSquadronApiArg = {
  squadronId: string;
  "if-match"?: string;
  moveSquadronRequest: MoveSquadronRequest;
};
export type GetAirWingSetupApiResponse =
  /** status 200 Successful Response */ AirWingSetup;
export type GetAirWingSetupApiArg = {
  side: Player;
};
export type ConfigureAirWingApiResponse =
  /** status 204 Successful Response */ void;
export type ConfigureAirWingApiArg = {
  "if-match"?: string;
  configureAirWingRequest: ConfigureAirWingRequest;
};
export type ListAirWingFilesApiResponse =
  /** status 200 Successful Response */ string[];
export type ListAirWingFilesApiArg = void;
export type SaveAirWingApiResponse = /** status 204 Successful Response */ void;
export type SaveAirWingApiArg = {
  "if-match"?: string;
  saveAirWingRequest: SaveAirWingRequest;
};
export type LoadAirWingApiResponse =
  /** status 200 Successful Response */ SquadronPlan[];
export type LoadAirWingApiArg = {
  name: string;
  side: Player;
  "if-match"?: string;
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
export type GetBaseApiResponse =
  /** status 200 Successful Response */ BaseWindow;
export type GetBaseApiArg = {
  cpId: string;
};
export type TradeAircraftApiResponse =
  /** status 204 Successful Response */ void;
export type TradeAircraftApiArg = {
  cpId: string;
  squadronId: string;
  "if-match"?: string;
  tradeRequest: TradeRequest;
};
export type TradeGroundUnitsApiResponse =
  /** status 204 Successful Response */ void;
export type TradeGroundUnitsApiArg = {
  cpId: string;
  "if-match"?: string;
  groundUnitTradeRequest: GroundUnitTradeRequest;
};
export type RepairRunwayApiResponse =
  /** status 204 Successful Response */ void;
export type RepairRunwayApiArg = {
  cpId: string;
  "if-match"?: string;
};
export type EditBaseCommsApiResponse =
  /** status 204 Successful Response */ void;
export type EditBaseCommsApiArg = {
  cpId: string;
  "if-match"?: string;
  baseCommsRequest: BaseCommsRequest;
};
export type SetStanceApiResponse = /** status 204 Successful Response */ void;
export type SetStanceApiArg = {
  cpId: string;
  "if-match"?: string;
  stanceRequest: StanceRequest;
};
export type OrderTransferApiResponse =
  /** status 204 Successful Response */ void;
export type OrderTransferApiArg = {
  cpId: string;
  "if-match"?: string;
  transferRequest: TransferRequest;
};
export type SendSuppliesApiResponse =
  /** status 204 Successful Response */ void;
export type SendSuppliesApiArg = {
  cpId: string;
  "if-match"?: string;
  suppliesRequest: SuppliesRequest;
};
export type CheatRunwayApiResponse = /** status 204 Successful Response */ void;
export type CheatRunwayApiArg = {
  cpId: string;
  "if-match"?: string;
};
export type CheatCaptureApiResponse =
  /** status 204 Successful Response */ void;
export type CheatCaptureApiArg = {
  cpId: string;
  "if-match"?: string;
};
export type CheatFrontLineApiResponse =
  /** status 204 Successful Response */ void;
export type CheatFrontLineApiArg = {
  cpId: string;
  "if-match"?: string;
  frontLineCheatRequest: FrontLineCheatRequest;
};
export type GetSettingsApiResponse =
  /** status 200 Successful Response */ CampaignSettings;
export type GetSettingsApiArg = void;
export type ChangeSettingApiResponse =
  /** status 204 Successful Response */ void;
export type ChangeSettingApiArg = {
  "if-match"?: string;
  changeSettingRequest: ChangeSettingRequest;
};
export type ListSettingsFilesApiResponse =
  /** status 200 Successful Response */ string[];
export type ListSettingsFilesApiArg = void;
export type SaveSettingsApiResponse =
  /** status 204 Successful Response */ void;
export type SaveSettingsApiArg = {
  settingsFileRequest: SettingsFileRequest;
};
export type LoadSettingsApiResponse =
  /** status 204 Successful Response */ void;
export type LoadSettingsApiArg = {
  "if-match"?: string;
  settingsFileRequest: SettingsFileRequest;
};
export type LoadDefaultSettingsApiResponse =
  /** status 204 Successful Response */ void;
export type LoadDefaultSettingsApiArg = {
  "if-match"?: string;
};
export type ListMoneyCheatsApiResponse =
  /** status 200 Successful Response */ number[];
export type ListMoneyCheatsApiArg = void;
export type CheatMoneyApiResponse = /** status 204 Successful Response */ void;
export type CheatMoneyApiArg = {
  "if-match"?: string;
  moneyRequest: MoneyRequest;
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
export type GetFactionApiResponse =
  /** status 200 Successful Response */ Faction;
export type GetFactionApiArg = {
  side: Player;
};
export type EditFactionApiResponse = /** status 204 Successful Response */ void;
export type EditFactionApiArg = {
  "if-match"?: string;
  factionEditRequest: FactionEditRequest;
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
export type GetHostStateApiResponse =
  /** status 200 Successful Response */ HostState;
export type GetHostStateApiArg = void;
export type ListSavesApiResponse =
  /** status 200 Successful Response */ SaveFile[];
export type ListSavesApiArg = void;
export type OpenSaveApiResponse = /** status 204 Successful Response */ void;
export type OpenSaveApiArg = {
  openSaveRequest: OpenSaveRequest;
};
export type SaveCampaignApiResponse =
  /** status 204 Successful Response */ void;
export type SaveCampaignApiArg = {
  saveRequest: SaveRequest;
};
export type PassTurnApiResponse = /** status 204 Successful Response */ void;
export type PassTurnApiArg = {
  turnRequest: TurnRequest;
};
export type TakeOffApiResponse =
  /** status 200 Successful Response */ TakeOffProblems;
export type TakeOffApiArg = {
  takeOffRequest: TakeOffRequest;
};
export type SubmitResultsApiResponse =
  /** status 204 Successful Response */ void;
export type SubmitResultsApiArg = {
  resultsRequest: ResultsRequest;
};
export type AcceptResultsApiResponse =
  /** status 204 Successful Response */ void;
export type AcceptResultsApiArg = {
  turnRequest: TurnRequest;
};
export type AbortMissionApiResponse = unknown;
export type AbortMissionApiArg = void;
export type GetDcsServerApiResponse =
  /** status 200 Successful Response */ DcsServer;
export type GetDcsServerApiArg = void;
export type ControlDcsServerApiResponse =
  /** status 204 Successful Response */ void;
export type ControlDcsServerApiArg = {
  serverOrderRequest: ServerOrderRequest;
};
export type InstallDcsServerHookApiResponse = unknown;
export type InstallDcsServerHookApiArg = void;
export type SetSimSpeedApiResponse = /** status 204 Successful Response */ void;
export type SetSimSpeedApiArg = {
  simSpeedRequest: SimSpeedRequest;
};
export type GetDebriefingApiResponse =
  /** status 200 Successful Response */ MissionReport | null;
export type GetDebriefingApiArg = void;
export type GetDetailedDebriefingApiResponse =
  /** status 200 Successful Response */ DetailedDebriefing | null;
export type GetDetailedDebriefingApiArg = void;
export type GeneratePretenseApiResponse =
  /** status 200 Successful Response */ string;
export type GeneratePretenseApiArg = void;
export type GetConditionsApiResponse =
  /** status 200 Successful Response */ Conditions;
export type GetConditionsApiArg = void;
export type SetConditionsApiResponse =
  /** status 204 Successful Response */ void;
export type SetConditionsApiArg = {
  conditionsRequest: ConditionsRequest;
};
export type SetAutomaticPlanningApiResponse =
  /** status 204 Successful Response */ void;
export type SetAutomaticPlanningApiArg = {
  side: Player;
  "if-match"?: string;
  automaticPlanningRequest: AutomaticPlanningRequest;
};
export type GetNotesApiResponse = /** status 200 Successful Response */ Notes;
export type GetNotesApiArg = void;
export type SetNotesApiResponse = /** status 204 Successful Response */ void;
export type SetNotesApiArg = {
  "if-match"?: string;
  setNotesRequest: Notes2;
};
export type GetStatisticsApiResponse =
  /** status 200 Successful Response */ TurnStrength[];
export type GetStatisticsApiArg = void;
export type GetLogsApiResponse = /** status 200 Successful Response */ string;
export type GetLogsApiArg = void;
export type ClearLogsApiResponse = unknown;
export type ClearLogsApiArg = void;
export type GetAboutApiResponse = /** status 200 Successful Response */ About;
export type GetAboutApiArg = void;
export type ImportLayoutsApiResponse = unknown;
export type ImportLayoutsApiArg = void;
export type GetPreferencesApiResponse =
  /** status 200 Successful Response */ Preferences;
export type GetPreferencesApiArg = void;
export type SetPreferencesApiResponse =
  /** status 204 Successful Response */ void;
export type SetPreferencesApiArg = {
  preferencesRequest: Preferences2;
};
export type GetIadsNetworkApiResponse =
  /** status 200 Successful Response */ IadsNetwork;
export type GetIadsNetworkApiArg = void;
export type GetIadsConnectionsForTgoApiResponse =
  /** status 200 Successful Response */ IadsConnection[];
export type GetIadsConnectionsForTgoApiArg = {
  tgoId: string;
};
export type GetLiveMissionApiResponse =
  /** status 200 Successful Response */ LiveMission | null;
export type GetLiveMissionApiArg = void;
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
export type GetNewGameApiResponse =
  /** status 200 Successful Response */ NewGame;
export type GetNewGameApiArg = void;
export type StartNewGameApiResponse = unknown;
export type StartNewGameApiArg = void;
export type DiscardNewGameApiResponse = unknown;
export type DiscardNewGameApiArg = void;
export type EditNewGameApiResponse = /** status 204 Successful Response */ void;
export type EditNewGameApiArg = {
  newGameRequest: NewGameRequest;
};
export type ListCampaignsApiResponse =
  /** status 200 Successful Response */ Campaign[];
export type ListCampaignsApiArg = void;
export type GetCampaignPictureApiResponse =
  /** status 200 Successful Response */ void;
export type GetCampaignPictureApiArg = {
  campaignId: string;
};
export type ChooseNewFactionApiResponse =
  /** status 204 Successful Response */ void;
export type ChooseNewFactionApiArg = {
  side: Player;
  chooseFactionRequest: ChooseFactionRequest;
};
export type EditNewFactionApiResponse =
  /** status 204 Successful Response */ void;
export type EditNewFactionApiArg = {
  side: Player;
  factionChangesRequest: FactionChangesRequest;
};
export type SaveNewFactionApiResponse =
  /** status 204 Successful Response */ void;
export type SaveNewFactionApiArg = {
  side: Player;
  saveFactionRequest: SaveFactionRequest;
};
export type GetNewSettingsApiResponse =
  /** status 200 Successful Response */ CampaignSettings;
export type GetNewSettingsApiArg = void;
export type ChangeNewSettingApiResponse =
  /** status 204 Successful Response */ void;
export type ChangeNewSettingApiArg = {
  changeSettingRequest: ChangeSettingRequest;
};
export type LoadNewSettingsApiResponse =
  /** status 204 Successful Response */ void;
export type LoadNewSettingsApiArg = {
  settingsFileRequest: SettingsFileRequest;
};
export type SaveNewSettingsApiResponse =
  /** status 204 Successful Response */ void;
export type SaveNewSettingsApiArg = {
  settingsFileRequest: SettingsFileRequest;
};
export type ResetNewSettingsApiResponse = unknown;
export type ResetNewSettingsApiArg = void;
export type GenerateNewGameApiResponse = unknown;
export type GenerateNewGameApiArg = void;
export type ReopenNewGameApiResponse = unknown;
export type ReopenNewGameApiArg = void;
export type GetNewAirWingApiResponse =
  /** status 200 Successful Response */ AirWingSetup;
export type GetNewAirWingApiArg = {
  side: Player;
};
export type LoadNewAirWingApiResponse =
  /** status 200 Successful Response */ SquadronPlan[];
export type LoadNewAirWingApiArg = {
  newAirWingFileRequest: NewAirWingFileRequest;
};
export type SaveNewAirWingApiResponse =
  /** status 204 Successful Response */ void;
export type SaveNewAirWingApiArg = {
  saveNewAirWingRequest: SaveNewAirWingRequest;
};
export type BeginNewGameApiResponse =
  /** status 204 Successful Response */ void;
export type BeginNewGameApiArg = {
  beginRequest: BeginRequest;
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
export type CreatePackageApiResponse =
  /** status 200 Successful Response */ Cloned;
export type CreatePackageApiArg = {
  "if-match"?: string;
  newPackageRequest: NewPackageRequest;
};
export type GetPackageEditorApiResponse =
  /** status 200 Successful Response */ PackageEditor;
export type GetPackageEditorApiArg = {
  packageId: string;
};
export type EditPackageApiResponse = /** status 204 Successful Response */ void;
export type EditPackageApiArg = {
  packageId: string;
  "if-match"?: string;
  packageEditRequest: PackageEditRequest;
};
export type GetNewFlightOptionsApiResponse =
  /** status 200 Successful Response */ NewFlightOptions;
export type GetNewFlightOptionsApiArg = {
  packageId: string;
  task?: FlightType | null;
};
export type AddFlightApiResponse = /** status 200 Successful Response */ Cloned;
export type AddFlightApiArg = {
  packageId: string;
  "if-match"?: string;
  newFlightRequest: NewFlightRequest;
};
export type GetAutoPackageOptionsApiResponse =
  /** status 200 Successful Response */ AutoPackageOptions;
export type GetAutoPackageOptionsApiArg = {
  packageId: string;
};
export type AutoCreatePackageApiResponse =
  /** status 204 Successful Response */ void;
export type AutoCreatePackageApiArg = {
  packageId: string;
  "if-match"?: string;
  autoPackageRequest: AutoPackageRequest;
};
export type GetFlightEditorApiResponse =
  /** status 200 Successful Response */ FlightEditor;
export type GetFlightEditorApiArg = {
  flightId: string;
};
export type EditFlightApiResponse = /** status 204 Successful Response */ void;
export type EditFlightApiArg = {
  flightId: string;
  "if-match"?: string;
  flightEditRequest: FlightEditRequest;
};
export type GetFlightOptionsApiResponse =
  /** status 200 Successful Response */ FlightOptions;
export type GetFlightOptionsApiArg = {
  flightId: string;
};
export type ChangeFlightSquadronApiResponse =
  /** status 200 Successful Response */ Cloned;
export type ChangeFlightSquadronApiArg = {
  flightId: string;
  "if-match"?: string;
  changeSquadronRequest: ChangeSquadronRequest;
};
export type ChangeFlightTaskApiResponse =
  /** status 204 Successful Response */ void;
export type ChangeFlightTaskApiArg = {
  flightId: string;
  "if-match"?: string;
  changeTaskRequest: ChangeTaskRequest;
};
export type EditFlightMemberApiResponse =
  /** status 204 Successful Response */ void;
export type EditFlightMemberApiArg = {
  flightId: string;
  member: number;
  "if-match"?: string;
  memberEditRequest: MemberEditRequest;
};
export type GetWeaponSettingsApiResponse =
  /** status 200 Successful Response */ WeaponSetting[];
export type GetWeaponSettingsApiArg = {
  flightId: string;
  member: number;
  pylon: number;
};
export type EditWeaponSettingsApiResponse =
  /** status 204 Successful Response */ void;
export type EditWeaponSettingsApiArg = {
  flightId: string;
  member: number;
  pylon: number;
  "if-match"?: string;
  weaponSettingsRequest: WeaponSettingsRequest;
};
export type SaveLoadoutApiResponse =
  /** status 200 Successful Response */ SavedLoadouts;
export type SaveLoadoutApiArg = {
  flightId: string;
  member: number;
  "if-match"?: string;
  saveLoadoutRequest: SaveLoadoutRequest;
};
export type BackUpLoadoutsApiResponse =
  /** status 200 Successful Response */ SavedLoadouts;
export type BackUpLoadoutsApiArg = {
  flightId: string;
  "if-match"?: string;
};
export type EditWaypointApiResponse =
  /** status 204 Successful Response */ void;
export type EditWaypointApiArg = {
  flightId: string;
  waypoint: number;
  "if-match"?: string;
  waypointEditRequest: WaypointEditRequest;
};
export type DeleteWaypointApiResponse =
  /** status 200 Successful Response */ DeletedWaypoint;
export type DeleteWaypointApiArg = {
  flightId: string;
  waypoint: number;
  allowCustom?: boolean;
  "if-match"?: string;
};
export type InsertNavPointApiResponse =
  /** status 204 Successful Response */ void;
export type InsertNavPointApiArg = {
  flightId: string;
  waypoint: number;
  "if-match"?: string;
};
export type SetCruiseAltitudeApiResponse =
  /** status 204 Successful Response */ void;
export type SetCruiseAltitudeApiArg = {
  flightId: string;
  "if-match"?: string;
  cruiseAltitudeRequest: CruiseAltitudeRequest;
};
export type AddReturnToBaseApiResponse =
  /** status 204 Successful Response */ void;
export type AddReturnToBaseApiArg = {
  flightId: string;
  "if-match"?: string;
};
export type ListKnownPlacesApiResponse =
  /** status 200 Successful Response */ KnownPlace[];
export type ListKnownPlacesApiArg = {
  flightId: string;
};
export type AddKnownPlaceApiResponse =
  /** status 204 Successful Response */ void;
export type AddKnownPlaceApiArg = {
  flightId: string;
  "if-match"?: string;
  addPlaceRequest: AddPlaceRequest;
};
export type PickFolderApiResponse =
  /** status 200 Successful Response */
  string | null;
export type PickFolderApiArg = {
  pickFolderRequest: PickFolderRequest;
};
export type OpenElsewhereApiResponse =
  /** status 200 Successful Response */ boolean;
export type OpenElsewhereApiArg = void;
export type SaveElsewhereApiResponse =
  /** status 200 Successful Response */ boolean;
export type SaveElsewhereApiArg = void;
export type ExitAppApiResponse = unknown;
export type ExitAppApiArg = void;
export type GetSideReportApiResponse =
  /** status 200 Successful Response */ SideReport;
export type GetSideReportApiArg = {
  side: Player;
  asEnemy?: boolean;
};
export type GetSiteApiResponse =
  /** status 200 Successful Response */ SiteWindow;
export type GetSiteApiArg = {
  tgoId: string;
};
export type ArrangeSiteApiResponse = /** status 204 Successful Response */ void;
export type ArrangeSiteApiArg = {
  tgoId: string;
  "if-match"?: string;
  arrangeSiteRequest: ArrangeSiteRequest;
};
export type GetSiteOffersApiResponse =
  /** status 200 Successful Response */ SiteOffers;
export type GetSiteOffersApiArg = {
  tgoId: string;
};
export type BuySiteApiResponse = /** status 204 Successful Response */ void;
export type BuySiteApiArg = {
  tgoId: string;
  "if-match"?: string;
  buySiteRequest: BuySiteRequest;
};
export type DisbandSiteApiResponse = /** status 204 Successful Response */ void;
export type DisbandSiteApiArg = {
  tgoId: string;
  "if-match"?: string;
};
export type RepairUnitApiResponse = /** status 204 Successful Response */ void;
export type RepairUnitApiArg = {
  tgoId: string;
  unitId: number;
  "if-match"?: string;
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
export type ListTransfersApiResponse =
  /** status 200 Successful Response */ Transfer[];
export type ListTransfersApiArg = {
  side: Player;
};
export type CancelTransferApiResponse =
  /** status 204 Successful Response */ void;
export type CancelTransferApiArg = {
  transferId: string;
  "if-match"?: string;
};
export type GetAircraftThumbnailApiResponse =
  /** status 200 Successful Response */ void;
export type GetAircraftThumbnailApiArg = {
  name: string;
};
export type GetBuildingPictureApiResponse =
  /** status 200 Successful Response */ void;
export type GetBuildingPictureApiArg = {
  name: string;
};
export type GetUnitInfoApiResponse =
  /** status 200 Successful Response */ UnitInfo;
export type GetUnitInfoApiArg = {
  kind: UnitKind;
  name: string;
};
export type GetUnitBannerApiResponse =
  /** status 200 Successful Response */ void;
export type GetUnitBannerApiArg = {
  kind: UnitKind;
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
  "view" | "plan_missions" | "command_side" | "mark_ready" | "administer";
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
  input?: any;
  ctx?: object;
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
export type SquadronSummary = {
  id: string;
  name: string;
  aircraft: string;
  thumbnail: string | null;
  base: string;
  destination: string | null;
  pilots: number;
  owned: number;
  available: number;
};
export type AirframeUse = {
  base: string;
  aircraft: string;
  task: string;
  target: string;
  pilot: string;
  player: boolean;
};
export type AirWing = {
  side: Player;
  squadrons: SquadronSummary[];
  airframes: AirframeUse[];
  can_configure: boolean;
};
export type NamedItem = {
  id: string;
  name: string;
};
export type FlightType =
  | "TARCAP"
  | "BARCAP"
  | "CAS"
  | "Intercept"
  | "Strike"
  | "Anti-ship"
  | "SEAD"
  | "DEAD"
  | "Escort"
  | "BAI"
  | "Fighter sweep"
  | "OCA/Runway"
  | "OCA/Aircraft"
  | "AEW&C"
  | "Transport"
  | "SEAD Escort"
  | "Refueling"
  | "Ferry"
  | "Air Assault"
  | "SEAD Sweep"
  | "Cargo Transport"
  | "Armed Recon"
  | "Recovery"
  | "CSAR"
  | "Recon"
  | "BDA"
  | "ELINT"
  | "Surveillance"
  | "Killbox"
  | "Scud Hunt"
  | "FAC(A)"
  | "HVACAP"
  | "Convoy Escort"
  | "Medevac"
  | "Special Forces"
  | "Runway Repair";
export type SquadronTask = {
  task: FlightType;
  auto: boolean;
};
export type LiveryChoice = {
  id: string;
  name: string;
};
export type RosterPilot = {
  number: number;
  name: string;
  player: boolean;
  alive: boolean;
  status: string;
  skill: string;
  missions: number;
  on_leave: boolean;
  can_change_leave: boolean;
};
export type SquadronDestination = {
  id: string;
  name: string;
  room: number;
  possible: boolean;
};
export type Tradeable = {
  id: string;
  name: string;
  unit_type: string;
  price: number;
  present: number;
  ordered: number;
  can_buy: boolean;
  can_sell: boolean;
};
export type SquadronWindow = {
  id: string;
  revision: string;
  name: string;
  side: Player;
  aircraft: string;
  unit_type: string;
  base: NamedItem;
  base_revision: string;
  can_manage: boolean;
  flyable: boolean;
  initial: number;
  owned: number;
  destroyed: number;
  purchased: number;
  primary_task: FlightType;
  tasks: SquadronTask[];
  livery: string | null;
  use_livery_set: boolean;
  has_livery_set: boolean;
  has_livery_overrides: boolean;
  liveries: LiveryChoice[];
  pilots: RosterPilot[];
  destination_id: string | null;
  destinations: SquadronDestination[];
  room_at_base: number;
  parking_warnings: string[];
  trade: Tradeable | null;
  budget: number;
};
export type LiveryRequest = {
  livery?: string | null;
  use_livery_set?: boolean;
};
export type SquadronEditRequest = {
  primary_task?: FlightType | null;
  auto_tasks?: FlightType[] | null;
  livery?: LiveryRequest | null;
};
export type PilotEditRequest = {
  name?: string | null;
  player?: boolean | null;
  on_leave?: boolean | null;
};
export type MoveSquadronRequest = {
  destination_id: string | null;
};
export type SquadronPlan = {
  id: string | null;
  aircraft: string;
  preset: string | null;
  name: string;
  nickname: string | null;
  livery: string | null;
  use_livery_set: boolean;
  has_livery_set?: boolean;
  max_size: number;
  primary_task: FlightType;
  auto_tasks: FlightType[];
  base_id: string;
  players: string[];
};
export type SquadronBase = {
  id: string;
  name: string;
  parking: number;
  fitting: number | null;
};
export type SquadronPreset = {
  name: string;
  nickname: string | null;
  livery: string | null;
  has_livery_set: boolean;
  players: string[];
};
export type SquadronAircraft = {
  id: string;
  name: string;
  thumbnail: string | null;
  can_be_added: boolean;
  can_have_players: boolean;
  tasks: FlightType[];
  bases: SquadronBase[];
  liveries: LiveryChoice[];
  presets: SquadronPreset[];
};
export type AirWingSetup = {
  side: Player;
  squadrons: SquadronPlan[];
  aircraft: SquadronAircraft[];
  default_size: number;
  max_size: number;
  nicknames: string[];
  in_campaign: boolean;
};
export type ConfigureAirWingRequest = {
  side: Player;
  squadrons: SquadronPlan[];
  before: SquadronPlan[];
};
export type SaveAirWingRequest = {
  side: Player;
  squadrons: SquadronPlan[];
  name: string;
};
export type AtoFlight = {
  id: string;
  revision: string;
  description: string;
  departure: string;
  startup_time: string | null;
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
export type Count = {
  name: string;
  count: number;
};
export type CountGroup = {
  title: string;
  items: Count[];
};
export type DepartingTransport = {
  id: string;
  name: string;
  destination: string;
  units: Count[];
};
export type CombatStance = 0 | 1 | 2 | 3 | 4 | 5;
export type BaseFront = {
  enemy_id: string;
  enemy: string;
  stance: CombatStance | null;
};
export type BaseDetails = {
  aircraft: number;
  parking: number;
  parking_details: string;
  ground_units: number;
  ground_units_en_route: number;
  ground_units_ordered: number;
  deployable_limit: number | null;
  deployable_reason: string;
  runway: string;
  ammo_depots: number;
  ammo_depots_total: number;
  has_factory: boolean;
  present: CountGroup[];
  departures: DepartingTransport[];
  fronts: BaseFront[];
};
export type BaseReport = {
  summary: string;
  groups: CountGroup[];
};
export type Frequency = {
  mhz: number;
  modulation: string;
  warning?: string | null;
};
export type Tacan = {
  channel: number;
  band: string;
  name?: string | null;
  warning?: string | null;
};
export type Icls = {
  channel: number;
  name?: string | null;
  warning?: string | null;
};
export type BaseComms = {
  has_frequency: boolean;
  frequency: Frequency | null;
  has_link4: boolean;
  link4: Frequency | null;
  has_tacan: boolean;
  tacan: Tacan | null;
  has_icls: boolean;
  icls: Icls | null;
};
export type PlannedFlight = {
  id: string;
  description: string;
  startup_time: string | null;
};
export type Supply = {
  id: string;
  name: string;
  counted: boolean;
  stock: number;
  planned: number;
  target: number;
  on_the_way: number;
};
export type BaseSupplies = {
  items: Supply[];
  is_source: boolean;
  effects: string[];
};
export type BaseManagement = {
  budget: number;
  runway_repair_cost: number | null;
  has_hangar: boolean;
  hangar: string;
  aircraft: Tradeable[];
  arriving: string[];
  has_ground_forces: boolean;
  ground_units: Tradeable[];
  transfer_destinations: NamedItem[];
  supply_destinations: NamedItem[];
};
export type BaseCheats = {
  capture: boolean;
  runway: boolean;
  front_line: boolean;
};
export type BaseWindow = {
  id: string;
  revision: string;
  name: string;
  side: Player;
  details: BaseDetails | null;
  report: BaseReport | null;
  comms: BaseComms | null;
  can_edit_comms: boolean;
  flights: PlannedFlight[];
  supplies: BaseSupplies | null;
  management: BaseManagement | null;
  cheats: BaseCheats | null;
};
export type TradeRequest = {
  quantity: number;
};
export type GroundUnitTradeRequest = {
  quantity: number;
  unit_type: string;
};
export type BaseCommsRequest = {
  frequency?: Frequency | null;
  link4?: Frequency | null;
  tacan?: Tacan | null;
  icls?: Icls | null;
};
export type StanceRequest = {
  enemy_id: string;
  stance: CombatStance;
};
export type TransferRequest = {
  destination_id: string;
  units: {
    [key: string]: number;
  };
  airlift?: boolean;
};
export type SuppliesRequest = {
  destination_id: string;
  fuel?: number;
  munitions?: number;
  weapons?: {
    [key: string]: number;
  };
  airlift?: boolean;
};
export type FrontLineCheatRequest = {
  enemy_id: string;
  advance: boolean;
};
export type Setting = {
  id: string;
  label: string;
  kind: string;
  value: boolean | number | number | string;
  detail: string | null;
  tooltip: string | null;
  choices: string[];
  min: number | null;
  max: number | null;
  step: number | null;
};
export type SettingsSection = {
  title: string;
  settings: Setting[];
};
export type SettingsPage = {
  title: string;
  sections: SettingsSection[];
};
export type Plugin = {
  id: string;
  name: string;
  description: string;
  enabled: boolean;
  options: Setting[];
};
export type CampaignSettings = {
  pages: SettingsPage[];
  cheats: Setting[];
  plugins: Plugin[];
};
export type ChangeSettingRequest = {
  id: string;
  value: boolean | number | number | string;
  plugin?: boolean;
};
export type SettingsFileRequest = {
  name: string;
};
export type MoneyRequest = {
  amount: number;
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
export type FactionCategory =
  | "aircraft"
  | "awacs"
  | "tankers"
  | "frontline_units"
  | "artillery_units"
  | "logistics_units"
  | "infantry_units"
  | "preset_groups"
  | "air_defense_units"
  | "naval_units"
  | "missiles";
export type FactionItem = {
  id: string;
  name: string;
};
export type FactionUnits = {
  category: FactionCategory;
  title: string;
  items: FactionItem[];
  addable: FactionItem[];
};
export type Faction = {
  name: string;
  description: string;
  authors: string;
  country: string;
  doctrine: string;
  doctrines: string[];
  has_jtac: boolean;
  requirements: {
    [key: string]: string;
  };
  categories: FactionUnits[];
};
export type FactionUnitRequest = {
  category: FactionCategory;
  id: string;
};
export type FactionEditRequest = {
  add?: FactionUnitRequest | null;
  remove?: FactionUnitRequest | null;
  doctrine?: string | null;
  has_jtac?: boolean | null;
  side: Player;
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
export type MissionPhase =
  "planning" | "preparing" | "flying" | "over" | "processing";
export type Loss = {
  name: string;
  count: number;
};
export type PilotNews = {
  name: string;
  squadron: string;
  aircraft: string;
  held_at: string | null;
};
export type SideResults = {
  side: Player;
  country: string;
  totals: Loss[];
  losses: Loss[];
  rescued: PilotNews[];
  captured: PilotNews[];
  complete: boolean;
};
export type MissionReport = {
  turn: number;
  sides: SideResults[];
};
export type HostState = {
  app_name: string;
  version: string;
  turn: number | null;
  phase: MissionPhase;
  results: MissionReport | null;
  has_debriefing: boolean;
  has_details: boolean;
  ending: string | null;
  file_name: string | null;
  new_game: string;
  notice: string | null;
  show_sim_speed: boolean;
  sim_speed: number;
  sim_speeds: number[];
};
export type SaveFile = {
  name: string;
  modified: string;
};
export type OpenSaveRequest = {
  name: string;
};
export type SaveRequest = {
  name?: string | null;
  overwrite?: boolean;
};
export type TurnRequest = {
  turn: number;
};
export type TakeOffProblems = {
  no_players: boolean;
  missing_pilots: string[];
  late_packages: string[];
};
export type LateStarts = "fix" | "keep";
export type TakeOffRequest = {
  turn: number;
  without_players?: boolean;
  late_starts?: LateStarts | null;
};
export type ResultsRequest = {
  state: {
    [key: string]: any;
  };
};
export type ServerState =
  "offline" | "stopped" | "loading" | "running" | "paused";
export type HookState = "missing" | "outdated" | "installed";
export type Action = "start" | "stop" | "restart" | "resume";
export type DcsServer = {
  state: ServerState;
  hook: HookState;
  hook_path: string;
  restart_needed: boolean;
  mission: string | null;
  our_mission: boolean;
  replaced: boolean;
  seconds: number;
  players: number;
  waiting_for: Action | null;
  problem: string | null;
};
export type ServerOrderRequest = {
  action: Action;
};
export type SimSpeedRequest = {
  speed: number;
};
export type DebriefParty = {
  side: Player | null;
  kind: string;
  type: string | null;
  group: string | null;
  flight_id: string | null;
  task: string | null;
  squadron: string | null;
  pilot: string | null;
  player: string | null;
};
export type DebriefStruck = {
  time: number;
  target: number;
  hits: number;
  destroyed: boolean;
};
export type DebriefAttack = {
  time: number;
  actor: number | null;
  weapon: string | null;
  target: number | null;
  at_air: boolean;
  shots: number;
  rounds: number;
  struck: DebriefStruck[];
};
export type DebriefLoss = {
  time: number;
  victim: number;
  killer: number | null;
  weapon: string | null;
  was_hit: boolean;
  confirmed: boolean;
};
export type DebriefIncident = {
  time: number;
  kind: string;
  who: number;
  place: string | null;
  comment: string | null;
};
export type DetailedDebriefing = {
  turn: number;
  side: Player;
  complete: boolean;
  start_clock: number;
  duration: number;
  parties: DebriefParty[];
  attacks: DebriefAttack[];
  losses: DebriefLoss[];
  incidents: DebriefIncident[];
};
export type WeatherKind = "Clear" | "Clouds" | "Rain" | "Thunderstorm";
export type WeatherChoice = {
  kind: WeatherKind;
  preset: string | null;
  base: number;
  thickness: number;
  density: number;
  precipitation: string;
};
export type Limits = {
  min: number;
  max: number;
};
export type CloudPreset = {
  id: string;
  name: string;
  base: Limits;
};
export type Conditions = {
  start: string;
  weather: WeatherChoice;
  kinds: WeatherKind[];
  kinds_with_presets: WeatherKind[];
  presets: CloudPreset[];
  precipitations: string[];
  base: Limits;
  thickness: Limits;
  density: Limits;
};
export type ConditionsRequest = {
  turn: number;
  start: string;
  weather: WeatherChoice;
};
export type AutomaticPlanningRequest = {
  automatic: boolean;
};
export type Notes = {
  notes: string;
};
export type Notes2 = {
  notes: string;
  before: string;
};
export type TurnStrength = {
  turn: number;
  aircraft: number;
  vehicles: number;
  enemy_aircraft: number | null;
  enemy_vehicles: number | null;
};
export type Credit = {
  name: string;
  reason: string;
  url: string | null;
};
export type About = {
  app_name: string;
  version: string;
  history: string;
  repository: string;
  contributors: string[];
  credits: Credit[];
};
export type Preferences = {
  saved_game_dir: string;
  install_dir: string;
  prefer_liberation_payloads: boolean;
  setup_on_every_start: boolean;
  server_port: number;
};
export type Preferences2 = {
  saved_game_dir: string;
  install_dir: string;
  prefer_liberation_payloads: boolean;
  setup_on_every_start: boolean;
  server_port: number;
  without_dcs?: boolean;
};
export type LiveUnitKind =
  "plane" | "helicopter" | "vehicle" | "ship" | "building";
export type LiveUnit = {
  id: string;
  side: Player;
  kind: LiveUnitKind;
  position: LatLng;
  heading: number;
  altitude_ft: number;
  speed_kts: number;
  in_air: boolean;
  type: string | null;
  label: string | null;
  flight_id: string | null;
  is_player: boolean;
};
export type LiveLoss = {
  id: string;
  time: number;
  side: Player;
  kind: LiveUnitKind;
  position: LatLng;
  type: string | null;
  label: string | null;
  killer: string | null;
};
export type LiveMission = {
  time: number;
  clock: number;
  ended: boolean;
  silent: boolean;
  units: LiveUnit[];
  losses: LiveLoss[];
};
export type TimePeriod = {
  name: string;
  start: string;
};
export type NewGameOptions = {
  player_money: number;
  enemy_money: number;
  inverted: boolean;
  advanced_iads: boolean;
  no_carrier: boolean;
  no_lha: boolean;
  no_player_navy: boolean;
  no_enemy_navy: boolean;
  squadrons_start_full: boolean;
};
export type DraftFaction = {
  side: Player;
  faction: Faction;
};
export type Mod = {
  id: string;
  name: string;
  used: boolean;
};
export type NewGame = {
  campaign_id: string;
  start_date: string;
  periods: TimePeriod[];
  options: NewGameOptions;
  max_money: number;
  can_use_advanced_iads: boolean;
  factions: DraftFaction[];
  faction_names: string[];
  mods: Mod[];
  generated: boolean;
};
export type NewGameOptionsRequest = {
  player_money?: number | null;
  enemy_money?: number | null;
  inverted?: boolean | null;
  advanced_iads?: boolean | null;
  no_carrier?: boolean | null;
  no_lha?: boolean | null;
  no_player_navy?: boolean | null;
  no_enemy_navy?: boolean | null;
  squadrons_start_full?: boolean | null;
};
export type NewGameRequest = {
  campaign_id?: string | null;
  start_date?: string | null;
  options?: NewGameOptionsRequest | null;
  mod?: string | null;
  use_mod?: boolean;
};
export type Campaign = {
  id: string;
  name: string;
  map: string;
  authors: string;
  description: string;
  compatible: boolean;
  version: string;
  performance: number;
  blue_faction: string;
  red_faction: string;
};
export type ChooseFactionRequest = {
  name: string;
};
export type FactionChangesRequest = {
  add?: FactionUnitRequest | null;
  remove?: FactionUnitRequest | null;
  doctrine?: string | null;
  has_jtac?: boolean | null;
};
export type SaveFactionRequest = {
  name: string;
  description: string;
  authors: string;
};
export type NewAirWingFileRequest = {
  side: Player;
  name: string;
};
export type SaveNewAirWingRequest = {
  side: Player;
  squadrons: SquadronPlan[];
  name: string;
};
export type NewAirWingRequest = {
  side: Player;
  squadrons: SquadronPlan[];
};
export type BeginRequest = {
  air_wings?: NewAirWingRequest[];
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
  plans_automatically: boolean;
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
  locked: string | null;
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
export type TargetKind =
  "front-line" | "tgo" | "control-point" | "downed-pilot" | "transport";
export type NewPackageRequest = {
  side: Player;
  kind: TargetKind;
  target_id: string;
};
export type PackageEditor = {
  id: string;
  revision: string;
  side: Player;
  target: string;
  task: string;
  custom_name: string | null;
  time_over_target: string;
  auto_asap: boolean;
  can_retime: boolean;
  frequency: Frequency | null;
  flights: AtoFlight[];
  only_escorts: boolean;
};
export type PackageEditRequest = {
  custom_name?: string | null;
  time_over_target?: string | null;
  auto_asap?: boolean | null;
  frequency?: Frequency | null;
};
export type StartType = "Cold" | "Warm" | "Runway" | "In Flight";
export type SquadronChoice = {
  id: string;
  name: string;
  base: string;
  available: number;
  fuel_for: number | null;
  max_size: number;
  start_type: StartType | null;
};
export type StoredLoadout = {
  name: string;
  contents: string[];
};
export type AircraftChoice = {
  name: string;
  squadrons: SquadronChoice[];
  loadouts: StoredLoadout[];
  default_loadout: string | null;
  divert_fields: NamedItem[];
};
export type NewFlightOptions = {
  tasks: FlightType[];
  task: FlightType | null;
  aircraft: AircraftChoice[];
  default_start_type: StartType;
};
export type NewFlightRequest = {
  task: FlightType;
  squadron_id: string;
  size: number;
  start_type?: StartType | null;
  divert_id?: string | null;
  loadout?: string | null;
  custom_name?: string | null;
};
export type AutoTask = {
  task: FlightType;
  default_size: number;
  aircraft: string[];
  with_cas: boolean;
};
export type AutoPackageOptions = {
  primary: AutoTask[];
  support: AutoTask[];
};
export type AutoFlightRequest = {
  task: FlightType;
  size: number;
  aircraft?: string | null;
};
export type AutoPackageRequest = {
  flights: AutoFlightRequest[];
};
export type PilotChoice = {
  number: number;
  name: string;
  player: boolean;
};
export type CarriedWeapon = {
  pylon: number;
  clsid: string | null;
  name: string;
  configurable: boolean;
};
export type LaserCodeChoice = {
  code: number;
  label: string;
};
export type FlightMember = {
  pilot: PilotChoice | null;
  loadout: string;
  custom_loadout: boolean;
  weapons: CarriedWeapon[];
  properties: {
    [key: string]: any;
  };
  livery: string | null;
  use_livery_set: boolean;
  own_laser_code: number | null;
  weapon_laser_code: number | null;
  laser_codes: LaserCodeChoice[];
};
export type FlightWeapon = {
  name: string;
  needed: number;
  available: number;
};
export type FlightSupplies = {
  base: string;
  fuel_needed: number;
  fuel_available: number;
  munitions_needed: number;
  munitions_available: number;
  weapons: FlightWeapon[];
};
export type Callsign = {
  name: string;
  number: number;
};
export type PlannedWaypoint = {
  name: string;
  default_name: string;
  description: string;
  altitude_ft: number;
  altitude_reference: string;
  timing: string;
  cruise: boolean;
};
export type FlightEditor = {
  id: string;
  revision: string;
  package_id: string;
  package: string;
  side: Player;
  task: FlightType;
  custom_name: string | null;
  aircraft: string;
  thumbnail: string | null;
  squadron: string;
  flyable: boolean;
  departure: string;
  arrival: string;
  divert_id: string | null;
  editable: boolean;
  startup_time: string | null;
  tot_offset_seconds: number;
  start_type: StartType;
  start_type_fixed: boolean;
  max_size: number;
  members: FlightMember[];
  pilots: PilotChoice[];
  same_loadout: boolean;
  same_livery: boolean;
  fuel_kg: number;
  supplies: FlightSupplies | null;
  frequency: Frequency | null;
  callsign: Callsign | null;
  has_tacan: boolean;
  tacan: Tacan | null;
  custom_plan: boolean;
  waypoints: PlannedWaypoint[];
};
export type FlightEditRequest = {
  custom_name?: string | null;
  start_type?: StartType | null;
  divert_id?: string | null;
  tot_offset_seconds?: number | null;
  size?: number | null;
  fuel_kg?: number | null;
  same_loadout?: boolean | null;
  same_livery?: boolean | null;
  frequency?: Frequency | null;
  callsign?: Callsign | null;
  tacan?: Tacan | null;
};
export type WeaponChoice = {
  clsid: string;
  name: string;
};
export type Pylon = {
  number: number;
  weapons: WeaponChoice[];
};
export type AircraftPropertyChoice = {
  value: any;
  label: string;
};
export type AircraftProperty = {
  id: string;
  label: string;
  control: string;
  default: any;
  minimum: number | null;
  maximum: number | null;
  choices: AircraftPropertyChoice[];
};
export type Livery = {
  id: string;
  name: string;
};
export type RadioRange = {
  min_mhz: number;
  max_mhz: number;
  step_mhz: number;
  modulation: string;
};
export type FlightOptions = {
  tasks: FlightType[];
  start_types: StartType[];
  divert_fields: NamedItem[];
  squadrons: NamedItem[];
  loadouts: StoredLoadout[];
  default_loadout: string;
  pylons: Pylon[];
  properties: AircraftProperty[];
  liveries: Livery[];
  has_livery_set: boolean;
  has_livery_overrides: boolean;
  max_fuel_kg: number;
  callsigns: string[];
  radio_ranges: RadioRange[];
  max_altitude_ft: number;
};
export type ChangeSquadronRequest = {
  squadron_id: string;
};
export type ChangeTaskRequest = {
  task: FlightType;
};
export type LiveryChoiceRequest = {
  livery: string | null;
  use_livery_set: boolean;
};
export type MemberEditRequest = {
  pilot?: number | null;
  is_player?: boolean | null;
  loadout?: string | null;
  custom_loadout?: boolean | null;
  pylons?: {
    [key: string]: string | null;
  } | null;
  properties?: {
    [key: string]: any;
  } | null;
  livery?: LiveryChoiceRequest | null;
  own_laser_code?: boolean | null;
  weapon_laser_code?: number | null;
};
export type WeaponSettingChoice = {
  value: any;
  label: string;
};
export type WeaponSetting = {
  id: string;
  label: string;
  control: string;
  value: any;
  unit: string;
  read_only: boolean;
  minimum: number | null;
  maximum: number | null;
  choices: WeaponSettingChoice[];
};
export type WeaponSettingsRequest = {
  values: {
    [key: string]: any;
  } | null;
};
export type SavedLoadouts = {
  path: string | null;
};
export type SaveLoadoutRequest = {
  name: string;
};
export type WaypointEditRequest = {
  name?: string | null;
  altitude_ft?: number | null;
};
export type DeletedWaypoint = {
  deleted: boolean;
};
export type CruiseAltitudeRequest = {
  altitude_ft: number;
};
export type KnownPlace = {
  id: string;
  name: string;
  kind: string;
  points: string[];
};
export type AddPlaceRequest = {
  place: string;
  point?: number | null;
};
export type PickFolderRequest = {
  title: string;
  current: string;
};
export type IncomeSource = {
  name: string;
  detail: string | null;
  income: number;
};
export type BaseForces = {
  base: string;
  total: number;
  units: Count[];
};
export type SideReport = {
  side: Player;
  faction: string;
  budget: number;
  income: number;
  multiplier: number;
  sources: IncomeSource[];
  aircraft: BaseForces[];
  ground_units: BaseForces[];
};
export type SiteUnit = {
  id: number;
  name: string;
  alive: boolean;
  repair_cost: number | null;
  picture: string | null;
};
export type SiteIncome = {
  possible: number;
  received: number;
  each: number;
};
export type SiteArrangement = {
  heading: number;
  heading_to_conflict: number;
  hide_on_mfd: boolean;
};
export type SiteManagement = {
  budget: number;
  value: number | null;
};
export type SiteWindow = {
  id: string;
  revision: string;
  name: string;
  base: string;
  side: Player;
  is_iads: boolean;
  is_building: boolean;
  units: SiteUnit[];
  intel: string | null;
  income: SiteIncome | null;
  arrangement: SiteArrangement | null;
  management: SiteManagement | null;
};
export type ArrangeSiteRequest = {
  heading?: number | null;
  hide_on_mfd?: boolean | null;
};
export type PlaceChoice = {
  name: string;
  price: number;
};
export type SitePlace = {
  group: string;
  name: string;
  choices: PlaceChoice[];
  default_amount: number;
  max_amount: number;
  optional: boolean;
};
export type SiteLayout = {
  name: string;
  places: SitePlace[];
};
export type SiteForceGroup = {
  name: string;
  layouts: SiteLayout[];
};
export type SiteOffers = {
  budget: number;
  trade_in: number;
  free: boolean;
  groups: SiteForceGroup[];
};
export type PlacedUnitsRequest = {
  unit: number;
  amount: number;
};
export type BuySiteRequest = {
  group: string;
  layout: string;
  places: PlacedUnitsRequest[];
};
export type Transfer = {
  id: string;
  origin: string;
  position: string;
  destination: string;
  size: number;
  units: Count[];
  cargo: string | null;
  transport: string;
  can_cancel: boolean;
};
export type UnitInfo = {
  name: string;
  manufacturer: string;
  country: string;
  role: string;
  introduced: string;
  price: number;
  tasks: string[];
  description: string;
  has_banner: boolean;
};
export type UnitKind = "aircraft" | "ground-unit";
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
  useGetAirWingQuery,
  useGetSquadronQuery,
  useEditSquadronMutation,
  useEditPilotMutation,
  useMoveSquadronMutation,
  useGetAirWingSetupQuery,
  useConfigureAirWingMutation,
  useListAirWingFilesQuery,
  useSaveAirWingMutation,
  useLoadAirWingMutation,
  useListAtosQuery,
  useClonePackageMutation,
  useCancelPackageMutation,
  useCloneFlightMutation,
  useCancelFlightMutation,
  useGetBaseQuery,
  useTradeAircraftMutation,
  useTradeGroundUnitsMutation,
  useRepairRunwayMutation,
  useEditBaseCommsMutation,
  useSetStanceMutation,
  useOrderTransferMutation,
  useSendSuppliesMutation,
  useCheatRunwayMutation,
  useCheatCaptureMutation,
  useCheatFrontLineMutation,
  useGetSettingsQuery,
  useChangeSettingMutation,
  useListSettingsFilesQuery,
  useSaveSettingsMutation,
  useLoadSettingsMutation,
  useLoadDefaultSettingsMutation,
  useListMoneyCheatsQuery,
  useCheatMoneyMutation,
  useListControlPointsQuery,
  useGetControlPointByIdQuery,
  useControlPointDestinationInRangeQuery,
  useSetControlPointDestinationMutation,
  useClearControlPointDestinationMutation,
  useGetDebugHoldZonesQuery,
  useGetDebugJoinZonesQuery,
  useListDownedPilotsQuery,
  useGetDownedPilotByIdQuery,
  useGetFactionQuery,
  useEditFactionMutation,
  useListFlightsQuery,
  useGetFlightByIdQuery,
  useGetCommitBoundaryForFlightQuery,
  useListFrontLinesQuery,
  useGetFrontLineByIdQuery,
  useGetGameStateQuery,
  useGetHostStateQuery,
  useListSavesQuery,
  useOpenSaveMutation,
  useSaveCampaignMutation,
  usePassTurnMutation,
  useTakeOffMutation,
  useSubmitResultsMutation,
  useAcceptResultsMutation,
  useAbortMissionMutation,
  useGetDcsServerQuery,
  useControlDcsServerMutation,
  useInstallDcsServerHookMutation,
  useSetSimSpeedMutation,
  useGetDebriefingQuery,
  useGetDetailedDebriefingQuery,
  useGeneratePretenseMutation,
  useGetConditionsQuery,
  useSetConditionsMutation,
  useSetAutomaticPlanningMutation,
  useGetNotesQuery,
  useSetNotesMutation,
  useGetStatisticsQuery,
  useGetLogsQuery,
  useClearLogsMutation,
  useGetAboutQuery,
  useImportLayoutsMutation,
  useGetPreferencesQuery,
  useSetPreferencesMutation,
  useGetIadsNetworkQuery,
  useGetIadsConnectionsForTgoQuery,
  useGetLiveMissionQuery,
  useGetTerrainZonesQuery,
  useListUnculledZonesQuery,
  useGetThreatZonesQuery,
  useGetNavmeshQuery,
  useGetNewGameQuery,
  useStartNewGameMutation,
  useDiscardNewGameMutation,
  useEditNewGameMutation,
  useListCampaignsQuery,
  useGetCampaignPictureQuery,
  useChooseNewFactionMutation,
  useEditNewFactionMutation,
  useSaveNewFactionMutation,
  useGetNewSettingsQuery,
  useChangeNewSettingMutation,
  useLoadNewSettingsMutation,
  useSaveNewSettingsMutation,
  useResetNewSettingsMutation,
  useGenerateNewGameMutation,
  useReopenNewGameMutation,
  useGetNewAirWingQuery,
  useLoadNewAirWingMutation,
  useSaveNewAirWingMutation,
  useBeginNewGameMutation,
  useGetOverviewQuery,
  useListMessagesQuery,
  useSetIntelPictureMutation,
  useSetSideReadyMutation,
  useCreatePackageMutation,
  useGetPackageEditorQuery,
  useEditPackageMutation,
  useGetNewFlightOptionsQuery,
  useAddFlightMutation,
  useGetAutoPackageOptionsQuery,
  useAutoCreatePackageMutation,
  useGetFlightEditorQuery,
  useEditFlightMutation,
  useGetFlightOptionsQuery,
  useChangeFlightSquadronMutation,
  useChangeFlightTaskMutation,
  useEditFlightMemberMutation,
  useGetWeaponSettingsQuery,
  useEditWeaponSettingsMutation,
  useSaveLoadoutMutation,
  useBackUpLoadoutsMutation,
  useEditWaypointMutation,
  useDeleteWaypointMutation,
  useInsertNavPointMutation,
  useSetCruiseAltitudeMutation,
  useAddReturnToBaseMutation,
  useListKnownPlacesQuery,
  useAddKnownPlaceMutation,
  usePickFolderMutation,
  useOpenElsewhereMutation,
  useSaveElsewhereMutation,
  useExitAppMutation,
  useGetSideReportQuery,
  useGetSiteQuery,
  useArrangeSiteMutation,
  useGetSiteOffersQuery,
  useBuySiteMutation,
  useDisbandSiteMutation,
  useRepairUnitMutation,
  useListSupplyRoutesQuery,
  useListTgosQuery,
  useGetTgoByIdQuery,
  useTgoDestinationInRangeQuery,
  useSetTgoDestinationMutation,
  useClearTgoDestinationMutation,
  useListTransfersQuery,
  useCancelTransferMutation,
  useGetAircraftThumbnailQuery,
  useGetBuildingPictureQuery,
  useGetUnitInfoQuery,
  useGetUnitBannerQuery,
  useListAllWaypointsForFlightQuery,
  useSetWaypointPositionMutation,
} = injectedRtkApi;
