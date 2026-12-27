import { strictEqual } from "node:assert";
import test from "node:test";
import worker from "./built.mjs";

test("the built Worker replies", async () => {
  strictEqual(await worker.fetch().text(), "Hello from the example.");
});
