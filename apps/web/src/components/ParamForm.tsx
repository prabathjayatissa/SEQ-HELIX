interface JSONSchema {
  type?: string;
  title?: string;
  description?: string;
  enum?: unknown[];
  default?: unknown;
  minimum?: number;
  maximum?: number;
  anyOf?: JSONSchema[];
  properties?: Record<string, JSONSchema>;
  required?: string[];
}

interface Props {
  schema: JSONSchema | null | undefined;
  values: Record<string, unknown>;
  onChange: (values: Record<string, unknown>) => void;
  disabled?: boolean;
}

function normalise(prop: JSONSchema): JSONSchema {
  if (prop.anyOf) {
    const nonNull = prop.anyOf.find((p) => p.type !== "null");
    if (nonNull) return { ...nonNull, default: prop.default ?? nonNull.default };
  }
  return prop;
}

function label(key: string) {
  return key.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

export function ParamForm({ schema, values, onChange, disabled }: Props) {
  if (!schema?.properties) return null;
  const properties = schema.properties;

  const set = (key: string, value: unknown) => onChange({ ...values, [key]: value });

  return (
    <div className="param-grid">
      {Object.entries(properties).map(([key, rawProp]) => {
        const prop = normalise(rawProp);
        const current = key in values ? values[key] : prop.default;
        const hint = rawProp.description ?? prop.description;
        const common = { id: `param-${key}`, disabled, "aria-describedby": hint ? `hint-${key}` : undefined };

        let control;
        if (prop.enum) {
          control = (
            <select
              {...common}
              value={String(current ?? prop.enum[0])}
              onChange={(e) => set(key, e.target.value)}
            >
              {prop.enum.map((opt) => (
                <option key={String(opt)} value={String(opt)}>
                  {String(opt)}
                </option>
              ))}
            </select>
          );
        } else if (prop.type === "boolean") {
          control = (
            <select
              {...common}
              value={current === null || current === undefined ? "" : String(current)}
              onChange={(e) => set(key, e.target.value === "" ? null : e.target.value === "true")}
            >
              <option value="">auto (engine default)</option>
              <option value="true">yes</option>
              <option value="false">no</option>
            </select>
          );
        } else if (prop.type === "integer" || prop.type === "number") {
          control = (
            <input
              {...common}
              type="number"
              step={prop.type === "integer" ? 1 : "any"}
              min={prop.minimum}
              max={prop.maximum}
              value={current === null || current === undefined ? "" : String(current)}
              placeholder={prop.default === undefined ? "auto" : String(prop.default)}
              onChange={(e) => {
                const v = e.target.value;
                set(key, v === "" ? null : prop.type === "integer" ? parseInt(v, 10) : parseFloat(v));
              }}
            />
          );
        } else {
          control = (
            <input
              {...common}
              type="text"
              value={current === null || current === undefined ? "" : String(current)}
              onChange={(e) => set(key, e.target.value)}
            />
          );
        }

        return (
          <div className="param" key={key}>
            <label htmlFor={`param-${key}`}>{label(key)}</label>
            {control}
            {hint && (
              <small id={`hint-${key}`} className="muted">
                {hint}
              </small>
            )}
          </div>
        );
      })}
    </div>
  );
}
