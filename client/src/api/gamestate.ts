import { AppDispatch } from "../app/store";
import { gameLoaded, gameUnloaded } from "./actions";
import backend from "./backend";
import { GameUpdateEvents, handleStreamedEvents } from "./eventstream";
import { Game, refreshScreens } from "./liberationApi";
import type { PanelFeed } from "./panelFeed";
import { sessionEnded } from "./sessionSlice";

export const RELOAD_RETRY_MS = 5000;

/**
 * Keeps the store in step with the server's campaign.
 *
 * Events that arrive while the campaign is loading are applied after it. Applying
 * them first would let an older copy of the campaign overwrite them.
 */
export class CampaignFeed {
  private latestLoad = 0;
  private waiting: GameUpdateEvents[] | null = null;
  private recenter = false;
  private retry: ReturnType<typeof setTimeout> | undefined;

  constructor(
    private readonly dispatch: AppDispatch,
    private readonly panels?: PanelFeed
  ) {}

  receive(events: GameUpdateEvents) {
    this.panels?.receive(events);
    const reload = events.reset_on_map_center != null || events.new_turn;
    if (reload) {
      // Covers everything else in this message, and everything before it.
      this.reload(events.reset_on_map_center != null);
    } else if (this.waiting !== null) {
      this.waiting.push(events);
    } else {
      handleStreamedEvents(this.dispatch, events);
    }
  }

  async reload(recenter: boolean) {
    clearTimeout(this.retry);
    this.panels?.refresh();
    const load = ++this.latestLoad;
    this.waiting = [];
    this.recenter = this.recenter || recenter;
    let game: Game | null;
    try {
      game = (await backend.get("/game/")).data;
    } catch (error) {
      if (load !== this.latestLoad) {
        return;
      }
      if ((error as any)?.response?.status === 401) {
        this.dispatch(sessionEnded());
        return;
      }
      console.log(`Error fetching game state: ${error}`);
      this.retry = setTimeout(() => this.reload(false), RELOAD_RETRY_MS);
      return;
    }
    if (load !== this.latestLoad) {
      return;
    }
    if (game == null) {
      this.dispatch(gameUnloaded());
    } else {
      this.dispatch(
        gameLoaded(this.recenter ? game : { ...game, map_center: null })
      );
      this.recenter = false;
    }
    this.dispatch(refreshScreens());
    const missed = this.waiting ?? [];
    this.waiting = null;
    missed.forEach((events) => handleStreamedEvents(this.dispatch, events));
  }

  stop() {
    clearTimeout(this.retry);
    this.panels?.stop();
    this.latestLoad++;
  }
}
