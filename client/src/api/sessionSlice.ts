import type { RootState } from "../app/store";
import type { Permission, Session } from "./_liberationApi";
import { PayloadAction, createSlice } from "@reduxjs/toolkit";

interface SessionState {
  session: Session | null;
  // Whether the server has told us yet if we are signed in.
  checked: boolean;
  // A short message about something that didn't work.
  notice: string | null;
}

const initialState: SessionState = {
  session: null,
  checked: false,
  notice: null,
};

const sessionSlice = createSlice({
  name: "session",
  initialState,
  reducers: {
    sessionStarted(state, action: PayloadAction<Session | null>) {
      state.session = action.payload;
      state.checked = true;
      state.notice = null;
    },
    sessionEnded(state) {
      if (state.session !== null) {
        state.notice = "You have been signed out. Sign in again to continue.";
      }
      state.session = null;
      state.checked = true;
    },
    noticeShown(state, action: PayloadAction<string>) {
      state.notice = action.payload;
    },
    noticeDismissed(state) {
      state.notice = null;
    },
  },
});

export const { sessionStarted, sessionEnded, noticeShown, noticeDismissed } =
  sessionSlice.actions;

export const selectSession = (state: RootState) => state.session.session;
export const selectSessionChecked = (state: RootState) => state.session.checked;
export const selectNotice = (state: RootState) => state.session.notice;

export const selectCan = (permission: Permission) => (state: RootState) =>
  state.session.session?.permissions.includes(permission) ?? false;

// True only in the app's own window, where the map can open the app's dialogs.
export const selectControlsDesktop = (state: RootState) =>
  state.session.session?.desktop === true && selectCan("administer")(state);

// Red's players see Blue as the enemy. The admin keeps Blue's point of view.
export const selectIsRedSide = (state: RootState) =>
  state.session.session?.side === "Red";

export default sessionSlice.reducer;
