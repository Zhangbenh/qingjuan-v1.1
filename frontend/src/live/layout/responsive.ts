/** Shared layout bands.
 *  Phone <=767, tablet 768–1023, desktop >=1024 (unchanged).
 *  Teachers use body.qj-compact. Students use body.qj-student and never the compact shell.
 */

export const PHONE_MAX = 767;
export const TABLET_MAX = 1023;
export const DESKTOP_MIN = 1024;
export const SIDEBAR_EXPANDED = "224px";
export const SIDEBAR_COLLAPSED = "72px";

export type ViewportBand = "phone" | "tablet" | "desktop";

export function viewportBand(width: number): ViewportBand {
  if (width <= PHONE_MAX) return "phone";
  if (width <= TABLET_MAX) return "tablet";
  return "desktop";
}

/** Content offset. Phone drawer does not consume width. Tablet starts collapsed. */
export function teacherSidebarWidth(band: ViewportBand, desktopCollapsed: boolean, tabletExpanded: boolean): string {
  if (band === "phone") return "0px";
  if (band === "tablet") return tabletExpanded ? SIDEBAR_EXPANDED : SIDEBAR_COLLAPSED;
  return desktopCollapsed ? SIDEBAR_COLLAPSED : SIDEBAR_EXPANDED;
}

export function navDrawerVisible(band: ViewportBand, requested: boolean): boolean {
  return band === "phone" && requested;
}

/** Compact shell is the teacher/admin/login layout. Students never opt into it. */
export function compactShellEnabled(principalKey: string | null, liveStudent: boolean): boolean {
  if (liveStudent) return false;
  if (principalKey?.endsWith(":student")) return false;
  return true;
}

/** Student shell is the phone/tablet frame for student routes and a signed-in student. */
export function studentShellEnabled(principalKey: string | null, liveStudent: boolean): boolean {
  if (liveStudent) return true;
  return principalKey?.endsWith(":student") === true;
}

export type DialogFrame = "fullscreen" | "capped" | "desktop";

export function dialogFrame(band: ViewportBand): DialogFrame {
  if (band === "phone") return "fullscreen";
  if (band === "tablet") return "capped";
  return "desktop";
}

/** Tablet dialog width is min(original, 92vw). Phone is the full viewport. */
export function dialogWidth(originalPx: number, viewport: number, band: ViewportBand): number {
  if (band === "phone") return viewport;
  if (band === "tablet") return Math.min(originalPx, viewport * 0.92);
  return originalPx;
}

/** Phone drawers are full width. Tablet is min(original, 90vw). */
export function drawerWidth(originalPx: number, viewport: number, band: ViewportBand): number {
  if (band === "phone") return viewport;
  if (band === "tablet") return Math.min(originalPx, viewport * 0.9);
  return originalPx;
}
