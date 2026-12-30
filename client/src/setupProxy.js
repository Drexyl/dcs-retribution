// Used by `npm start` only. Sends API calls from the development server to the app, so
// the browser sees a single origin, as it does in a real build.
const { createProxyMiddleware } = require("http-proxy-middleware");

module.exports = function (app) {
  app.use(
    createProxyMiddleware("/api", {
      target: "http://[::1]:16880",
      changeOrigin: true,
      ws: true,
    })
  );
};
