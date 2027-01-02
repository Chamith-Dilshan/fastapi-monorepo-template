import { Section } from "@/components/base/Section"

export default function Home() {
  return (
    <main className="flex-1">
      <Section aria-labelledby="welcome-heading">
        <div className="mx-auto max-w-prose text-center">
          <h1
            className="title-gap text-3xl font-semibold tracking-tight text-foreground sm:text-4xl"
            id="welcome-heading"
          >
            FastAPI Monorepo Template
          </h1>
          <p className="text-muted-foreground">
            The frontend foundation is ready for the authentication experience.
          </p>
        </div>
      </Section>
    </main>
  )
}
