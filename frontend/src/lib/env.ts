import {createEnv} from "@t3-oss/env-nextjs"
import {z} from "zod"

export const env = createEnv({
    server: {
        API_URL: z.url().default("http://backend:8000"),
    },
    runtimeEnv: {
        API_URL: process.env.API_URL,
    },
})
