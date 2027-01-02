import { PlainScreen, screenClosed, selectScreens } from "../../api/uiSlice";
import { useAppDispatch, useAppSelector } from "../../app/hooks";
import DetailedDebriefingScreen from "../debrief/DetailedDebriefing";
import BaseScreen from "./BaseScreen";
import ConditionsScreen from "./ConditionsScreen";
import FlightScreen from "./FlightScreen";
import { DebriefingScreen, MissionScreen } from "./Mission";
import PackageScreen from "./PackageScreen";
import { AboutScreen, LogsScreen, NotesScreen } from "./Papers";
import PreferencesScreen from "./PreferencesScreen";
import { OpenScreen, SaveAsScreen } from "./Saves";
import SettingsScreen from "./SettingsScreen";
import SiteScreen from "./SiteScreen";
import SquadronScreen from "./SquadronScreen";
import StatisticsScreen from "./StatisticsScreen";
import "./screens.css";
import { ComponentType, useCallback } from "react";

const PLAIN: Record<PlainScreen, ComponentType<{ onClose: () => void }>> = {
  open: OpenScreen,
  "save-as": SaveAsScreen,
  settings: SettingsScreen,
  conditions: ConditionsScreen,
  notes: NotesScreen,
  statistics: StatisticsScreen,
  logs: LogsScreen,
  about: AboutScreen,
  preferences: PreferencesScreen,
  debriefing: DebriefingScreen,
  "detailed-debriefing": DetailedDebriefingScreen,
  mission: MissionScreen,
};

/** What was opened from the map or a page. The latest one is on top. */
export default function Screens() {
  const dispatch = useAppDispatch();
  const screen = useAppSelector(selectScreens).at(-1);
  const onClose = useCallback(() => dispatch(screenClosed()), [dispatch]);
  if (screen === undefined) {
    return null;
  }
  switch (screen.kind) {
    case "package":
      return (
        <PackageScreen
          key={screen.id}
          id={screen.id}
          isNew={screen.isNew ?? false}
          onClose={onClose}
        />
      );
    case "flight":
      return <FlightScreen key={screen.id} id={screen.id} onClose={onClose} />;
    case "base":
      return <BaseScreen key={screen.id} id={screen.id} onClose={onClose} />;
    case "squadron":
      return (
        <SquadronScreen key={screen.id} id={screen.id} onClose={onClose} />
      );
    case "tgo":
      return <SiteScreen key={screen.id} id={screen.id} onClose={onClose} />;
    default: {
      const Plain = PLAIN[screen.kind];
      return <Plain onClose={onClose} />;
    }
  }
}
