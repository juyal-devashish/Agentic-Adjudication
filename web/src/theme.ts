import { createTheme, type MantineColorsTuple } from "@mantine/core";

// docs/ui-design-plan.md: form paper, stamp violet, blue-black ink. True black is kept for
// the synthetic-data band, the current step on the rail and redaction bars.
const stamp: MantineColorsTuple = [
  "#f1effa", "#e0dcf3", "#bfb7e6", "#9d91d8", "#7f6fcc",
  "#6a59c3", "#4a3aa0", "#3f3189", "#352972", "#2a205b",
];
const paper: MantineColorsTuple = [
  "#fafbfb", "#edf1f3", "#dde5e9", "#c9d3d9", "#a9b6be",
  "#86949d", "#5b6770", "#4a565f", "#323d46", "#1c2833",
];

export const theme = createTheme({
  primaryColor: "stamp",
  primaryShade: 6,
  colors: { stamp, gray: paper },
  black: "#1c2833",
  white: "#fafbfb",
  fontFamily: "'Public Sans', system-ui, sans-serif",
  headings: {
    fontFamily: "'Public Sans', system-ui, sans-serif",
    fontWeight: "700",
    sizes: {
      h1: { fontSize: "2.25rem", lineHeight: "1.15" },
      h2: { fontSize: "1.5rem", lineHeight: "1.25" },
      h3: { fontSize: "1.3125rem", lineHeight: "1.3" },
      h4: { fontSize: "1rem", lineHeight: "1.4" },
    },
  },
  fontSizes: { xs: "0.8125rem", sm: "0.875rem", md: "1rem", lg: "1.3125rem", xl: "1.5rem" },
  defaultRadius: 2,
  radius: { xs: "2px", sm: "2px", md: "4px", lg: "6px", xl: "8px" },
  cursorType: "pointer",
  focusRing: "auto",
  components: {
    Button: { defaultProps: { radius: 2 } },
    Modal: { defaultProps: { radius: 4, centered: true, overlayProps: { backgroundOpacity: 0.45 } } },
    Table: { defaultProps: { verticalSpacing: 8, horizontalSpacing: 12 } },
  },
});
