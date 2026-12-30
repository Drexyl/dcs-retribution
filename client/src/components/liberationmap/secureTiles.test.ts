import "./secureTiles";
import { basemapLayer } from "esri-leaflet";

test("map tiles are always requested over HTTPS", () => {
  const layer = basemapLayer("ImageryClarity") as unknown as { _url: string };
  expect(layer._url).toMatch(/^https:\/\//);
});
