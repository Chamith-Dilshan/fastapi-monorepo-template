import { defineConfig } from "@hey-api/openapi-ts"

export default defineConfig({
  input: "./openapi.json",
  output: "./src/client",
  plugins: [
    "@hey-api/typescript",
    {
      name: "@hey-api/client-fetch",
      baseUrl: "/api/proxy",
      bundle: true,
    },
    {
      name: "@hey-api/sdk",
      client: "@hey-api/client-fetch",
    },
  ],
})
