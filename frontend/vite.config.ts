import vinext from "vinext";
import { access, readFile, rename, rm, writeFile } from "node:fs/promises";
import { resolve } from "node:path";
import type { Plugin } from "vite";
import { defineConfig } from "vite";
import hostingConfig from "./.openai/hosting.json";
import { sites } from "./build/sites-vite-plugin";

const SITE_CREATOR_PLACEHOLDER_DATABASE_ID =
  "00000000-0000-4000-8000-000000000000";

const { d1, r2 } = hostingConfig;

// macOS Seatbelt blocks FSEvents, so Codex previews need polling for HMR.
const isCodexSeatbeltSandbox = process.env.CODEX_SANDBOX === "seatbelt";

const localBindingConfig = {
  main: "./worker/index.ts",
  compatibility_flags: ["nodejs_compat"],
  d1_databases: d1
    ? [
        {
          binding: d1,
          database_name: "site-creator-d1",
          database_id: SITE_CREATOR_PLACEHOLDER_DATABASE_ID,
        },
      ]
    : [],
  r2_buckets: r2
    ? [
        {
          binding: r2,
          bucket_name: "site-creator-r2",
        },
      ]
    : [],
};

function localWorkerAdapter(): Plugin {
  return {
    name: "kosha-local-worker-adapter",
    apply: "build",
    enforce: "post",
    async closeBundle() {
      if (process.env.KOSHA_SKIP_CLOUDFLARE !== "true") return;

      const serverDirectory = resolve(process.cwd(), "dist", "server");
      const indexPath = resolve(serverDirectory, "index.js");
      const handlerPath = resolve(serverDirectory, "app-handler.js");
      try {
        await access(indexPath);
      } catch {
        return;
      }

      const indexSource = await readFile(indexPath, "utf8");
      if (indexSource.includes('./app-handler.js')) return;

      await rm(handlerPath, { force: true });
      await rename(indexPath, handlerPath);
      await writeFile(
        indexPath,
        'import handler from "./app-handler.js";\nexport * from "./app-handler.js";\nexport default { fetch: handler };\n',
        "utf8",
      );
    },
  };
}

export default defineConfig(async () => {
  // Keep Wrangler and Miniflare state project-local. These are non-secret tool
  // settings; application environment belongs in ignored `.env*` files.
  process.env.WRANGLER_WRITE_LOGS ??= "false";
  process.env.WRANGLER_LOG_PATH ??= ".wrangler/logs";
  process.env.MINIFLARE_REGISTRY_PATH ??= ".wrangler/registry";

  // Local type/build validation can run without Workerd. Deployed builds keep
  // the Cloudflare plugin enabled and produce the Worker bundle.
  const cloudflarePlugins = [];
  if (process.env.KOSHA_SKIP_CLOUDFLARE !== "true") {
    const { cloudflare } = await import("@cloudflare/vite-plugin");
    cloudflarePlugins.push(
      cloudflare({
        viteEnvironment: { name: "rsc", childEnvironments: ["ssr"] },
        config: localBindingConfig,
      }),
    );
  }

  return {
    server: isCodexSeatbeltSandbox
      ? { watch: { useFsEvents: false, usePolling: true } }
      : undefined,
    plugins: [
      vinext(),
      sites(),
      localWorkerAdapter(),
      ...cloudflarePlugins,
    ],
  };
});
