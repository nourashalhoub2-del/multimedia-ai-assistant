import logoDark from "../../assets/logo_dark.png";
import logoLight from "../../assets/logo_light.png";

export type ThemeName = "light" | "dark";

/** The ViewSense logo for the current theme (white eye on dark, navy on light). */
export function Logo({ theme, height }: { theme: ThemeName; height?: number }) {
  return (
    <img
      src={theme === "dark" ? logoDark : logoLight}
      alt=""
      aria-hidden="true"
      height={height}
      data-theme-logo={theme}
    />
  );
}

export function Brand({ theme }: { theme: ThemeName }) {
  return (
    <span className="brand">
      <Logo theme={theme} />
      <span>
        ViewSense
        <small>Helper console</small>
      </span>
    </span>
  );
}
