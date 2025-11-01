"use client";

import { useState } from 'react';
import Link from 'next/link';
import { Database, MessageSquare, LogIn, LogOut, User } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Avatar, AvatarFallback, AvatarImage } from '@/components/ui/avatar';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog';
import { cn } from '@/lib/utils';
import { usePathname } from 'next/navigation';
import { useSession, signOut } from '@/lib/auth-client';
import { ModeToggle } from '@/components/mode-toggle';

export function Navbar() {
  const pathname = usePathname();
  const { data: session, isPending } = useSession();
  const [isLogoutDialogOpen, setIsLogoutDialogOpen] = useState(false);

  const handleSignOut = async () => {
    await signOut();
  };

  return (
    <nav className="border-b bg-background">
      <div className="flex h-16 items-center px-4">
        {/* Brand logo on left */}
        <div className="flex-1">
          <Link href="/" className="flex items-center gap-2 hover:opacity-80 transition-opacity">
            <div className="font-bold text-xl text-primary">SiteScribe</div>
          </Link>
        </div>
        
        {/* Centered navigation items */}
        <div className="flex items-center gap-6">
          <Link 
            href="/scrape"
            className={cn(
              "flex items-center gap-2 text-sm font-medium transition-colors hover:text-primary",
              pathname === '/scrape' ? 'text-primary' : 'text-muted-foreground'
            )}
          >
            <Database className="h-4 w-4" />
            Datasets
          </Link>
          <Link 
            href="/chat"
            className={cn(
              "flex items-center gap-2 text-sm font-medium transition-colors hover:text-primary",
              pathname === '/chat' ? 'text-primary' : 'text-muted-foreground'
            )}
          >
            <MessageSquare className="h-4 w-4" />
            Chat
          </Link>
        </div>

        {/* Right side with login/profile menu */}
        <div className="flex flex-1 items-center justify-end gap-2">
          <ModeToggle />
          {isPending ? (
            <Button variant="ghost" size="sm" disabled>
              Loading...
            </Button>
          ) : session?.user ? (
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button variant="ghost" className="relative h-10 w-10 rounded-full cursor-pointer hover:opacity-80 transition-opacity">
                  <Avatar className="h-10 w-10 cursor-pointer">
                    <AvatarImage src={session.user.image || ''} alt={session.user.name || 'User'} />
                    <AvatarFallback className="bg-primary/10">
                      <User className="h-5 w-5" />
                    </AvatarFallback>
                  </Avatar>
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent className="w-56" align="end" forceMount>
                <DropdownMenuLabel className="font-normal">
                  <div className="flex flex-col space-y-1">
                    <p className="text-sm font-medium leading-none">{session.user.name}</p>
                    <p className="text-xs leading-none text-muted-foreground">
                      {session.user.email}
                    </p>
                  </div>
                </DropdownMenuLabel>
                <DropdownMenuSeparator />
                <DropdownMenuItem
                  onSelect={() => setIsLogoutDialogOpen(true)}
                  className="cursor-pointer"
                >
                  <LogOut className="mr-2 h-4 w-4" />
                  <span>Log out</span>
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          ) : (
            <Button variant="ghost" size="sm" asChild>
              <Link href="/login" className="flex items-center gap-2">
                <LogIn className="h-4 w-4" />
                Log in
              </Link>
            </Button>
          )}
        </div>
      </div>

      <AlertDialog open={isLogoutDialogOpen} onOpenChange={setIsLogoutDialogOpen}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Are you sure you want to log out?</AlertDialogTitle>
            <AlertDialogDescription>
              {session?.user
                ? `Log out of SiteScribe as ${session.user.email ?? 'this account'}?`
                : 'Log out of SiteScribe?'}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel onClick={() => setIsLogoutDialogOpen(false)}>
              Cancel
            </AlertDialogCancel>
            <AlertDialogAction
              onClick={async () => {
                await handleSignOut();
                setIsLogoutDialogOpen(false);
              }}
            >
              Log out
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </nav>
  );
}

