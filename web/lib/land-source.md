# land.json

About 1,700 points on land, evenly spaced over the globe, as `[longitude, latitude]` in degrees.
They come from Natural Earth's public-domain land outline (`world-atlas`, `land-110m.json`): a Fibonacci
sphere of points, keeping the ones for which `d3-geo`'s `geoContains` is true. Used only to draw the globe.
