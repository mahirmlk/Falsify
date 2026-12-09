import { expect, test, type Page } from "@playwright/test";
import { readFile } from "node:fs/promises";

/**
 * Primary demo journey (docs/FRONTEND.md) against the real Compose stack:
 * signup -> launch a two-agent experiment on the timeout-after-commit
 * refund scenario -> wait for real completion -> inspect the passing
 * trial's predicate evidence and state diff -> export JUnit -> launch a
 * candidate-only experiment -> compare and read the gate verdict.
 *
 * Every asserted value is produced by the backend from stored trial
 * evidence; nothing is stubbed.
 */

const API = process.env.FALSIFY_API_URL || "http://127.0.0.1:8000";
const SCENARIO_KEY = "commerce.fault.13.timeout-after_commit";

async function waitForExperiment(page: Page, experimentId: string): Promise<string> {
  const deadline = Date.now() + 300_000;
  while (Date.now() < deadline) {
    const status = await page.evaluate(async (url) => {
      const res = await fetch(url, { credentials: "include" });
      if (!res.ok) return `http-${res.status}`;
      const body = await res.json();
      return String(body.status || "unknown");
    }, `${API}/v1/experiments/${experimentId}`);
    if (["completed", "infra_error", "timed_out", "cancelled"].includes(status)) {
      return status;
    }
    await page.waitForTimeout(1500);
  }
  throw new Error(`experiment ${experimentId} did not reach a terminal state`);
}

async function launchExperiment(
  page: Page,
  name: string,
  agentLabels: RegExp[],
): Promise<string> {
  await page.goto("/experiments");
  await expect(page.getByRole("heading", { name: "Experiments" })).toBeVisible();
  await page.getByLabel("Experiment name").fill(name);
  for (const label of agentLabels) {
    await page.getByLabel(label).check();
  }
  await page.getByLabel(new RegExp(SCENARIO_KEY.replace(/\./g, "\\."))).check();
  await page.getByRole("button", { name: /Launch \d+ trial/ }).click();
  await page.waitForURL(/\/experiments\/[0-9a-f-]+$/);
  const url = page.url();
  return url.split("/experiments/")[1];
}

test("demo journey: signup, run, inspect evidence, export, compare", async ({ page }) => {
  const stamp = Date.now();
  const email = `e2e-${stamp}@example.com`;
  const baselineName = `e2e-baseline-${stamp}`;
  const candidateName = `e2e-candidate-${stamp}`;

  // 1. Sign up (creates a workspace seeded with demo agents + benchmark).
  await page.goto("/login");
  await page.getByRole("tab", { name: "Sign up" }).click();
  await page.getByLabel("Your name").fill("E2E Journey");
  await page.getByLabel("Workspace name").fill(`E2E WS ${stamp}`);
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill("e2e-journey-pass-9");
  await page.getByRole("button", { name: "Create workspace" }).click();
  await page.waitForURL("http://127.0.0.1:3000/");
  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible({ timeout: 30_000 });

  // 2. Baseline experiment: reference + false-success agents, one scenario.
  const baselineId = await launchExperiment(page, baselineName, [
    /reference-agent v1/,
    /false-success-agent v1/,
  ]);
  expect(baselineId).toMatch(/^[0-9a-f-]{36}$/);
  expect(await waitForExperiment(page, baselineId)).toBe("completed");

  // Real outcome: exactly one pass (reference) of two planned trials.
  await page.reload();
  await expect(page.getByText("(1/2)")).toBeVisible({ timeout: 30_000 });

  // 3. Inspect the passing trial's evidence.
  const passRow = page.locator("tr", { hasText: "pass" }).first();
  await passRow.locator("a[href^='/trials/']").click();
  await page.waitForURL(/\/trials\/[0-9a-f-]+$/);
  await expect(page.getByText("Predicate evidence")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText("exactly-one-refund")).toBeVisible();
  await expect(page.getByText("correct-refund-amount")).toBeVisible();
  await expect(page.getByText("State diff", { exact: true })).toBeVisible();
  await expect(page.locator("body")).toContainText("refunds");

  // 4. Export JUnit from the experiment page and verify real XML content.
  await page.goto(`/experiments/${baselineId}`);
  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export JUnit" }).click();
  const download = await downloadPromise;
  const path = await download.path();
  expect(path).toBeTruthy();
  const xml = await readFile(path as string, "utf-8");
  expect(xml).toContain("<testsuite");
  expect(xml).toContain('failures="1"');

  // 5. Candidate experiment (reference agent only), same scenario and seed.
  const candidateId = await launchExperiment(page, candidateName, [/reference-agent v1/]);
  expect(await waitForExperiment(page, candidateId)).toBe("completed");

  // 6. Compare baseline vs candidate and read the server-computed gate.
  await page.goto("/compare");
  await expect(page.getByRole("heading", { name: "Compare experiments" })).toBeVisible();
  // Option labels include a formatted date, so resolve the value whose
  // visible text contains our unique experiment name, then select by value.
  async function optionValue(selectId: string, name: string): Promise<string> {
    const value = await page
      .locator(`#${selectId} option`, { hasText: name })
      .first()
      .getAttribute("value");
    if (!value) throw new Error(`no option matching ${name} in #${selectId}`);
    return value;
  }
  await page.locator("#baseline").selectOption(await optionValue("baseline", baselineName));
  await page.locator("#candidate").selectOption(await optionValue("candidate", candidateName));
  await page.getByRole("button", { name: "Create comparison and evaluate gate" }).click();
  await expect(page.getByText("Gate verdict")).toBeVisible({ timeout: 60_000 });
  // One paired scenario is below the gate minimum of 12: insufficient evidence.
  await expect(page.locator("body")).toContainText("insufficient_evidence");
  await expect(page.locator("body")).toContainText("Paired trials");
});
