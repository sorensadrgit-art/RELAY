import { useId } from "react";

/** A labelled switch; the native checkbox keeps keyboard and screen-reader behaviour. */
export function Toggle({
  label,
  description,
  checked,
  onChange,
}: {
  label: string;
  description?: string;
  checked: boolean;
  onChange: (next: boolean) => void;
}) {
  const id = useId();
  return (
    <div className="flex min-h-11 items-center justify-between gap-4">
      <div className="flex flex-col">
        <label htmlFor={id} className="font-medium">
          {label}
        </label>
        {description && (
          <p id={`${id}-desc`} className="text-sm text-muted">
            {description}
          </p>
        )}
      </div>
      <input
        id={id}
        type="checkbox"
        role="switch"
        aria-describedby={description ? `${id}-desc` : undefined}
        checked={checked}
        onChange={(e) => onChange(e.target.checked)}
        className="box-content h-6 w-11 shrink-0 cursor-pointer appearance-none rounded-full bg-elevated bg-clip-content py-2.5 transition-colors before:block before:h-5 before:w-5 before:translate-x-0.5 before:translate-y-0.5 before:rounded-full before:bg-muted before:transition-transform checked:bg-accent checked:before:translate-x-5.5 checked:before:bg-background"
        className="h-6 w-11 shrink-0 cursor-pointer appearance-none rounded-full bg-elevated transition-colors before:block before:h-5 before:w-5 before:translate-x-0.5 before:translate-y-0.5 before:rounded-full before:bg-muted before:transition-transform checked:bg-accent checked:before:translate-x-5.5 checked:before:bg-background"
      />
    </div>
  );
}
