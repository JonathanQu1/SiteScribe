"use client"

import { useState } from "react"
import { usePathname } from "next/navigation"
import { Button } from "@/components/ui/button"
import { authClient } from "@/lib/auth-client"
import { Loader2 } from "lucide-react"

export function GoogleSignIn() {
  const [isLoading, setIsLoading] = useState(false)
  const pathname = usePathname()

  const handleGoogleSignIn = async () => {
    setIsLoading(true)
    try {
      // Smart redirect based on current page
      let callbackURL = "/chat" // Default to chat page
      
      if (pathname === "/scrape") {
        // If on dataset page, keep them there
        callbackURL = "/scrape"
      } else if (pathname === "/chat") {
        // If on chat page, keep them there
        callbackURL = "/chat"
      } else if (pathname === "/") {
        // If signing in from home/login page, go to chat
        callbackURL = "/chat"
      }
      // For any other page (like /debug), default to /chat
      
      await authClient.signIn.social({
        provider: "google",
        callbackURL
      })
    } catch (error) {
      console.error("Sign in error:", error)
      setIsLoading(false)
    }
  }

  return (
    <Button 
      onClick={handleGoogleSignIn}
      variant="outline"
      className="w-full"
      disabled={isLoading}
    >
      {isLoading ? (
        <Loader2 className="mr-2 h-4 w-4 animate-spin" />
      ) : (
        <svg
          className="mr-2 h-4 w-4"
          aria-hidden="true"
          focusable="false"
          data-prefix="fab"
          data-icon="google"
          role="img"
          xmlns="http://www.w3.org/2000/svg"
          viewBox="0 0 488 512"
        >
          <path
            fill="currentColor"
            d="M488 261.8C488 403.3 391.1 504 248 504 110.8 504 0 393.2 0 256S110.8 8 248 8c66.8 0 123 24.5 166.3 64.9l-67.5 64.9C258.5 52.6 94.3 116.6 94.3 256c0 86.5 69.1 156.6 153.7 156.6 98.2 0 135-70.4 140.8-106.9H248v-85.3h236.1c2.3 12.7 3.9 24.9 3.9 41.4z"
          ></path>
        </svg>
      )}
      {isLoading ? "Signing in..." : "Sign in with Google"}
    </Button>
  )
}

