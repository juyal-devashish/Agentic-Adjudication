import { createTheme, defaultVariantColorsResolver, type MantineColorsTuple, type VariantColorsResolver } from "@mantine/core";

// docs/ui-design-plan.md: signal orange on a navy frame. Orange fills carry dark ink text
// (white on this orange fails contrast); orange as text on white uses the deeper shade 7.
const signal: MantineColorsTuple = [
  "#fff3eb", "#ffe1cc", "#ffc29b", "#ffa064", "#ff8538",
  "#ff6b1a", "#ec5a0b", "#c2470a", "#9b3807", "#772a04",
];
const slate: MantineColorsTuple = [
  "#f7f9fc", "#eef1f7", "#e0e6f0", "#cad2e1", "#a6b1c6",
  "#7f8ba5", "#56627c", "#414c65", "#273250", "#141b2d",
];

// Text in the outline, light and subtle variants uses the deep shade, so orange words stay
// readable on white; filled controls keep the bright shade.
const variantColorResolver: VariantColorsResolver = (input) => {
  const out = defaultVariantColorsResolver(input);
  const primary = !input.color || input.color === "signal";
  if (primary && ["outline", "subtle", "light", "transparent"].includes(input.variant ?? "")) {
    return { ...out, color: "var(--mantine-color-signal-7)", border: input.variant === "outline" ? "1px solid var(--mantine-color-signal-7)" : out.border };
  }
  return out;
};

export const theme = createTheme({
  primaryColor: "signal",
  primaryShade: 5,
  autoContrast: true,
  luminanceThreshold: 0.3,
  colors: { signal, gray: slate },
  black: "#141b2d",
  white: "#ffffff",
  variantColorResolver,
  fontFamily: "'Public Sans', system-ui, sans-serif",
  // One compact scale for a tool used all day (docs/ui-design-plan.md, "Scale"): 14px body,
  // 4px spacing steps. styles.css mirrors it as --text-* and --space-*.
  headings: {
    fontFamily: "'Public Sans', system-ui, sans-serif",
    fontWeight: "700",
    sizes: {
      h1: { fontSize: "1.5rem", lineHeight: "1.2" },
      h2: { fontSize: "1.125rem", lineHeight: "1.3" },
      h3: { fontSize: "1rem", lineHeight: "1.35" },
      h4: { fontSize: "0.875rem", lineHeight: "1.4" },
    },
  },
  fontSizes: { xs: "0.75rem", sm: "0.8125rem", md: "0.875rem", lg: "1rem", xl: "1.125rem" },
  spacing: { xs: "0.25rem", sm: "0.5rem", md: "0.75rem", lg: "1rem", xl: "1.5rem" },
  lineHeights: { xs: "1.4", sm: "1.45", md: "1.5", lg: "1.5", xl: "1.4" },
  defaultRadius: 4,
  radius: { xs: "2px", sm: "4px", md: "6px", lg: "8px", xl: "12px" },
  cursorType: "pointer",
  focusRing: "auto",
  components: {
    Button: { defaultProps: { radius: 4 }, styles: { root: { fontWeight: 700 } } },
    Modal: { defaultProps: { radius: 6, centered: true, overlayProps: { backgroundOpacity: 0.55, color: "#141b2d" } } },
    Table: { defaultProps: { verticalSpacing: 6, horizontalSpacing: 10 } },
    Input: { defaultProps: { size: "sm" } },
    InputWrapper: { styles: { label: { fontWeight: 600, marginBottom: 2 } } },
    Pagination: { defaultProps: { autoContrast: true } },
  },
});
