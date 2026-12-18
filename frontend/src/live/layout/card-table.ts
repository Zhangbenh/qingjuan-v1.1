/** Phone tables become labelled cards. The labels come from the header cells. */

export function cardLabelList(headers: readonly string[], count: number): string[] {
  return Array.from({ length: Math.max(0, count) }, (_, index) => headers[index] ?? "");
}

export function applyCardLabels(table: Element): void {
  const header = table.querySelector(".el-table__header-wrapper");
  const body = table.querySelector(".el-table__body-wrapper");
  if (!header || !body) return;
  const headers = [...header.querySelectorAll("thead th .cell")].map((cell) => cell.textContent?.replace(/\s+/g, " ").trim() ?? "");
  body.querySelectorAll("tbody tr").forEach((row) => {
    const cells = [...row.children].filter((node): node is HTMLElement => node instanceof HTMLElement && node.tagName === "TD");
    cells.forEach((cell, index) => {
      const content = cell.querySelector(".cell");
      if (!content) return;
      const label = cardLabelList(headers, cells.length)[index] ?? "";
      if (content.getAttribute("data-label") !== label) content.setAttribute("data-label", label);
    });
  });
}

export function watchCardTables(root: ParentNode): () => void {
  let frame = 0;
  const run = () => {
    frame = 0;
    root.querySelectorAll(".el-table").forEach((table) => applyCardLabels(table));
  };
  const schedule = () => {
    if (frame) return;
    frame = requestAnimationFrame(run);
  };
  const observer = new MutationObserver(schedule);
  observer.observe(root, { childList: true, subtree: true, characterData: true });
  schedule();
  return () => {
    observer.disconnect();
    if (frame) cancelAnimationFrame(frame);
  };
}
