import { describe, expect, it } from "vitest"
import { cn } from "cn"

describe("cn", () => {
  it("keeps the last conflicting Tailwind utility", () => {
    expect(cn("px-4", "px-6")).toBe("px-6")
  })

  it("preserves unrelated classes", () => {
    expect(cn("flex", "gap-4")).toBe("flex gap-4")
  })
})
