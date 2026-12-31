// Runs this repo's frontend tests inside qontinui-web. Copy this file into
// qontinui-web/frontend after `npm run cloud:install` and pass it to
// `vitest run --config`. qontinui-web's own config collects only its own tree and
// excludes `node_modules`, which is where the overlay links this repo.
import { defineConfig } from "vitest/config";
import base from "./vitest.config";

export default defineConfig({
  ...base,
  test: {
    ...base.test,
    include: ["node_modules/@qontinui/cloud-control/frontend/src/**/*.test.{ts,tsx}"],
    exclude: [],
  },
});
