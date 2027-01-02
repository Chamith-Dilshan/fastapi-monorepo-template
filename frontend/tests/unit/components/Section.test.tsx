import { render, screen } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import { Section } from "@/components/base/Section"

describe("Section", () => {
  it("provides shared section and content-container styling", () => {
    render(
      <Section aria-label="Welcome" containerClassName="content-test">
        <p>Reusable section content</p>
      </Section>
    )

    const section = screen.getByRole("region", { name: "Welcome" })

    expect(section.className).toContain("section-container")
    expect(section.className).toContain("section-padding")
    expect(section.firstElementChild?.className).toContain("content-test")
    expect(screen.getByText("Reusable section content")).toBeTruthy()
  })
})
