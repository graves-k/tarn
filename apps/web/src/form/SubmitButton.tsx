interface Props {
  label: string;
  /** What is happening now, or null when nothing is. */
  progress: string | null;
  error: string | undefined;
  /** For other reasons to wait, such as data that hasn't loaded. */
  disabled?: boolean;
}

/** A form's button and any error from it, which stay in view while the form scrolls. */
export function SubmitButton({ label, progress, error, disabled }: Props) {
  return (
    <div className="form-actions">
      {error && !progress && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <button
        type="submit"
        className="primary"
        disabled={disabled || progress !== null}
      >
        {/* Hidden from screen readers, which read the text beside it. */}
        {progress && <span className="spinner" aria-hidden />}
        {progress ?? label}
      </button>
    </div>
  );
}
