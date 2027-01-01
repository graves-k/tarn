import { Link, Outlet } from "@tanstack/react-router";

import { Globe } from "./map/Globe";
import { MapProvider } from "./map/MapProvider";

/**
 * What every page shares: the header, the globe, and the state that connects them.
 *
 * The globe stays mounted while pages change, since starting it is slow. Pages render a `.panel`,
 * and optionally a `.results` area below the globe, which the grid puts in place.
 */
export function Layout() {
  return (
    <MapProvider>
      <div className="app">
        <header className="header">
          <h1>Tarn</h1>
          <nav aria-label="Pages">
            <Link to="/profile">Profile</Link>
            <Link to="/mosaic">Mosaic</Link>
            <Link to="/ponds">Ponds</Link>
            <Link to="/roads">Roads</Link>
          </nav>
        </header>
        {/* The current page. */}
        <Outlet />
        <Globe />
      </div>
    </MapProvider>
  );
}
