// Cesium's types don't declare that its providers extend ImageryProvider and TerrainProvider.
/* eslint-disable @typescript-eslint/no-unsafe-class-instance-assignment */
import {
  buildModuleUrl,
  Credit,
  CustomHeightmapTerrainProvider,
  EllipsoidTerrainProvider,
  OpenStreetMapImageryProvider,
  ProviderViewModel,
  UrlTemplateImageryProvider,
  WebMercatorTilingScheme,
} from "cesium";

import { readPng } from "./png";
import { readHeights, TILE_HEIGHTS } from "./terrarium";

// Everything here is free and needs no key. Each source asks for its credit to be shown, and
// `new Credit(html, true)` keeps one visible on the globe instead of behind a link.

const link = (url: string, text: string) =>
  `<a href="${url}" target="_blank">${text}</a>`;

/** One of the pictures that come with Cesium. */
const icon = (name: string) => buildModuleUrl(`Widgets/Images/${name}.png`);

/** The default map. */
export const STREET_MAP = new ProviderViewModel({
  name: "Street map",
  tooltip: "Roads and place names, worldwide.",
  iconUrl: icon("ImageryProviders/openStreetMap"),
  creationFunction: () =>
    new OpenStreetMapImageryProvider({
      url: "https://tile.openstreetmap.org/",
      // Cesium's own credit is outdated.
      credit: new Credit(
        `© ${link("https://www.openstreetmap.org/copyright", "OpenStreetMap contributors")}`,
        true,
      ),
    }),
});

/** The choices for the map in Cesium's layer picker. */
export const IMAGERY = [
  STREET_MAP,
  new ProviderViewModel({
    name: "Satellite, US",
    tooltip:
      "Aerial photos of the United States, with about 2 m per pixel. Other countries are blurry.",
    iconUrl: icon("ImageryProviders/blueMarble"),
    creationFunction: () =>
      new UrlTemplateImageryProvider({
        url: "https://basemap.nationalmap.gov/arcgis/rest/services/USGSImageryOnly/MapServer/tile/{z}/{y}/{x}",
        maximumLevel: 16,
        credit: new Credit(
          `Imagery: USDA, ${link("https://www.usgs.gov/programs/national-geospatial-program/national-map", "USGS The National Map")}`,
          true,
        ),
      }),
  }),
  new ProviderViewModel({
    name: "Satellite, world",
    tooltip:
      "Satellite images of the whole world from 2016, with 10 m per pixel.",
    iconUrl: icon("ImageryProviders/sentinel-2"),
    creationFunction: () =>
      new UrlTemplateImageryProvider({
        // Only the 2016 images allow commercial use. Later years don't.
        url: "https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless_3857/default/g/{z}/{y}/{x}.jpg",
        maximumLevel: 14,
        credit: new Credit(
          `${link("https://cloudless.eox.at", "EOxCloudless")} by ${link("https://eox.at", "EOX IT Services GmbH")} (Contains modified Copernicus Sentinel data 2016), ${link("https://creativecommons.org/licenses/by/4.0/", "CC BY 4.0")}`,
          true,
        ),
      }),
  }),
];

/** The most detailed tiles there are, with a height about every 5 m. */
const MAX_TERRAIN_LEVEL = 15;

/**
 * Hills and valleys, from Mapzen's Terrain Tiles on AWS.
 *
 * Heights are above sea level, but Cesium takes them as above its smooth globe. That moves all of
 * the ground up or down by up to 100 m. It doesn't show, because everything drawn lies on the ground.
 */
function createTerrain() {
  const provider = new CustomHeightmapTerrainProvider({
    width: TILE_HEIGHTS,
    height: TILE_HEIGHTS,
    tilingScheme: new WebMercatorTilingScheme(),
    callback: loadHeights,
    credit: new Credit(
      `Terrain: ${link("https://github.com/tilezen/joerd/blob/master/docs/attribution.md", "Mapzen")}.
    United States 3DEP and global GMTED2010 and SRTM data courtesy of the U.S. Geological Survey;
    ArcticDEM created from DigitalGlobe, Inc., imagery and funded under National Science Foundation
    awards 1043681, 1559691, and 1542736; Australia © Commonwealth of Australia (Geoscience
    Australia) 2017; Austria © offene Daten Österreichs – Digitales Geländemodell (DGM) Österreich;
    Canada contains information licensed under the Open Government Licence – Canada; Europe produced
    using Copernicus data and information funded by the European Union - EU-DEM layers; global ETOPO1
    U.S. National Oceanic and Atmospheric Administration; Mexico source: INEGI, Continental relief,
    2016; New Zealand Copyright 2011 Crown copyright (c) Land Information New Zealand and the New
    Zealand Government (All rights reserved); Norway © Kartverket; United Kingdom © Environment
    Agency copyright and/or database right 2015. All rights reserved.`,
    ),
  });
  // Cesium stretches the last tiles when it zooms in further, instead of asking for more.
  provider.getTileDataAvailable = (_x, _y, level) => level <= MAX_TERRAIN_LEVEL;
  return provider;
}

/** The default ground. */
export const FLAT = new ProviderViewModel({
  name: "Flat",
  tooltip: "A smooth globe, without hills.",
  iconUrl: icon("TerrainProviders/Ellipsoid"),
  creationFunction: () => new EllipsoidTerrainProvider(),
});

/** The choices for the ground in Cesium's layer picker. */
export const TERRAIN = [
  FLAT,
  new ProviderViewModel({
    name: "3D terrain",
    tooltip:
      "Hills and valleys, worldwide. Hold Ctrl and drag to tilt the view.",
    iconUrl: icon("TerrainProviders/CesiumWorldTerrain"),
    creationFunction: createTerrain,
  }),
];

async function loadHeights(x: number, y: number, level: number) {
  const response = await fetch(
    `https://s3.amazonaws.com/elevation-tiles-prod/terrarium/${[level, x, y].join("/")}.png`,
  );
  if (!response.ok)
    throw new Error(`No terrain tile (${String(response.status)})`);
  return readHeights(await readPng(await response.arrayBuffer()), level);
}
