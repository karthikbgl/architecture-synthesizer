import React, { useMemo } from "react";
import type { PluginDescriptor } from "../types/api";
import { isSensitiveField, resolveFieldType } from "../utils/format";

interface PluginConfigFormProps {
  descriptor: PluginDescriptor;
  value: Record<string, unknown>;
  onChange: (next: Record<string, unknown>) => void;
  disabled?: boolean;
}

export const PluginConfigForm: React.FC<PluginConfigFormProps> = ({
  descriptor,
  value,
  onChange,
  disabled = false,
}) => {
  const fields = useMemo(
    () => Object.entries(descriptor.config_schema.properties ?? {}),
    [descriptor.config_schema.properties]
  );
  const required = useMemo(
    () => new Set(descriptor.config_schema.required ?? []),
    [descriptor.config_schema.required]
  );

  if (fields.length === 0) {
    return (
      <p className="muted">
        No additional configuration required for {descriptor.display_name}.
      </p>
    );
  }

  const updateField = (key: string, nextVal: unknown): void => {
    const next = { ...value };
    if (nextVal === "" && !required.has(key)) {
      delete next[key];
    } else {
      next[key] = nextVal;
    }
    onChange(next);
  };

  return (
    <fieldset disabled={disabled}>
      {fields.map(([fieldKey, prop]) => {
        const fType = resolveFieldType(prop);
        const label = prop.title ?? fieldKey;
        const current = value[fieldKey];
        const isReq = required.has(fieldKey);

        if (fType === "boolean") {
          return (
            <label key={fieldKey}>
              <input
                type="checkbox"
                role="switch"
                checked={Boolean(current ?? prop.default ?? false)}
                onChange={(e) => updateField(fieldKey, e.target.checked)}
              />
              {label}
              {prop.description ? <small className="muted"> — {prop.description}</small> : null}
            </label>
          );
        }

        if (fType === "integer" || fType === "number") {
          return (
            <label key={fieldKey}>
              {label} {isReq ? "*" : ""}
              <input
                type="number"
                value={
                  current !== undefined && current !== null
                    ? String(current)
                    : String(prop.default ?? "")
                }
                onChange={(e) => updateField(fieldKey, Number(e.target.value))}
              />
              {prop.description ? <small className="muted">{prop.description}</small> : null}
            </label>
          );
        }

        if (fType === "array") {
          const textVal = Array.isArray(current) ? current.join(", ") : "";
          return (
            <label key={fieldKey}>
              {label} (comma-separated)
              <input
                type="text"
                value={textVal}
                placeholder="item1, item2"
                onChange={(e) =>
                  updateField(
                    fieldKey,
                    e.target.value
                      .split(",")
                      .map((s) => s.trim())
                      .filter(Boolean)
                  )
                }
              />
              {prop.description ? <small className="muted">{prop.description}</small> : null}
            </label>
          );
        }

        return (
          <label key={fieldKey}>
            {label} {isReq ? "*" : ""}
            <input
              type={isSensitiveField(fieldKey) ? "password" : "text"}
              required={isReq}
              value={current !== undefined && current !== null ? String(current) : ""}
              placeholder={prop.description ?? ""}
              onChange={(e) => updateField(fieldKey, e.target.value)}
            />
            {prop.description ? <small className="muted">{prop.description}</small> : null}
          </label>
        );
      })}
    </fieldset>
  );
};
