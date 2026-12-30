import { Link, Outlet } from "@tanstack/react-router";

import { Globe } from "./map/Globe";
import { MapProvider } from "./map/MapProvider";

/**
 * The globe stays mounted while pages change. Pages render a `.panel`, and optionally a
 * `.results` area below the globe, which the grid puts in place.
 */
export function Layout() {
  return (
    <MapProvider>
      <div className="app">
        <header className="header">
          <h1>Tarn</h1>
          <nav aria-label="Pages">
            <Link to="/profile">Profile</Link>
            <Link to="/export">Mosaic</Link>
            <Link to="/ponds">Ponds</Link>
          </nav>
        </header>
        <Outlet />
        <Globe />
      </div>
    </MapProvider>
  );
}
