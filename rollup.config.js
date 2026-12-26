import { readFileSync } from "node:fs";
import deckyPlugin from "@decky/rollup";

const config = deckyPlugin();

export default {
  ...config,
  plugins: [...config.plugins, {
    name: "include-relink-sources",
    generateBundle() {
      // The Decky builder excludes directories named src. Preserve these inputs under other names.
      const include = (name, path) => this.emitFile({
        type: "asset", fileName: "relink/" + name, source: readFileSync(path),
      });
      for (const file of ["tsconfig.json", "pnpm-lock.yaml", "rollup.config.js",
                          "scripts/package.sh", "tools/build_artwork.py"]) {
        include(file, file);
      }
      include("app/index.tsx", "src/index.tsx");
      include("api/package.json", "node_modules/@decky/api/package.json");
      for (const file of ["index.ts", "types.ts", "types.d.ts"]) {
        include("api/source/" + file, "node_modules/@decky/api/src/" + file);
      }
    },
  }],
  output: { ...config.output, sourcemap: false },
};
