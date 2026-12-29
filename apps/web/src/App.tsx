import { DatasetList } from "./DatasetList";
import { Globe } from "./Globe";

export function App() {
  return (
    <div className="app">
      <aside className="panel">
        <h1>Tarn</h1>
        <DatasetList />
      </aside>
      <main className="globe">
        <Globe />
      </main>
    </div>
  );
}
