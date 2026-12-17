import { Checkbox, Group, Radio, Select, Textarea, TextInput } from "@mantine/core";
import type { ReactNode } from "react";

// An AE form as the API sends it (adjud/ae_form.py, docs/form-builder.md). Nothing here
// names a study's fields: the form brings them.

export type AeFieldType = "text" | "long_text" | "number" | "date" | "enum" | "multi_enum";
export type Option = { value: string; label: string };
export type AeField = {
  id: string;
  label: string;
  type: AeFieldType;
  required: boolean;
  help: string;
  options: Option[];
  validation: {
    max_length: number | null;
    min: number | null;
    max: number | null;
    integer: boolean;
    not_in_future: boolean;
  };
  source: string | null;
  cdisc: string | null;
  // adjudication forms only (P-66): how two answers are compared, and when the field shows
  comparator?: Comparator | null;
  show_if?: Record<string, string> | null;
};
export type Comparator = "exact" | "none" | { date_tolerance_days: number };
export type FormKind = "ae" | "adjudication" | "safety_assessment";
export type AeSection = { title: string; fields: AeField[] };
export type AeFormBody = {
  form_id: string;
  kind: FormKind;
  title: string;
  description: string;
  sections: AeSection[];
};
export type Value = string | number | string[] | null;

export const CHOICE_TYPES: AeFieldType[] = ["enum", "multi_enum"];
export const VARIABLE = /^[A-Za-z][A-Za-z0-9_]{0,31}$/;

/** Words for a stored value, as a person reads it. */
export function valueWords(field: AeField, value: Value): string {
  if (value === null || value === "" || (Array.isArray(value) && value.length === 0)) return "Not recorded";
  const label = (v: string) => field.options.find((o) => o.value === v)?.label ?? v;
  if (Array.isArray(value)) return value.map(label).join("; ");
  return CHOICE_TYPES.includes(field.type) ? label(String(value)) : String(value);
}

/** Long text takes the form's whole width, its label above it; every other field is one
 * row, the question on the left and its answer on the right. */
export function isWide(field: AeField): boolean {
  return field.type === "long_text";
}

/** The Mantine class names that lay out one question as a row of the form (`.qa` in
 * styles.css): label, required marker and help on the left, the input and its error on the
 * right. Kept on Mantine's own label, so the label stays tied to its input. */
export function rowClasses({ wide = false, short = false }: { wide?: boolean; short?: boolean } = {}) {
  return {
    root: wide ? "qa qa-wide" : "qa",
    label: "qa-label",
    description: "qa-help",
    error: "qa-error",
    wrapper: short ? "qa-input qa-short" : "qa-input",
  };
}

/** One field of an AE form as the Data Manager fills it in. */
export function AeFieldInput({
  field,
  value,
  onChange,
  error,
  marker,
  disabled,
}: {
  field: AeField;
  value: Value;
  onChange: (v: Value) => void;
  error?: string;
  marker?: ReactNode;
  disabled?: boolean;
}) {
  const label = (
    <>
      {field.label} {marker}
    </>
  );
  const common = {
    label,
    description: field.help || undefined,
    error,
    withAsterisk: field.required,
    disabled,
    classNames: rowClasses({ wide: isWide(field), short: field.type === "date" || field.type === "number" }),
  };
  const text = value === null || value === undefined ? "" : String(value);
  switch (field.type) {
    case "long_text":
      return (
        <Textarea
          {...common}
          value={text}
          onChange={(e) => onChange(e.currentTarget.value)}
          autosize
          minRows={2}
        />
      );
    case "number":
      return (
        <TextInput
          {...common}
          inputMode="decimal"
          value={text}
          onChange={(e) => onChange(e.currentTarget.value)}
        />
      );
    case "date":
      return <TextInput {...common} type="date" value={text} onChange={(e) => onChange(e.currentTarget.value)} />;
    case "enum":
      if (field.options.length > 5)
        return (
          <Select
            {...common}
            data={field.options}
            value={text || null}
            onChange={(v) => onChange(v)}
            clearable={!field.required}
          />
        );
      return (
        <Radio.Group {...common} value={text || null} onChange={(v) => onChange(v)}>
          <Group gap="lg" mt={6}>
            {field.options.map((o) => (
              <Radio key={o.value} value={o.value} label={o.label} disabled={disabled} />
            ))}
          </Group>
        </Radio.Group>
      );
    case "multi_enum":
      return (
        <Checkbox.Group {...common} value={Array.isArray(value) ? value : []} onChange={(v) => onChange(v)}>
          <Group gap="lg" mt={6} style={{ rowGap: 4 }}>
            {field.options.map((o) => (
              <Checkbox key={o.value} value={o.value} label={o.label} disabled={disabled} />
            ))}
          </Group>
        </Checkbox.Group>
      );
    default:
      return (
        <TextInput {...common} value={text} onChange={(e) => onChange(e.currentTarget.value)} />
      );
  }
}
