import { BasemapLayer } from "esri-leaflet";

// esri-leaflet asks for tiles over plain HTTP when the page itself uses it, as the
// app's own window does. Always use HTTPS: the tile servers support it, and our
// content security policy allows nothing else.
type Tiles = Record<string, { urlTemplate: string }>;

const { TILES } = BasemapLayer as unknown as { TILES: Tiles };
for (const basemap of Object.values(TILES)) {
  basemap.urlTemplate = basemap.urlTemplate.replace(/^http:/, "https:");
}

export {};
