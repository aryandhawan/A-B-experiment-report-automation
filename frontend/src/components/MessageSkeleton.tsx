export function MessageSkeleton() {
  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-3 px-4 py-6">
      {[60, 85, 40].map((widthPercent, i) => (
        <div
          key={i}
          className="h-4 animate-pulse rounded bg-app-bg-hover"
          style={{ width: `${widthPercent}%` }}
        />
      ))}
    </div>
  )
}
