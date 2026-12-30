import type { RootState } from "../app/store";
import { HTTP_URL } from "./backend";
import { noticeShown, selectControlsDesktop, sessionEnded } from "./sessionSlice";
import {
  BaseQueryFn,
  FetchArgs,
  FetchBaseQueryError,
  createApi,
  fetchBaseQuery,
} from "@reduxjs/toolkit/query/react";

const fetchFromApi = fetchBaseQuery({ baseUrl: HTTP_URL });

export function describeError(error: unknown): string {
  const detail = (error as { data?: { detail?: unknown } } | undefined)?.data
    ?.detail;
  if (typeof detail === "string") {
    return detail;
  }
  return "Something went wrong. Check your connection and try again.";
}

const baseQuery: BaseQueryFn<
  string | FetchArgs,
  unknown,
  FetchBaseQueryError
> = async (args, api, extraOptions) => {
  const url = typeof args === "string" ? args : args.url;
  // These open dialogs in the app's own window, so they mean nothing elsewhere.
  if (
    url.startsWith("/qt/") &&
    !selectControlsDesktop(api.getState() as RootState)
  ) {
    return { data: null };
  }

  const result = await fetchFromApi(args, api, extraOptions);
  const signingIn = url.startsWith("/session/");
  if (result.error?.status === 401 && !signingIn) {
    api.dispatch(sessionEnded());
  } else if (
    result.error &&
    api.type === "mutation" &&
    !signingIn &&
    // Forms in the admin panel show their own errors.
    !url.startsWith("/admin/")
  ) {
    api.dispatch(noticeShown(describeError(result.error)));
  }
  return result;
};

export const baseApi = createApi({
  baseQuery,
  endpoints: () => ({}),
});
