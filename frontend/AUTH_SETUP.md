# Better Auth Google OAuth Setup

This project has been configured with Better Auth for Google OAuth authentication.

## Files Created

### 1. `/src/lib/auth.ts` (Server-side)
Server-side Better Auth configuration with Google OAuth provider enabled.

### 2. `/src/lib/auth-client.ts` (Client-side)
React client for Better Auth with React hooks support.

### 3. `/src/app/api/auth/[...all]/route.ts`
Next.js API route handler for Better Auth endpoints.

### 4. `/src/components/google-sign-in.tsx`
Reusable Google sign-in button component with Google branding.

### 5. `/src/app/login/page.tsx`
Example login page demonstrating the Google sign-in component.

## Environment Variables

Create a `.env.local` file in the project root with the following variables:

```env
# Better Auth Configuration
BETTER_AUTH_SECRET=your-secret-key-here
BETTER_AUTH_URL=http://localhost:3000

# Google OAuth Configuration
GOOGLE_CLIENT_ID=your-google-client-id
GOOGLE_CLIENT_SECRET=your-google-client-secret

# Next.js Public Configuration
NEXT_PUBLIC_AUTH_URL=http://localhost:3000
```

## Getting Google OAuth Credentials

1. Go to [Google Cloud Console](https://console.cloud.google.com/apis/dashboard)
2. Create a new project or select an existing one
3. Enable the Google+ API
4. Go to "Credentials" → "Create Credentials" → "OAuth 2.0 Client ID"
5. Configure the OAuth consent screen
6. Add authorized redirect URIs:
   - `http://localhost:3000/api/auth/callback/google` (for development)
   - `https://yourdomain.com/api/auth/callback/google` (for production)
7. Copy the Client ID and Client Secret to your `.env.local` file

## Database Setup

The current configuration uses SQLite for development. To set up the database:

```bash
# Install better-sqlite3 if not already installed
npm install better-sqlite3

# Run Better Auth CLI to create database tables
npx better-auth migrate
```

For production, you can switch to PostgreSQL or MySQL by updating the database configuration in `/src/lib/auth.ts`.

## Usage

### Using the Google Sign-In Component

```tsx
import { GoogleSignIn } from "@/components/google-sign-in"

export default function MyPage() {
  return (
    <div>
      <GoogleSignIn />
    </div>
  )
}
```

### Using Auth Hooks

```tsx
"use client"

import { useSession } from "@/lib/auth-client"

export default function MyComponent() {
  const { data: session, isPending } = useSession()

  if (isPending) {
    return <div>Loading...</div>
  }

  if (!session) {
    return <div>Not signed in</div>
  }

  return <div>Welcome, {session.user.name}!</div>
}
```

### Sign Out

```tsx
import { authClient } from "@/lib/auth-client"

const handleSignOut = async () => {
  await authClient.signOut()
}
```

## Testing

Visit `http://localhost:3000/login` to test the Google sign-in functionality.

## Next Steps

1. Set up your `.env.local` file with Google OAuth credentials
2. Run the database migration: `npx better-auth migrate`
3. Start the development server: `npm run dev`
4. Visit `/login` to test the authentication
5. Customize the callback URL in the GoogleSignIn component to redirect users after login

## Additional Resources

- [Better Auth Documentation](https://better-auth.com)
- [Google OAuth Setup Guide](https://better-auth.com/docs/social-providers/google)
- [Better Auth Next.js Integration](https://better-auth.com/docs/integrations/next-js)

