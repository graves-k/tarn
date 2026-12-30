/** A folded list of the files that a result came from, so people can check them. */
export function SourceFiles({ sources }: { sources: string[] }) {
  return (
    <details>
      <summary>Source files ({sources.length})</summary>
      <ul>
        {sources.map((source) => (
          <li key={source}>{source}</li>
        ))}
      </ul>
    </details>
  );
}
