import type { AppDispatch, RootState } from "../app/store";
import backend from "./backend";
import {
  atosLoaded,
  desktopStateLoaded,
  messagesLoaded,
  overviewLoaded,
} from "./campaignSlice";
import type { GameUpdateEvents } from "./eventstream";
import { selectControlsDesktop, sessionEnded } from "./sessionSlice";

export const PANEL_RETRY_MS = 5000;

/** Runs a load, and once more if it was asked for again in the meantime. */
class Repeater {
  private running = false;
  private again = false;
  private retry: ReturnType<typeof setTimeout> | undefined;
  private stopped = false;

  constructor(
    private readonly load: () => Promise<void>,
    private readonly onSignedOut: () => void,
  ) {}

  async request() {
    clearTimeout(this.retry);
    this.again = true;
    if (this.running) {
      return;
    }
    this.running = true;
    while (this.again && !this.stopped) {
      this.again = false;
      try {
        await this.load();
      } catch (error) {
        if (this.stopped) {
          break;
        }
        if ((error as any)?.response?.status === 401) {
          this.onSignedOut();
          break;
        }
        console.log(`Error fetching campaign panels: ${error}`);
        this.retry = setTimeout(() => this.request(), PANEL_RETRY_MS);
        break;
      }
    }
    this.running = false;
  }

  stop() {
    this.stopped = true;
    clearTimeout(this.retry);
  }
}

/** Fetches the panels' contents whenever the server says that they changed. */
export class PanelFeed {
  private readonly ato: Repeater;
  private readonly status: Repeater;
  private stopped = false;
  private messagesSeen: string | null = null;
  private refreshes = 0;

  constructor(private readonly dispatch: AppDispatch) {
    const signedOut = () => {
      this.dispatch(sessionEnded());
    };
    this.ato = new Repeater(() => this.loadAto(), signedOut);
    this.status = new Repeater(() => this.loadStatus(), signedOut);
  }

  receive(events: GameUpdateEvents) {
    if (events.ato_changed) {
      this.ato.request();
    }
    if (events.status_changed) {
      this.status.request();
    }
  }

  refresh() {
    // The number of messages can be the same in another campaign.
    this.messagesSeen = null;
    this.refreshes++;
    this.ato.request();
    this.status.request();
  }

  stop() {
    this.stopped = true;
    this.ato.stop();
    this.status.stop();
  }

  private async get(path: string) {
    const { data } = await backend.get(path);
    // Whoever is signed in by now may not be who asked.
    return this.stopped ? undefined : data;
  }

  private async loadAto() {
    const atos = await this.get("/ato/");
    if (atos !== undefined) {
      this.dispatch(atosLoaded(atos));
    }
  }

  private async loadStatus() {
    const refreshes = this.refreshes;
    const overview = await this.get("/overview");
    if (overview === undefined) {
      return;
    }
    this.dispatch(overviewLoaded(overview));

    const seen = `${overview?.campaign} ${overview?.message_count}`;
    if (seen !== this.messagesSeen) {
      const messages = await this.get("/messages");
      if (messages === undefined) {
        return;
      }
      this.dispatch(messagesLoaded(messages));
      if (refreshes === this.refreshes) {
        this.messagesSeen = seen;
      }
    }

    const inAppWindow = this.dispatch(
      (_: AppDispatch, getState: () => RootState) =>
        selectControlsDesktop(getState()),
    );
    if (inAppWindow) {
      const desktop = await this.get("/qt/state");
      if (desktop !== undefined) {
        this.dispatch(desktopStateLoaded(desktop));
      }
    }
  }
}
