export function Skeleton({ label, compact = false }: { label: string; compact?: boolean }) {
  return (
    <div role="status" aria-label={label} className={'card pb-skeleton' + (compact ? ' compact' : '')}>
      <div aria-hidden="true">
        <span /><span />
        {!compact && <><span /><span /><span /></>}
      </div>
    </div>
  )
}
