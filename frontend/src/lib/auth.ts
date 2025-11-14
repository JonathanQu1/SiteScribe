import { betterAuth } from "better-auth"
import Database from "better-sqlite3"
import path from "path"
import { mkdirSync } from "fs"

// Get the project root (one directory up from frontend)
const projectRoot = path.join(process.cwd(), "..")
const dbDir = path.join(projectRoot, "ProductionData", "sqlite_db")
const dbPath = path.join(dbDir, "database.sqlite")

// Ensure the directory exists
mkdirSync(dbDir, { recursive: true })

export const auth = betterAuth({
  database: new Database(dbPath),
  socialProviders: {
    google: {
      clientId: process.env.GOOGLE_CLIENT_ID as string,
      clientSecret: process.env.GOOGLE_CLIENT_SECRET as string,
    }
  },
})

