"use client"

import { useEffect } from "react"
import { useRouter } from "next/navigation"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { GoogleSignIn } from "@/components/google-sign-in"
import { useSession } from "@/lib/auth-client"
import { Skeleton } from "@/components/ui/skeleton"
import { Loader2 } from "lucide-react"

export default function Home() {
  const router = useRouter()
  const { data: session, isPending } = useSession()

  // Redirect to chat page when authenticated (using useEffect to avoid render-time navigation)
  useEffect(() => {
    if (session) {
      router.replace("/chat")
    }
  }, [session, router])

  if (isPending) {
    return (
      <div className="min-h-screen bg-gradient-to-br from-slate-50 to-slate-100 dark:from-slate-900 dark:to-slate-800 flex items-center justify-center p-2 lg:p-4">
        <Card className="w-full max-w-md">
          <CardHeader className="space-y-3">
            <Skeleton className="h-8 w-3/4 mx-auto" />
            <Skeleton className="h-4 w-full" />
          </CardHeader>
          <CardContent className="space-y-4">
            <Skeleton className="h-4 w-full" />
            <Skeleton className="h-10 w-full" />
          </CardContent>
        </Card>
      </div>
    )
  }

  // If authenticated, show loading state while redirecting
  if (session) {
    return (
      <div className="min-h-screen bg-gradient-to-br from-slate-50 to-slate-100 dark:from-slate-900 dark:to-slate-800 flex items-center justify-center">
        <div className="flex flex-col items-center gap-3">
          <Loader2 className="w-8 h-8 animate-spin text-slate-600 dark:text-slate-400" />
          <div className="text-lg text-slate-600 dark:text-slate-400">Redirecting to chat...</div>
        </div>
      </div>
    )
  }

  // Not authenticated - show login page
  return (
    <div className="min-h-screen bg-gradient-to-br from-slate-50 to-slate-100 dark:from-slate-900 dark:to-slate-800 flex items-center justify-center p-2 lg:p-4">
      <Card className="w-full max-w-md shadow-lg">
        <CardHeader className="space-y-1 text-center border-b bg-muted/20">
          <CardTitle className="text-3xl font-bold">Welcome to SiteScribe</CardTitle>
          <CardDescription className="text-base">
            Chat with your data using natural language
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="space-y-2">
            <p className="text-sm text-muted-foreground text-center">
              Sign in to create datasets and start conversations
            </p>
          </div>
          <GoogleSignIn />
        </CardContent>
      </Card>
    </div>
  )
}
