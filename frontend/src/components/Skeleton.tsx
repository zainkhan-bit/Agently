/** A loading placeholder: grey bars where content will appear, and the words for screen readers. */
export function Loading({ label, lines = 3 }: { label: string; lines?: number }) {
  return (
    <div role="status" className="flex flex-col gap-3">
      <span className="sr-only">{label}</span>
      <div aria-hidden="true" className="flex flex-col gap-3">
        <div className="skeleton h-7 w-1/3" />
        {Array.from({ length: lines }, (_, index) => (
          <div key={index} className={`skeleton h-4 ${index === lines - 1 ? "w-2/3" : "w-full"}`} />
        ))}
      </div>
    </div>
  );
}
