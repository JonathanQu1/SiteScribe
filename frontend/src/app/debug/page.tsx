"use client"

import { useState } from "react"
import Image from "next/image"
import Link from "next/link"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { useSession, authClient } from "@/lib/auth-client"
import { LogOut, User, Mail, Calendar, Loader2, Brain, MessageSquare } from "lucide-react"

export default function DebugPage() {
  const { data: session, isPending } = useSession()
  const [isSigningOut, setIsSigningOut] = useState(false)

  const handleSignOut = async () => {
    setIsSigningOut(true)
    try {
      await authClient.signOut()
    } catch (error) {
      console.error("Sign out error:", error)
      setIsSigningOut(false)
    }
  }

  if (isPending) {
    return (
      <div className="min-h-screen bg-linear-to-br from-slate-50 to-slate-100 dark:from-slate-900 dark:to-slate-800 flex items-center justify-center">
        <div className="flex flex-col items-center gap-3">
          <Loader2 className="w-8 h-8 animate-spin text-slate-600 dark:text-slate-400" />
          <div className="text-lg text-slate-600 dark:text-slate-400">Loading...</div>
        </div>
      </div>
    )
  }

  if (!session) {
    return (
      <div className="min-h-screen bg-linear-to-br from-slate-50 to-slate-100 dark:from-slate-900 dark:to-slate-800 flex items-center justify-center p-2 lg:p-4">
        <Card className="w-full max-w-md">
          <CardHeader className="space-y-1 text-center">
            <CardTitle className="text-2xl font-bold">Debug Page</CardTitle>
            <CardDescription>
              Sign in to view debug information
            </CardDescription>
          </CardHeader>
          <CardContent>
            <p className="text-sm text-muted-foreground text-center">
              Please sign in to access debug information
            </p>
          </CardContent>
        </Card>
      </div>
    )
  }

  return (
    <div className="min-h-screen bg-linear-to-br from-slate-50 to-slate-100 dark:from-slate-900 dark:to-slate-800 flex items-center justify-center p-2 lg:p-4">
      <Card className="w-full max-w-2xl">
        <CardHeader>
          <div className="flex items-center justify-between">
            <CardTitle className="text-2xl font-bold">Debug Information 🐛</CardTitle>
            <Button 
              variant="outline" 
              size="sm" 
              onClick={handleSignOut}
              disabled={isSigningOut}
            >
              {isSigningOut ? (
                <Loader2 className="w-4 h-4 mr-2 animate-spin" />
              ) : (
                <LogOut className="w-4 h-4 mr-2" />
              )}
              {isSigningOut ? "Signing out..." : "Sign Out"}
            </Button>
          </div>
          <CardDescription>
            User session and authentication information
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-6">
          {/* Navigation Buttons */}
          <div className="grid grid-cols-2 gap-2 lg:gap-3">
            <Link href="/chat">
              <Button className="w-full" size="lg" variant="default">
                <MessageSquare className="w-5 h-5 mr-2" />
                Go to Chat
              </Button>
            </Link>
            <Link href="/scrape">
              <Button className="w-full" size="lg" variant="outline">
                <Brain className="w-5 h-5 mr-2" />
                Go to Datasets
              </Button>
            </Link>
          </div>

          {/* User Avatar/Image */}
          {session.user.image && (
            <div className="flex justify-center">
              <Image 
                src={session.user.image} 
                alt={session.user.name || "User"} 
                width={96}
                height={96}
                className="rounded-full border-4 border-slate-200 dark:border-slate-700"
              />
            </div>
          )}

          {/* User Details */}
          <div className="space-y-4">
            <div className="flex items-start gap-3 p-4 rounded-lg bg-slate-100 dark:bg-slate-800">
              <User className="w-5 h-5 text-slate-600 dark:text-slate-400 mt-0.5" />
              <div className="flex-1">
                <div className="text-sm font-medium text-slate-600 dark:text-slate-400">Name</div>
                <div className="text-lg font-semibold text-slate-900 dark:text-slate-100">
                  {session.user.name || "Not provided"}
                </div>
              </div>
            </div>

            <div className="flex items-start gap-3 p-4 rounded-lg bg-slate-100 dark:bg-slate-800">
              <Mail className="w-5 h-5 text-slate-600 dark:text-slate-400 mt-0.5" />
              <div className="flex-1">
                <div className="text-sm font-medium text-slate-600 dark:text-slate-400">Email</div>
                <div className="text-lg font-semibold text-slate-900 dark:text-slate-100">
                  {session.user.email}
                </div>
              </div>
            </div>

            <div className="flex items-start gap-3 p-4 rounded-lg bg-slate-100 dark:bg-slate-800">
              <Calendar className="w-5 h-5 text-slate-600 dark:text-slate-400 mt-0.5" />
              <div className="flex-1">
                <div className="text-sm font-medium text-slate-600 dark:text-slate-400">Created At</div>
                <div className="text-lg font-semibold text-slate-900 dark:text-slate-100">
                  {new Date(session.user.createdAt).toLocaleDateString('en-US', { 
                    year: 'numeric', 
                    month: 'long', 
                    day: 'numeric',
                    hour: '2-digit',
                    minute: '2-digit'
                  })}
                </div>
              </div>
            </div>
          </div>

          {/* Raw Session Data */}
          <details className="mt-6">
            <summary className="cursor-pointer text-sm font-medium text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-100">
              View Raw Session Data
            </summary>
            <pre className="mt-3 p-4 rounded-lg bg-slate-900 text-slate-100 text-xs overflow-auto">
              {JSON.stringify(session, null, 2)}
            </pre>
          </details>
        </CardContent>
      </Card>
    </div>
  )
}

