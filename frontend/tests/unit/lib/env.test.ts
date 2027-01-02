// @vitest-environment node
import { afterEach, describe, expect, it, vi } from "vitest"

const originalApiUrl = process.env.API_URL

afterEach(() => {
  if (originalApiUrl === undefined) {
    delete process.env.API_URL
  } else {
    process.env.API_URL = originalApiUrl
  }

  vi.resetModules()
})

async function loadEnv() {
  vi.resetModules()
  return import("@/lib/env")
}

describe("env", () => {
  it("uses the backend service URL by default", async () => {
    delete process.env.API_URL

    const { env } = await loadEnv()
    expect(env.API_URL).toBe("http://backend:8000")
  })

  it("accepts an explicitly configured API URL", async () => {
    process.env.API_URL = "https://api.example.test"

    const { env } = await loadEnv()
    expect(env.API_URL).toBe("https://api.example.test")
  })

  it("rejects an invalid API URL", async () => {
    process.env.API_URL = "not-a-url"

    await expect(loadEnv()).rejects.toThrow()
  })
})
