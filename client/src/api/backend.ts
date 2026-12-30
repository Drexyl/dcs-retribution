import axios from "axios";

// The app always serves this page and the API from the same origin.
export const HTTP_URL = `${window.location.origin}/api/`;

export const backend = axios.create({
  baseURL: HTTP_URL,
});

export const WEBSOCKET_URL = `${HTTP_URL.replace(/^http/, "ws")}eventstream`;

export default backend;
