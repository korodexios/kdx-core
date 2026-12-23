import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

import { App } from "./App";
import { fakeDaemon } from "./kdx/testing";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  document.documentElement.removeAttribute("style");
});

async function open(address: string, role = "admin") {
  const daemon = fakeDaemon(role);
  window.history.replaceState(null, "", address); // no hashchange: the page opens at this address
  const { container } = render(<App />);
  await screen.findByText(`owner · ${role}`);
  const find = (selector: string) => container.querySelector(selector) as HTMLElement;
  const all = (selector: string) => [...container.querySelectorAll<HTMLElement>(selector)];
  const row = async (name: string) => (await screen.findByText(name)).closest("tr") as HTMLElement;
  return { daemon, container, find, all, row };
}

test("bubbles say what waits, on the area and on its screen, also in words", async () => {
  const { find, all } = await open("#/shop/facts");
  await waitFor(() => expect(find('[data-area="shop"] .bubble')).toBeInTheDocument());
  const area = find('[data-area="shop"]');
  expect(area.querySelector(".bubble")).toHaveClass("state-error");
  expect(area.querySelector(".bubble")).toHaveTextContent("3");
  expect(area).toHaveAttribute("aria-label", "Shop: Errors: 2, Waiting for you: 1");
  expect(all('.side [data-panel="orders"] .bubble').map((node) => node.textContent)).toEqual(["2", "1"]);
  expect(all('.side [data-panel="facts"] .bubble')).toEqual([]);
});

test("a table with states: drawn as declared, coloured and sorted only when asked", async () => {
  const { daemon, find, all, row } = await open("#/shop/orders");
  await row("Ann");
  const names = () => all("tbody tr").map((node) => node.getAttribute("aria-label"));
  expect(names()).toEqual(["Ann", "Bob", "Cid"]);
  expect(find("tbody")).not.toHaveClass("tinted");
  expect(find("tbody .chip")).toHaveClass("state-waiting"); // the chip reads the panel's own words
  fireEvent.click(screen.getByLabelText("Colour rows by state"));
  await waitFor(() => expect(find("tbody")).toHaveClass("tinted"));
  expect(await row("Ann")).toHaveClass("state-waiting");
  expect(await row("Ann")).toHaveTextContent("State: Waiting.");
  fireEvent.click(screen.getByLabelText("What waits first"));
  await waitFor(() => expect(names()).toEqual(["Cid", "Ann", "Bob"]));
  expect(daemon.prefs.layout).toMatchObject({ views: { "shop/orders": { highlight: true, sort: "waiting_first" } } });
});

test("row buttons: only where they belong, a danger asks twice, a secret goes in the body only", async () => {
  const { daemon, row } = await open("#/shop/orders");
  const ann = within(await row("Ann"));
  expect(ann.queryByText("Drop")).toBeNull();
  await waitFor(() => expect(ann.getByText("Ship")).toBeEnabled());
  fireEvent.click(ann.getByText("Ship"));
  expect(await screen.findByText("it went well")).toBeInTheDocument();
  expect(daemon.ran).toEqual([{ command: "shop ship", args: { argv: ["--order", "o1"] } }]);

  const cid = within(await row("Cid"));
  fireEvent.click(cid.getByText("Drop"));
  expect(daemon.ran).toHaveLength(1);
  fireEvent.click(cid.getByText("Click again to run"));
  await waitFor(() => expect(daemon.ran).toHaveLength(2));

  fireEvent.click(within(await row("Bob")).getByText("Set a PIN"));
  const field = screen.getByLabelText("Set a PIN: Bob");
  expect(field).toHaveAttribute("type", "password");
  fireEvent.change(field, { target: { value: "4711" } });
  fireEvent.submit(field.closest("form") as HTMLFormElement);
  await waitFor(() => expect(daemon.ran).toHaveLength(3));
  expect(daemon.ran[2]).toEqual({ command: "shop pin", args: { argv: ["--order", "o2"], pin: "4711" } });
  expect(screen.queryByLabelText("Set a PIN: Bob")).toBeNull();
});

test("a form from a row: filled and folded, nothing of it is remembered", async () => {
  const { daemon, find, row } = await open("#/shop/orders");
  fireEvent.click(within(await row("Ann")).getByText("Add a note"));
  expect(await screen.findByText("Add a note: Ann")).toBeInTheDocument();
  expect(find("form details.technical")).not.toHaveAttribute("open");
  expect(find("form details.technical input")).toHaveValue("o1");
  fireEvent.submit(find("form.row-form"));
  expect(await screen.findByRole("alert")).toHaveTextContent("Your note is required.");
  fireEvent.change(screen.getByLabelText("Your note"), { target: { value: "Ring twice" } });
  fireEvent.submit(find("form.row-form"));
  await waitFor(() => expect(daemon.ran).toEqual([{ command: "shop note", args: { argv: ["--order", "o1", "--text", "Ring twice"] } }]));
  // the rows load again under the form; what the command said stays
  const loads = () => vi.mocked(fetch).mock.calls.filter(([url]) => url === "/api/v1/shop/orders").length;
  await waitFor(() => expect(loads()).toBe(2));
  await row("Ann");
  expect(screen.getByText("it went well")).toBeInTheDocument();
  expect(daemon.prefs.values).toEqual({});
  fireEvent.click(screen.getByText("Close"));
  expect(find("form.row-form")).toBeNull();
});

test("the whole record of a row: ids and hashes sit in a closed fold", async () => {
  const { daemon, find, row } = await open("#/shop/orders");
  fireEvent.click(within(await row("Ann")).getByText("Details"));
  expect(await screen.findByText("By the door")).toBeInTheDocument();
  const fold = find(".row-open details.technical");
  expect(fold).not.toHaveAttribute("open");
  expect(fold).toHaveTextContent("Technical details (2)");
  fireEvent.click(screen.getByLabelText("Show etag to everyone"));
  await waitFor(() => expect(find(".row-open details.technical")).toHaveTextContent("Technical details (1)"));
  expect(daemon.edits).toEqual([{ set: { "core.ui.show_fields": ["shop/orders:etag"] } }]);
});

test("a key/value screen folds too; only an admin may show a field to everyone", async () => {
  const { find } = await open("#/shop/facts", "viewer");
  await waitFor(() => expect(find("details.technical")).toHaveTextContent("batch_id"));
  expect(find("details.technical")).not.toHaveTextContent("shelf_id");
  expect(screen.queryByText("Show to everyone")).toBeNull();
});

test("Settings: a colour the daemon refuses is not kept, and its reason shows", async () => {
  const { daemon, find } = await open("#/settings/appearance");
  const input = (await screen.findByLabelText("Error")) as HTMLInputElement;
  const pick = (value: string) => {
    input.value = value;
    input.dispatchEvent(new Event("change", { bubbles: true }));
  };
  pick("#8a1c1c");
  await waitFor(() => expect(daemon.prefs.settings.states).toEqual({ colors: { error: "#8a1c1c" } }));
  await waitFor(() => expect(document.documentElement.style.getPropertyValue("--state-error")).toBe("#8a1c1c"));
  daemon.refuse = "too faint";
  pick("#ffee00");
  expect(await screen.findByText("too faint")).toBeInTheDocument();
  expect(input.value).toBe("#8a1c1c");
  daemon.refuse = "";
  fireEvent.click(find("#look-bubble-error"));
  await waitFor(() => expect(daemon.prefs.settings.states).toMatchObject({ bubbles: ["waiting", "warning", "running"] }));
  fireEvent.change(screen.getByLabelText("Bubbles show"), { target: { value: "dot" } });
  await waitFor(() => expect(find('[data-area="shop"] .bubble')).toHaveClass("dot", "state-waiting"));
  fireEvent.click(screen.getByText("Reset to defaults"));
  await waitFor(() => expect(daemon.prefs.settings.states).toBeUndefined());
});
