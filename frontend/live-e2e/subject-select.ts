import { expect, type Locator, type Page } from "@playwright/test";

/** Visible SubjectSelect. The inner combobox name is the form label, with Element Plus's required asterisk. */
export function subjectField(scope: Page | Locator, label: string) {
  const combo = scope.getByRole("combobox", { name: new RegExp(`^\\*?${label}$`) });
  return combo.locator("xpath=ancestor::div[contains(@class,'subject-field')][1]");
}

/** Open a SubjectSelect and choose one fixed subject. Options render outside the dialog. */
export async function chooseSubject(field: Locator, subject: string) {
  const page = field.page();
  const combo = field.locator("[role=combobox]");
  await expect(field).toBeVisible();
  await field.click();
  const option = page.getByRole("option", { name: subject, exact: true });
  await expect(option).toBeVisible();
  await option.click();
  await expect(field).toContainText(subject);
  if ((await combo.getAttribute("aria-expanded")) === "true") await combo.press("Escape");
  await expect(combo).toHaveAttribute("aria-expanded", "false");
}
