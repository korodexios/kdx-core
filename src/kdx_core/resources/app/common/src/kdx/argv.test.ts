import { expect, test } from "vitest";

import { argvFrom, splitSecrets } from "./argv";
import type { CommandSpec } from "./types";

const command: CommandSpec = {
  path: "queue submit",
  help: "",
  module: "job_queue",
  remote: true,
  danger: false,
  role: "operator",
  args: [
    { dest: "kind", flags: ["kind"], positional: true, kind: "str", action: null, nargs: null, choices: [], default: null, required: true, help: "" },
    { dest: "delay", flags: ["--delay"], positional: false, kind: "float", action: null, nargs: null, choices: [], default: 0, required: false, help: "" },
    { dest: "as_json", flags: ["--json"], positional: false, kind: "flag", action: "store_true", nargs: null, choices: [], default: false, required: false, help: "" },
  ],
};

test("builds the argv a terminal user would type", () => {
  expect(argvFrom(command, { kind: "demo", delay: 2, as_json: true })).toEqual([
    "demo",
    "--delay",
    "2",
    "--json",
  ]);
  expect(argvFrom(command, { kind: "demo", delay: "", as_json: false })).toEqual(["demo"]);
});

test("a secret leaves the values and never reaches the argv", () => {
  const arg = { flags: [], positional: false, kind: "str", action: null, nargs: null, choices: [], default: null, required: false, help: "" };
  const add: CommandSpec = { ...command, args: [
    { ...arg, dest: "password", flags: ["--password"], secret: true },
    { ...arg, dest: "pin", flags: ["--pin"] },
    { ...arg, dest: "note", flags: ["--note"] },
  ] };
  const values = { password: "pw-one", pin: "1234", note: "hi" };
  const { open, secret } = splitSecrets(add, values, { pin: { kind: "password" } });
  expect(open).toEqual({ note: "hi" });
  expect(secret).toEqual({ password: "pw-one", pin: "1234" });
  expect(argvFrom(add, values)).not.toContain("pw-one");
});
