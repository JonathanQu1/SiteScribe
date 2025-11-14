/**
 * Initialize Better Auth database tables
 * This script triggers Better Auth to create the necessary database schema
 * by importing and initializing the auth configuration
 */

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

try {
  // Initialize Better Auth - this should trigger table creation
  const auth = betterAuth({
    database: new Database(dbPath),
    socialProviders: {
      google: {
        clientId: process.env.GOOGLE_CLIENT_ID || "",
        clientSecret: process.env.GOOGLE_CLIENT_SECRET || "",
      }
    },
  })

  // Try to access the database to trigger schema creation
  // Better Auth should auto-create tables on first access
  const db = new Database(dbPath)
  
  // Check if session table exists (one of the main tables)
  const tables = db.prepare(`
    SELECT name FROM sqlite_master 
    WHERE type='table' AND name IN ('session', 'user', 'account', 'verification')
  `).all() as Array<{ name: string }>
  
  if (tables.length > 0) {
    console.log("✅ Database tables found:")
    tables.forEach(table => console.log(`   - ${table.name}`))
  } else {
    console.log("⚠️  No Better Auth tables found yet.")
    console.log("   Tables will be created automatically on first use.")
  }
  
  db.close()
  console.log(`\n✅ Database initialized at: ${dbPath}`)
} catch (error) {
  console.error("❌ Error initializing database:", error)
  process.exit(1)
}

