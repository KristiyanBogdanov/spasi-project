import { createTheme, type MantineColorsTuple } from "@mantine/core";
import { colors } from "../lib/colors";

const atlas = [...colors.atlas] as unknown as MantineColorsTuple;

/** Light theme only; one system font stack; nothing is loaded from another origin. */
export const theme = createTheme({
  colors: { atlas },
  primaryColor: "atlas",
  primaryShade: 7,
  black: colors.text,
  white: colors.surface,
  fontFamily: "system-ui, -apple-system, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, 'Noto Sans', sans-serif",
  headings: { fontWeight: "600" },
  defaultRadius: "sm",
  focusRing: "auto",
  respectReducedMotion: true,
  components: {
    // links inside text are underlined: they must not be recognisable by colour alone
    Anchor: { defaultProps: { underline: "always" } },
  },
});
