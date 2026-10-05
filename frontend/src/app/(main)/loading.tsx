export default function MainLoading() {
  return (
    <div role="status" aria-label="Loading page" className="mx-auto w-full max-w-6xl animate-pulse space-y-6 py-3">
      <span className="sr-only">Loading page…</span>
      <div className="h-8 w-56 rounded bg-muted" />
      <div className="h-4 max-w-xl rounded bg-muted" />
      <div className="mt-8 space-y-3 border-y border-border py-5">
        <div className="h-20 rounded bg-muted" />
        <div className="h-20 rounded bg-muted" />
        <div className="h-20 rounded bg-muted" />
      </div>
    </div>
  );
}
