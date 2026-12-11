/** Where the Portline web app lives. Override with VITE_PORTLINE_WEB_URL on the static site. */
export const PORTLINE_WEB_URL = (import.meta.env.VITE_PORTLINE_WEB_URL || "https://portline-web.onrender.com").replace(/\/$/, "");

/** A link that opens Portline in a new tab, marked with the slanted arrow. */
export function PortlineLink({ children = "Open Portline" }: { children?: string }) {
  return (
    <a href={PORTLINE_WEB_URL} target="_blank" rel="noopener noreferrer" className="font-semibold text-accent underline-offset-2 hover:underline">
      {children} ↗
    </a>
  );
}
